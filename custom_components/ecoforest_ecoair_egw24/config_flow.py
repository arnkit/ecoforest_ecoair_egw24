"""Config flow."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME

from . import build_client
from .const import (
    CONF_PROTOCOL,
    DEFAULT_PORT,
    DEFAULT_PROTOCOL,
    DOMAIN,
    MANUFACTURER,
    MAX_SCAN_INTERVAL,
    MAX_SECTION_INTERVAL,
    MIN_SCAN_INTERVAL,
    MODEL,
    intervals_from_options,
    option_key,
)
from .protocol import OP_INSTALLER_GENERAL, EcoforestAuthError, EcoforestConnectionError
from .url import valid_host

_LOGGER = logging.getLogger(__name__)

def _schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_PROTOCOL, default=defaults.get(CONF_PROTOCOL, DEFAULT_PROTOCOL)): SelectSelector(
                SelectSelectorConfig(options=["https", "http"], mode=SelectSelectorMode.DROPDOWN)
            ),
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): str,
            vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): NumberSelector(
                NumberSelectorConfig(min=1, max=65535, step=1, mode=NumberSelectorMode.BOX)
            ),
            vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, "")): str,
            vol.Required(CONF_PASSWORD): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        }
    )


class EcoforestEgw24ConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> EcoforestOptionsFlow:
        return EcoforestOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = {
                **user_input,
                CONF_HOST: user_input[CONF_HOST].strip(),
                CONF_PORT: int(user_input[CONF_PORT]),
                CONF_USERNAME: user_input[CONF_USERNAME].strip(),
            }
        if user_input is not None and not valid_host(user_input[CONF_HOST]):
            errors[CONF_HOST] = "invalid_host"
        elif user_input is not None:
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

        return self.async_show_form(
            step_id="user", data_schema=_schema(user_input or {}), errors=errors
        )


class EcoforestOptionsFlow(OptionsFlowWithReload):
    """Polling interval per section. Saving reloads the entry, so new values apply at once."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={key: int(value) for key, value in user_input.items()}
            )
        current = intervals_from_options(self.config_entry.options)
        fields = {}
        for section, seconds in current.items():
            maximum = MAX_SCAN_INTERVAL if section == "live" else MAX_SECTION_INTERVAL
            fields[vol.Required(option_key(section), default=seconds)] = NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=maximum,
                    step=1,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            )
        return self.async_show_form(step_id="init", data_schema=vol.Schema(fields))
