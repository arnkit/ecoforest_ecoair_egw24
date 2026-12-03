"""Config flow."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME

from . import build_client
from .const import DOMAIN, MANUFACTURER, MODEL
from .protocol import OP_INSTALLER_GENERAL, EcoforestAuthError, EcoforestConnectionError

_LOGGER = logging.getLogger(__name__)

SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST, default="https://"): str,
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)


class EcoforestEgw24ConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            client = build_client(self.hass, user_input)
            try:
                await client.read(OP_INSTALLER_GENERAL)
            except EcoforestAuthError:
                errors["base"] = "invalid_auth"
            except EcoforestConnectionError as err:
                _LOGGER.warning("Gateway check failed: %s", err)
                errors["base"] = "cannot_connect"
            else:
                # The serial number (the login name) identifies the unit.
                await self.async_set_unique_id(user_input[CONF_USERNAME])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=f"{MANUFACTURER} {MODEL}", data=user_input)

        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)
