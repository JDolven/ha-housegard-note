"""Button for asking the hub for status."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import HousegardConfigEntry
from .entity import HubEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HousegardConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([RequestStatusButton(entry.runtime_data)])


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
