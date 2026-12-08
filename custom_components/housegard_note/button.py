"""Buttons: request status (hub) and test alarm (per detector)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import HousegardConfigEntry
from .entity import DetectorEntity, HubEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HousegardConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    hub = entry.runtime_data

    @callback
    def add_detector(did: int) -> None:
        async_add_entities([TestAlarmButton(hub, did)])

    async_add_entities([RequestStatusButton(hub)])
    for did in list(hub.detectors):
        add_detector(did)
    entry.async_on_unload(async_dispatcher_connect(hass, hub.signal_new, add_detector))


class RequestStatusButton(HubEntity, ButtonEntity):
    _attr_icon = "mdi:refresh"
    _attr_name = "Hent status"

    def __init__(self, hub) -> None:
        super().__init__(hub, "request_status")

    @property
    def available(self) -> bool:
        return self.hub.can_request_status

    async def async_press(self) -> None:
        await self.hub.async_request_status()


class TestAlarmButton(DetectorEntity, ButtonEntity):
    """Starts a test alarm on the detector, like the test in the app.

    Interconnected detectors may sound as well.
    """

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:bell-ring"
    _attr_name = "Test alarm"

    def __init__(self, hub, did) -> None:
        super().__init__(hub, did, "test_alarm")

    @property
    def available(self) -> bool:
        st = self.status
        return self.hub.can_request_status and st is not None and st.online

    async def async_press(self) -> None:
        await self.hub.async_test_alarm(self.device_id)
