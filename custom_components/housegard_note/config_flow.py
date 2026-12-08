"""Config flow for Housegard Note."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PORT
import homeassistant.helpers.config_validation as cv

from .const import (
    CONF_UPSTREAM_HOST,
    CONF_UPSTREAM_PORT,
    DEFAULT_PORT,
    DEFAULT_UPSTREAM_HOST,
    DEFAULT_UPSTREAM_PORT,
    DOMAIN,
)

SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PORT, default=DEFAULT_PORT): cv.port,
        vol.Required(CONF_UPSTREAM_HOST, default=DEFAULT_UPSTREAM_HOST): cv.string,
        vol.Required(CONF_UPSTREAM_PORT, default=DEFAULT_UPSTREAM_PORT): cv.port,
    }
)


class HousegardNoteConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="Housegard Note", data=user_input)
        return self.async_show_form(step_id="user", data_schema=SCHEMA)
