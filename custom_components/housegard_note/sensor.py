"""Sensors for Housegard Note."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory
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
        async_add_entities(
            [BatterySensor(hub, did), SignalSensor(hub, did), StatusSensor(hub, did)]
        )

    async_add_entities([LastMessageSensor(hub)])
    for did in list(hub.detectors):
        add_detector(did)
    entry.async_on_unload(async_dispatcher_connect(hass, hub.signal_new, add_detector))


class BatterySensor(DetectorEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_name = "Batteri"

    def __init__(self, hub, did) -> None:
        super().__init__(hub, did, "battery")

    @property
    def native_value(self) -> int | None:
        return self.status.battery if self.status else None


class SignalSensor(DetectorEntity, SensorEntity):
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:signal"
    _attr_name = "Signal"

    def __init__(self, hub, did) -> None:
        super().__init__(hub, did, "signal")

    @property
    def native_value(self) -> int | None:
        return self.status.signal if self.status else None


class StatusSensor(DetectorEntity, SensorEntity):
    """Raw status, so that unknown codes (alarm etc.) can be seen and learned."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:code-braces"
    _attr_name = "Status"

    def __init__(self, hub, did) -> None:
        super().__init__(hub, did, "status")

    @property
    def native_value(self) -> str | None:
        return self.status.raw if self.status else None

    @property
    def extra_state_attributes(self) -> dict[str, int | None] | None:
        st = self.status
        if not st or not st.online:
            return None
        return {"tilstand": st.state, "ukjent_byte": st.extra}


class LastMessageSensor(HubEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_name = "Siste melding"

    def __init__(self, hub) -> None:
        super().__init__(hub, "last_message")

    @property
    def native_value(self) -> datetime | None:
        return self.hub.last_message
