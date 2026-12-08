"""State and Home Assistant glue for the Housegard Note hub."""

from __future__ import annotations

from datetime import datetime
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CMD_ANSWER,
    CMD_DETECTOR_COMMAND,
    CMD_DEVICE_STATUS,
    CMD_REQUEST_STATUS,
    CONF_UPSTREAM_HOST,
    CONF_UPSTREAM_PORT,
    DETECTOR_TEST_ALARM,
    DOMAIN,
    EVENT_MESSAGE,
    KNOWN_ACTIONS,
    KNOWN_CMDS,
)
from .protocol import END_OF_LIST_ID, DetectorStatus, HekrRelay, mask_secrets, parse_status

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1


class HousegardHub:
    """Holds detector status and runs the relay."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.detectors: dict[int, DetectorStatus] = {}
        self.dev_tid: str | None = None
        self.last_message: datetime | None = None
        self.hub_connected = False
        self.cloud_connected = False
        self.device_id: str | None = None  # the hub's device in the device registry
        self._app_ctx: dict[str, Any] | None = None  # ctrlKey/appTid seen from the cloud
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self.signal_new = f"{DOMAIN}_{entry.entry_id}_new"
        self.signal_update = f"{DOMAIN}_{entry.entry_id}_update"
        self.relay = HekrRelay(
            "0.0.0.0",
            entry.data[CONF_PORT],
            entry.data[CONF_UPSTREAM_HOST],
            entry.data[CONF_UPSTREAM_PORT],
            self._on_message,
            self._on_state,
        )

    @property
    def can_request_status(self) -> bool:
        return self.hub_connected and self._app_ctx is not None and self.dev_tid is not None

    async def async_start(self) -> None:
        if data := await self._store.async_load():
            self.dev_tid = data.get("dev_tid")
            self._app_ctx = data.get("app_ctx")
            for did, raw in data.get("detectors", {}).items():
                if status := parse_status(raw):
                    self.detectors[int(did)] = status
        await self.relay.start()

    async def async_stop(self) -> None:
        await self.relay.stop()
        await self._store.async_save(self._data_to_save())

    def _data_to_save(self) -> dict[str, Any]:
        return {
            "dev_tid": self.dev_tid,
            "app_ctx": self._app_ctx,
            "detectors": {str(k): v.raw for k, v in self.detectors.items()},
        }

    def _save(self) -> None:
        self._store.async_delay_save(self._data_to_save, 10)

    @callback
    def _on_state(self, hub: bool, cloud: bool) -> None:
        self.hub_connected = hub
        self.cloud_connected = cloud
        async_dispatcher_send(self.hass, self.signal_update)

    @callback
    def _on_message(self, direction: str, msg: dict[str, Any]) -> None:
        action = msg.get("action")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        data = params.get("data") if isinstance(params.get("data"), dict) else {}
        cmd = data.get("cmdId")

        if isinstance(action, str) and action.endswith("Resp"):
            if msg.get("code") not in (None, 200):
                _LOGGER.warning("Feilsvar (%s): %s", direction, mask_secrets(msg))
            return
        if action == "heartbeat":
            return

        self.last_message = dt_util.utcnow()
        if action in ("devLogin", "reportDevInfo"):
            _LOGGER.info("%s fra hub: %s", action, mask_secrets(params))
        else:
            _LOGGER.debug("%s: %s", direction, mask_secrets(msg))
        if action not in KNOWN_ACTIONS or (data and cmd not in KNOWN_CMDS):
            # These are the ones to learn from (login, alarm, ...)
            _LOGGER.warning("Ukjent melding fra %s: %s", direction, mask_secrets(msg))

        if isinstance(params.get("devTid"), str) and params["devTid"] != self.dev_tid:
            self.dev_tid = params["devTid"]
            self._save()
        if direction == "cloud" and isinstance(params.get("ctrlKey"), str):
            ctx = {"ctrlKey": params["ctrlKey"], "appTid": params.get("appTid")}
            if ctx != self._app_ctx:
                self._app_ctx = ctx
                self._save()

        self.hass.bus.async_fire(
            EVENT_MESSAGE,
            {"direction": direction, "action": action, "data": mask_secrets(data)},
        )

        if direction == "hub" and cmd == CMD_DEVICE_STATUS:
            self._handle_device_status(data)
        elif direction == "hub" and cmd == CMD_ANSWER:
            _LOGGER.info("Huben svarte på kommando: answer_yes_or_no=%s", data.get("answer_yes_or_no"))
        elif cmd == CMD_DETECTOR_COMMAND:
            _LOGGER.info(
                "Kommando %s til røykvarsler %s (fra %s)",
                data.get("device_status"),
                data.get("device_ID"),
                "appen" if direction == "cloud" else direction,
            )
        async_dispatcher_send(self.hass, self.signal_update)

    def _handle_device_status(self, data: dict[str, Any]) -> None:
        try:
            did = int(data["device_ID"])
        except (KeyError, TypeError, ValueError):
            _LOGGER.warning("Status uten gyldig device_ID: %s", data)
            return
        if did == END_OF_LIST_ID:
            return
        status = parse_status(data.get("device_status"))
        if status is None:
            _LOGGER.warning("Ukjent statusformat for røykvarsler %s: %s", did, data)
            return
        old = self.detectors.get(did)
        if status.online and not status.normal:
            _LOGGER.warning(
                "Røykvarsler %s rapporterer avvik: status %s (tilstand 0x%02X)",
                did,
                status.raw,
                status.state,
            )
        elif old and old.online != status.online:
            _LOGGER.info("Røykvarsler %s er %s", did, "online" if status.online else "offline")
        self.detectors[did] = status
        self._save()
        if old is None:
            async_dispatcher_send(self.hass, self.signal_new, did)

    def _send_app_command(self, data: dict[str, Any]) -> None:
        """Send a command to the hub as the app would (through the cloud)."""
        if not self.can_request_status:
            raise HomeAssistantError(
                "Kan ikke sende kommando ennå: huben må være tilkoblet og appen må ha vært brukt minst én gang"
            )
        assert self._app_ctx is not None
        msg = {
            "msgId": 0,
            "action": "appSend",
            "params": {
                "devTid": self.dev_tid,
                "ctrlKey": self._app_ctx["ctrlKey"],
                "appTid": self._app_ctx["appTid"],
                "data": data,
            },
        }
        if not self.relay.send_to_hub(msg):
            raise HomeAssistantError("Huben er ikke tilkoblet")

    async def async_request_status(self) -> None:
        """Ask the hub for status of all detectors, the same way the app does."""
        self._send_app_command({"cmdId": CMD_REQUEST_STATUS, "device_status": "0002"})

    async def async_test_alarm(self, device_id: int) -> None:
        """Start a test alarm on one detector, the same way the app does."""
        status = self.detectors.get(device_id)
        if status is None or not status.online:
            raise HomeAssistantError(f"Røykvarsler {device_id} er ikke tilkoblet")
        _LOGGER.info("Starter testalarm på røykvarsler %s", device_id)
        self._send_app_command(
            {"cmdId": CMD_DETECTOR_COMMAND, "device_ID": device_id, "device_status": DETECTOR_TEST_ALARM}
        )
