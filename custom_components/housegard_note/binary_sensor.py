"""Binary sensors for Housegard Note."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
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
        async_add_entities([DetectorOnline(hub, did), DetectorProblem(hub, did)])

    async_add_entities([HubConnected(hub), CloudConnected(hub)])
    for did in list(hub.detectors):
        add_detector(did)
    entry.async_on_unload(async_dispatcher_connect(hass, hub.signal_new, add_detector))


class DetectorOnline(DetectorEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_name = "Tilkoblet"

    def __init__(self, hub, did) -> None:
        super().__init__(hub, did, "online")

    @property
    def is_on(self) -> bool | None:
        return self.status.online if self.status else None


class DetectorProblem(DetectorEntity, BinarySensorEntity):
    """On when the detector reports a state other than normal (0xAA).

    The meaning of the other state codes (alarm, test, low battery ...) is not
    mapped yet; the raw value is in the Status sensor and in the log.
    """

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_name = "Avvik"

    def __init__(self, hub, did) -> None:
        super().__init__(hub, did, "problem")

    @property
    def is_on(self) -> bool | None:
        st = self.status
        if st is None:
            return None
        return not st.normal


class HubConnected(HubEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_name = "Hub tilkoblet"

    def __init__(self, hub) -> None:
        super().__init__(hub, "connected")

    @property
    def is_on(self) -> bool:
        return self.hub.hub_connected


class CloudConnected(HubEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_name = "Sky tilkoblet"

    def __init__(self, hub) -> None:
        super().__init__(hub, "cloud")

    @property
    def is_on(self) -> bool:
        return self.hub.cloud_connected
