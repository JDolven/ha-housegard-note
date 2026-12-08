"""Housegard Note: smoke detectors via local relay of the hub's cloud traffic."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .hub import HousegardHub

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR]

type HousegardConfigEntry = ConfigEntry[HousegardHub]


async def async_setup_entry(hass: HomeAssistant, entry: HousegardConfigEntry) -> bool:
    hub = HousegardHub(hass, entry)
    try:
        await hub.async_start()
    except OSError as err:
        raise ConfigEntryNotReady(f"Kan ikke lytte på porten: {err}") from err
    entry.runtime_data = hub
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HousegardConfigEntry) -> bool:
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_stop()
    return unload_ok
