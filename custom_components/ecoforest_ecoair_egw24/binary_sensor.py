"""Binary sensors (read-only)."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity, BinarySensorEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import EcoforestCoordinator
from .protocol import BINARY_SENSORS

ICONS = {
    "defrost": "mdi:snowflake-melt",
    "heating_demand": "mdi:radiator",
    "heating_enabled": "mdi:radiator-disabled",
    "night_mode": "mdi:weather-night",
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: EcoforestCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(EcoforestBinarySensor(coordinator, entry, key) for key in BINARY_SENSORS)


class EcoforestBinarySensor(CoordinatorEntity[EcoforestCoordinator], BinarySensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: EcoforestCoordinator, entry: ConfigEntry, key: str) -> None:
        super().__init__(coordinator)
        self.entity_description = BinarySensorEntityDescription(
            key=key, translation_key=key, icon=ICONS.get(key),
            entity_category=EntityCategory.DIAGNOSTIC if key in ("heating_enabled", "night_mode") else None,
        )
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(entry.unique_id))},
            name=f"{MANUFACTURER} ecoAIR",
            manufacturer=MANUFACTURER,
            model=MODEL,
            serial_number=entry.unique_id,
        )

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.values.get(self.entity_description.key)

    @property
    def available(self) -> bool:
        return super().available and self.is_on is not None
