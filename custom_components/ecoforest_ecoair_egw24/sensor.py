"""Sensors."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import EcoforestCoordinator
from .protocol import SENSORS

M = SensorStateClass.MEASUREMENT

KINDS: dict[str, dict] = {
    "temperature": dict(device_class=SensorDeviceClass.TEMPERATURE, native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=M),
    "temperature_delta": dict(native_unit_of_measurement=UnitOfTemperature.KELVIN, state_class=M),
    "pressure": dict(device_class=SensorDeviceClass.PRESSURE, native_unit_of_measurement=UnitOfPressure.BAR, state_class=M),
    "power": dict(device_class=SensorDeviceClass.POWER, native_unit_of_measurement=UnitOfPower.WATT, state_class=M),
    "percent": dict(native_unit_of_measurement=PERCENTAGE, state_class=M),
    "speed": dict(native_unit_of_measurement=REVOLUTIONS_PER_MINUTE, state_class=M),
    "energy": dict(device_class=SensorDeviceClass.ENERGY, native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR, state_class=SensorStateClass.TOTAL_INCREASING),
    "measurement": dict(state_class=M),
    "text": dict(),
    "enum": dict(device_class=SensorDeviceClass.ENUM),
    # rolling / closed periods: energy, but no long-term statistics
    "energy_period": dict(device_class=SensorDeviceClass.ENERGY, native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR),
    "hours": dict(device_class=SensorDeviceClass.DURATION, native_unit_of_measurement=UnitOfTime.HOURS, state_class=SensorStateClass.TOTAL_INCREASING),
    "count": dict(state_class=SensorStateClass.TOTAL_INCREASING),
}

# Refrigerant-circuit internals are diagnostics; hide them from default dashboards.
DIAGNOSTIC = {
    "suction_pressure", "discharge_pressure", "suction_temperature", "discharge_temperature",
    "superheat", "condensing_temperature", "evaporation_temperature", "expansion_valve_opening",
    "circuit_pump_regulation", "compressor_hours", "compressor_starts", "compressor_starts_per_hour",
    "inverter_temperature", "evaporator_delta_t",
    "heating_curve_design_outdoor", "heating_curve_design_supply", "heating_curve_mild_outdoor",
    "heating_curve_mild_supply", "night_mode_start", "night_mode_end", "night_mode_compressor_max",
    "night_mode_fan_max", "heating_cutoff_temperature", "program", "heat_pump_state",
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: EcoforestCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        EcoforestSensor(coordinator, entry, key, definition.kind, definition.options)
        for key, definition in SENSORS.items()
    )


class EcoforestSensor(CoordinatorEntity[EcoforestCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(
        self, coordinator: EcoforestCoordinator, entry: ConfigEntry, key: str, kind: str, options: tuple[str, ...]
    ) -> None:
        super().__init__(coordinator)
        extra = {"options": list(options)} if kind == "enum" else {}
        self.entity_description = SensorEntityDescription(
            key=key,
            translation_key=key,
            entity_category=EntityCategory.DIAGNOSTIC if key in DIAGNOSTIC else None,
            **KINDS[kind],
            **extra,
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
    def native_value(self):
        return self.coordinator.data.values.get(self.entity_description.key)

    @property
    def available(self) -> bool:
        return super().available and self.native_value is not None
