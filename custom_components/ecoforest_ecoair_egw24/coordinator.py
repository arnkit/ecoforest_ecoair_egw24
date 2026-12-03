"""Polling coordinator."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import intervals_from_options
from .protocol import EasynetClient, EcoforestAuthError, EcoforestError, Snapshot

_LOGGER = logging.getLogger(__name__)


class EcoforestCoordinator(DataUpdateCoordinator[Snapshot]):
    def __init__(self, hass: HomeAssistant, client: EasynetClient, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name="ecoforest_ecoair_egw24",
            # One poll per live interval; slower sections are read inside the
            # poll when they are due.
            update_interval=timedelta(seconds=intervals_from_options(entry.options)["live"]),
            config_entry=entry,
        )
        self.client = client

    async def _async_update_data(self) -> Snapshot:
        try:
            snapshot = await self.client.snapshot()
        except EcoforestAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except EcoforestError as err:
            raise UpdateFailed(str(err)) from err
        if snapshot.failed_operations:
            _LOGGER.debug("Optional operations not available: %s", snapshot.failed_operations)
        return snapshot
