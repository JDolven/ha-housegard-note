"""Housegard Note: smoke detectors via local relay of the hub's cloud traffic."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN
from .hub import HousegardHub

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR]

type HousegardConfigEntry = ConfigEntry[HousegardHub]


async def async_setup_entry(hass: HomeAssistant, entry: HousegardConfigEntry) -> bool:
    hub = HousegardHub(hass, entry)
    try:
        await hub.async_start()
    except OSError as err:
        raise ConfigEntryNotReady(f"Kan ikke lytte på porten: {err}") from err
    # Create the hub device first, so that the detectors can point to it
    # with via_device_id (via_device is deprecated since HA 2026.9).
    hub.device_id = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name="Housegard Note hub",
        manufacturer="Housegard",
        model="GW124NX",
    ).id
    entry.runtime_data = hub
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HousegardConfigEntry) -> bool:
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_stop()
    return unload_ok
