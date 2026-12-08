"""Hekr TCP relay for the Housegard Note hub (GW124NX).

The hub keeps one TCP connection open to the Hekr cloud and sends JSON, one
message per line, in plain text. This module sits in the middle: the hub
connects here (the router redirects it with DNAT), and the module forwards
the traffic to the real cloud in both directions while reading the messages
as they pass.

If the cloud cannot be reached, the module answers the hub itself, so that
Home Assistant keeps getting data. Every few minutes it checks whether the
cloud is back, and if it is, it disconnects the hub so that the hub's next
connection goes through the cloud again.

Kept free of Home Assistant imports so that it can be tested on its own.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
import json
import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)

STATE_NORMAL = 0xAA
OFFLINE_STATUS = "FFFFFFFF"
END_OF_LIST_ID = 65535

CONNECT_TIMEOUT = 10
HUB_IDLE_TIMEOUT = 120  # the hub sends a heartbeat about every 19 s
MAX_LINE = 65536


@dataclass(frozen=True)
class DetectorStatus:
    """The 4-byte device_status field for one detector."""

    raw: str
    online: bool
    signal: int | None = None
    battery: int | None = None
    state: int | None = None
    extra: int | None = None

    @property
    def normal(self) -> bool:
        """True when the detector is online and reports the normal state."""
        return self.online and self.state == STATE_NORMAL


def parse_status(raw: Any) -> DetectorStatus | None:
    """Parse device_status, e.g. '041BAAB4' = signal 4, battery 27 %, state AA."""
    if not isinstance(raw, str):
        return None
    raw = raw.strip().upper()
    if raw == OFFLINE_STATUS:
        return DetectorStatus(raw, online=False)
    try:
        data = bytes.fromhex(raw)
    except ValueError:
        return None
    if len(data) != 4:
        return None
    return DetectorStatus(raw, True, data[0], data[1], data[2], data[3])


def local_response(msg: dict[str, Any]) -> bytes | None:
    """Build the reply the cloud would send ({action}Resp, code 200)."""
    action = msg.get("action")
    if not isinstance(action, str) or action.endswith("Resp"):
        return None
    resp = {
        "msgId": msg.get("msgId", 0),
        "action": f"{action}Resp",
        "code": 200,
        "desc": "success",
    }
    return encode(resp)


def encode(msg: dict[str, Any]) -> bytes:
    """Encode one message as a JSON line."""
    return (json.dumps(msg, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def _is_secret(key: str) -> bool:
    key = key.lower()
    return "key" in key or key == "token"


def mask_secrets(obj: Any) -> Any:
    """Copy of the message with key values (ctrlKey, prodKey, token ...) masked, for logging."""
    if isinstance(obj, dict):
        return {
            k: ("***" if _is_secret(k) and isinstance(v, str) else mask_secrets(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [mask_secrets(v) for v in obj]
    return obj


class LineSplitter:
    """Split a byte stream into whole lines and parse them as JSON."""

    def __init__(self) -> None:
        self._buf = b""

    def feed(self, data: bytes) -> list[tuple[bytes, dict[str, Any] | None]]:
        """Return (raw line incl. newline, parsed object or None) for each whole line."""
        self._buf += data
        *lines, self._buf = self._buf.split(b"\n")
        if len(self._buf) > MAX_LINE:
            _LOGGER.warning("Forkaster %d byte uten linjeskift", len(self._buf))
            self._buf = b""
        out: list[tuple[bytes, dict[str, Any] | None]] = []
        for line in lines:
            obj: dict[str, Any] | None = None
            text = line.strip()
            if text:
                try:
                    parsed = json.loads(text)
                except (ValueError, UnicodeDecodeError):
                    _LOGGER.debug("Ikke-JSON linje: %r", text[:200])
                else:
                    if isinstance(parsed, dict):
                        obj = parsed
            out.append((line + b"\n", obj))
        return out


MessageCallback = Callable[[str, dict[str, Any]], None]
StateCallback = Callable[[bool, bool], None]


class HekrRelay:
    """TCP server the hub connects to; relays to the Hekr cloud."""

    def __init__(
        self,
        host: str,
        port: int,
        upstream_host: str,
        upstream_port: int,
        on_message: MessageCallback,
        on_state: StateCallback,
        cloud_retry: float = 300,
    ) -> None:
        self._host = host
        self._port = port
        self.upstream_host = upstream_host
        self.upstream_port = upstream_port
        self._on_message = on_message
        self._on_state = on_state
        self.cloud_retry = cloud_retry
        self._server: asyncio.Server | None = None
        self._session: _Session | None = None
        self._session_tasks: set[asyncio.Task] = set()

    @property
    def hub_connected(self) -> bool:
        return self._session is not None

    @property
    def cloud_connected(self) -> bool:
        return self._session is not None and self._session.cloud_connected

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._handle_hub, self._host, self._port)
        _LOGGER.info("Lytter etter Housegard-hub på %s:%s", self._host, self._port)

    async def stop(self) -> None:
        # Close the sessions first: Server.wait_closed() waits for every open
        # connection (Python 3.12+).
        server, self._server = self._server, None
        if server:
            server.close()
        if self._session:
            self._session.close()
        if self._session_tasks:
            await asyncio.wait(list(self._session_tasks), timeout=5)
        for task in list(self._session_tasks):
            task.cancel()
        if server:
            server.close_clients()
            await server.wait_closed()

    def send_to_hub(self, msg: dict[str, Any]) -> bool:
        """Send a message to the hub as if it came from the cloud."""
        if self._session is None:
            return False
        self._session.write_hub(encode(msg))
        return True

    def notify_state(self) -> None:
        try:
            self._on_state(self.hub_connected, self.cloud_connected)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Feil i tilstands-callback")

    def dispatch(self, direction: str, msg: dict[str, Any]) -> None:
        try:
            self._on_message(direction, msg)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Feil ved behandling av melding: %s", mask_secrets(msg))

    async def _handle_hub(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        task = asyncio.current_task()
        if task:
            self._session_tasks.add(task)
        peer = writer.get_extra_info("peername")
        if self._session is not None:
            _LOGGER.info("Ny hub-tilkobling fra %s erstatter den gamle", peer)
            self._session.close()
        session = _Session(self, reader, writer)
        self._session = session
        _LOGGER.info("Hub tilkoblet fra %s", peer)
        try:
            await session.run()
        finally:
            if self._session is session:
                self._session = None
            _LOGGER.info("Hub frakoblet (%s)", peer)
            self.notify_state()
            if task:
                self._session_tasks.discard(task)


class _Session:
    """One hub connection, with or without a cloud connection."""

    def __init__(
        self,
        relay: HekrRelay,
        hub_reader: asyncio.StreamReader,
        hub_writer: asyncio.StreamWriter,
    ) -> None:
        self._relay = relay
        self._hub_r = hub_reader
        self._hub_w = hub_writer
        self._up_r: asyncio.StreamReader | None = None
        self._up_w: asyncio.StreamWriter | None = None
        self._closed = asyncio.Event()

    @property
    def cloud_connected(self) -> bool:
        return self._up_w is not None and not self._up_w.is_closing()

    def close(self) -> None:
        self._closed.set()

    def write_hub(self, data: bytes) -> None:
        if not self._hub_w.is_closing():
            self._hub_w.write(data)

    async def run(self) -> None:
        relay = self._relay
        try:
            self._up_r, self._up_w = await asyncio.wait_for(
                asyncio.open_connection(relay.upstream_host, relay.upstream_port),
                CONNECT_TIMEOUT,
            )
            _LOGGER.info("Koblet til skyen %s:%s", relay.upstream_host, relay.upstream_port)
        except (OSError, TimeoutError) as err:
            _LOGGER.warning(
                "Får ikke kontakt med skyen %s:%s (%s), svarer huben lokalt",
                relay.upstream_host,
                relay.upstream_port,
                err,
            )
        relay.notify_state()

        tasks = [
            asyncio.create_task(self._hub_pump()),
            asyncio.create_task(self._closed.wait()),
            asyncio.create_task(
                self._cloud_pump() if self._up_r else self._cloud_retry()
            ),
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for w in (self._hub_w, self._up_w):
                if w is not None:
                    w.close()
            for w in (self._hub_w, self._up_w):
                if w is not None:
                    try:
                        await asyncio.wait_for(w.wait_closed(), 2)
                    except Exception:  # noqa: BLE001
                        pass

    async def _hub_pump(self) -> None:
        splitter = LineSplitter()
        while True:
            try:
                data = await asyncio.wait_for(self._hub_r.read(4096), HUB_IDLE_TIMEOUT)
            except TimeoutError:
                _LOGGER.warning("Ingen data fra huben på %s s, kobler fra", HUB_IDLE_TIMEOUT)
                return
            except OSError as err:
                _LOGGER.info("Lesefeil fra hub: %s", err)
                return
            if not data:
                return
            if self._up_w is not None:
                try:
                    self._up_w.write(data)
                    await self._up_w.drain()
                except OSError as err:
                    _LOGGER.warning("Skriving til skyen feilet: %s", err)
                    return
            for _raw, msg in splitter.feed(data):
                if msg is None:
                    continue
                self._relay.dispatch("hub", msg)
                if self._up_w is None and (resp := local_response(msg)):
                    self.write_hub(resp)

    async def _cloud_pump(self) -> None:
        assert self._up_r is not None
        splitter = LineSplitter()
        while True:
            try:
                data = await self._up_r.read(4096)
            except OSError as err:
                _LOGGER.warning("Lesefeil fra skyen: %s", err)
                return
            if not data:
                _LOGGER.warning("Skyen lukket forbindelsen")
                return
            # Forward whole lines only, so that messages injected with
            # send_to_hub never land in the middle of a line.
            for raw, msg in splitter.feed(data):
                self.write_hub(raw)
                if msg is not None:
                    self._relay.dispatch("cloud", msg)
            try:
                await self._hub_w.drain()
            except OSError as err:
                _LOGGER.info("Skriving til hub feilet: %s", err)
                return

    async def _cloud_retry(self) -> None:
        relay = self._relay
        while True:
            await asyncio.sleep(relay.cloud_retry)
            try:
                _r, w = await asyncio.wait_for(
                    asyncio.open_connection(relay.upstream_host, relay.upstream_port),
                    CONNECT_TIMEOUT,
                )
            except (OSError, TimeoutError):
                continue
            w.close()
            _LOGGER.info("Skyen er tilbake, kobler fra huben så den kobler til via skyen")
            return
