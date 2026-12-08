"""Base entities for Housegard Note."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .hub import HousegardHub
from .protocol import DetectorStatus


class HousegardEntity(Entity):
    """Updated by the hub's update signal."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: HousegardHub) -> None:
        self.hub = hub

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, self.hub.signal_update, self.async_write_ha_state)
        )


class HubEntity(HousegardEntity):
    def __init__(self, hub: HousegardHub, key: str) -> None:
        super().__init__(hub)
        self._attr_unique_id = f"{hub.entry.entry_id}_hub_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, hub.entry.entry_id)},
            name="Housegard Note hub",
            manufacturer="Housegard",
            model="GW124NX",
        )


class DetectorEntity(HousegardEntity):
    def __init__(self, hub: HousegardHub, device_id: int, key: str) -> None:
        super().__init__(hub)
        self.device_id = device_id
        self._attr_unique_id = f"{hub.entry.entry_id}_{device_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{hub.entry.entry_id}_{device_id}")},
            name=f"Røykvarsler {device_id}",
            manufacturer="Housegard",
            model="Note røykvarsler",
            via_device=(DOMAIN, hub.entry.entry_id),
        )

    @property
    def status(self) -> DetectorStatus | None:
        return self.hub.detectors.get(self.device_id)
