"""Ecoforest ecoAIR via Easynet EGW24 -- read-only."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.httpx_client import create_async_httpx_client

from .const import DOMAIN, intervals_from_options
from .coordinator import EcoforestCoordinator
from .protocol import EasynetClient
from .url import gateway_url

# Read-only by design: sensors only, no switch, number or button platform.
PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]


def build_client(hass: HomeAssistant, data: dict, options: dict | None = None) -> EasynetClient:
    """Client for one gateway.

    The gateway serves HTTPS on port 8000 with a self-signed certificate, so
    certificate verification is off. Keep the gateway on a segment that only
    Home Assistant can reach.
    """
    http = create_async_httpx_client(hass, verify_ssl=False)
    return EasynetClient(
        http,
        gateway_url(data),
        data[CONF_USERNAME],
        data[CONF_PASSWORD],
        intervals=intervals_from_options(options or {}),
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = EcoforestCoordinator(hass, build_client(hass, entry.data, entry.options), entry)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok
