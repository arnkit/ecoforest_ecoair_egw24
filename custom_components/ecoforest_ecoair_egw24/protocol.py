"""Read-only client for the Ecoforest Easynet EGW24 gateway (ecoAIR).

EGW24 firmware rejects the generic register reads (op 2001/2002 return -4).
Instead, the gateway's own web interface reads fixed "page" operations
(2148, 2149, 2151, ...) that return a whole block of values. This module
reads only those operations. It has no Home Assistant dependency so it can be
tested on its own.

Field positions and scaling are taken from the gateway's own web UI
(informacion_1_instalador.js), which labels every index it reads.

Safety: only operation numbers in READ_OPERATIONS are ever sent. Write
operations (2011, 2012) are refused before any network I/O.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from dataclasses import dataclass, field
from typing import Any, Callable

import httpx

_LOGGER = logging.getLogger(__name__)

CGI_PATH = "/recepcion_datos_4.cgi"

OP_INSTALLER_GENERAL = 2148
OP_INSTALLER_ENERGY = 2149
OP_INSTALLER_SETPOINTS = 2151
OP_INSTALLER_COMPRESSOR = 2153
OP_ALARMS = 1079
OP_ENERGY_TODAY = 2137
OP_ENERGY_MONTH = 2140
OP_SETTINGS_HEATING_CURVE = 2107
OP_SETTINGS_HEATING = 2108
OP_SETTINGS_SCHEDULE = 2109
OP_SETTINGS_SYSTEM = 2110
OP_YEAR_DHW_HEATING = 2141
OP_YEAR_ELECTRIC = 2143
OP_YEAR_PUMPS = 2154

#: Every operation this client may send. Anything else is refused.
READ_OPERATIONS = frozenset(
    {
        OP_INSTALLER_GENERAL,
        OP_INSTALLER_ENERGY,
        OP_INSTALLER_SETPOINTS,
        OP_INSTALLER_COMPRESSOR,
        OP_ALARMS,
        OP_ENERGY_TODAY,
        OP_ENERGY_MONTH,
        OP_SETTINGS_HEATING_CURVE,
        OP_SETTINGS_HEATING,
        OP_SETTINGS_SCHEDULE,
        OP_SETTINGS_SYSTEM,
        OP_YEAR_DHW_HEATING,
        OP_YEAR_ELECTRIC,
        OP_YEAR_PUMPS,
    }
)

#: Polling sections: name -> (operations, default seconds between reads).
#: "live" is read at every poll and sets the poll rate; a section with a longer
#: interval is read at the first poll after its interval has passed, so its
#: effective interval is a multiple of the live interval. All intervals can be
#: changed in the integration options.
POLL_SECTIONS: dict[str, tuple[tuple[int, ...], int]] = {
    "live": ((OP_INSTALLER_GENERAL, OP_INSTALLER_ENERGY, OP_INSTALLER_SETPOINTS), 30),
    "alarms": ((OP_ALARMS,), 30),
    "compressor": ((OP_INSTALLER_COMPRESSOR,), 60),
    "energy": ((OP_ENERGY_TODAY, OP_ENERGY_MONTH), 60),
    "settings": (
        (OP_SETTINGS_HEATING_CURVE, OP_SETTINGS_HEATING, OP_SETTINGS_SCHEDULE, OP_SETTINGS_SYSTEM),
        600,
    ),
    "history": ((OP_YEAR_DHW_HEATING, OP_YEAR_ELECTRIC, OP_YEAR_PUMPS), 3600),
}
LIVE_SECTION = "live"
DEFAULT_INTERVALS: dict[str, int] = {name: seconds for name, (_, seconds) in POLL_SECTIONS.items()}
SECTION_OF: dict[int, str] = {op: name for name, (ops, _) in POLL_SECTIONS.items() for op in ops}
POLL_OPERATIONS: tuple[int, ...] = tuple(SECTION_OF)

#: Operations whose failure must not fail the whole update (not every
#: firmware populates them): everything outside the live section.
OPTIONAL_OPERATIONS = frozenset(op for op, name in SECTION_OF.items() if name != LIVE_SECTION)

#: Tolerance for timer jitter when checking whether a section is due.
_DUE_SLACK = 1.0

#: Pseudo block carrying the current calendar month (1-12) for the history sensors.
CONTEXT_MONTH = 0

#: The controller reports absent probes / unused setpoints as large negative
#: values (seen: -999.9, -996.9, -99.9). Nothing this unit measures goes that low.
PROBE_MISSING = -90.0


class EcoforestError(Exception):
    """Base error."""


class EcoforestAuthError(EcoforestError):
    """Credentials rejected (HTTP 401/403)."""


class EcoforestConnectionError(EcoforestError):
    """Gateway not reachable or returned something unusable."""


class EcoforestResponseError(EcoforestConnectionError):
    """Gateway answered, but with an error code or an unexpected format."""

    def __init__(self, operation: int, message: str) -> None:
        super().__init__(f"op {operation}: {message}")
        self.operation = operation


@dataclass(frozen=True)
class Field:
    """One line of a page operation response."""

    key: str | None  # "AS" for "AS=01C2", None for a bare "01C2"
    raw: str  # four hex digits (or a short code such as "N" for alarms)


def parse_response(operation: int, text: str) -> list[Field]:
    """Parse a page operation response.

    Expected shape::

        error_<op>=0        (alarms: error_get_alarmas=0)
        <value or KEY=value>
        ...
        0

    Raises EcoforestResponseError for a non-zero error code or any other shape.
    """
    lines = [line.strip() for line in text.replace("\r", "").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    if len(lines) < 2:
        raise EcoforestResponseError(operation, "response too short")

    header = lines[0]
    if not header.startswith("error_") or "=" not in header:
        raise EcoforestResponseError(operation, f"unexpected header {header[:40]!r}")
    code = header.split("=", 1)[1]
    if code != "0":
        raise EcoforestResponseError(operation, f"gateway error code {code}")
    if lines[-1] != "0":
        raise EcoforestResponseError(operation, "missing trailing status line")

    fields = []
    for line in lines[1:-1]:
        if not line:
            continue
        if "=" in line:
            key, raw = line.split("=", 1)
            fields.append(Field(key.strip(), raw.strip()))
        else:
            fields.append(Field(None, line))
    return fields


def signed(raw: str) -> int:
    """Decode a 16-bit two's complement hex word."""
    value = int(raw, 16)
    return value - 65536 if value >= 32768 else value


def tenths(raw: str) -> float | None:
    """Decode a signed word in tenths; map missing-probe markers to None."""
    value = round(signed(raw) / 10, 1)
    return None if value <= PROBE_MISSING else value


@dataclass(frozen=True)
class SensorDef:
    """Where a value comes from and how to decode it."""

    operation: int
    decode: Callable[[dict[int, list[Field]]], Any]
    kind: str  # temperature | temperature_delta | pressure | power | percent | speed | energy | energy_period | hours | count | enum | binary | text | measurement
    options: tuple[str, ...] = ()  # for kind "enum"


def _pos(operation: int, index: int, conv: Callable[[str], Any] = tenths):
    def decode(blocks: dict[int, list[Field]]):
        fields = blocks.get(operation)
        if fields is None or index >= len(fields):
            return None
        return conv(fields[index].raw)

    return decode


def _key(operation: int, key: str, conv: Callable[[str], Any] = tenths):
    def decode(blocks: dict[int, list[Field]]):
        for item in blocks.get(operation) or []:
            if item.key == key:
                return conv(item.raw)
        return None

    return decode


def _int(raw: str) -> int:
    return signed(raw)


def _text(raw: str) -> str:
    return raw


# --- power (op 2149) --------------------------------------------------------
# Index 0 ("pu") is the unit the controller reports power in, in tenths:
# 10 = W, 20 = 0.1 kW, 30 = 0.1 MW (informacion_1_instalador.js).

_POWER_FACTOR_W = {1: 1, 2: 100, 3: 100_000}


def _power_factor(blocks: dict[int, list[Field]]) -> int | None:
    fields = blocks.get(OP_INSTALLER_ENERGY)
    if not fields:
        return None
    return _POWER_FACTOR_W.get(round(signed(fields[0].raw) / 10))


def _power(index: int):
    def decode(blocks: dict[int, list[Field]]):
        factor = _power_factor(blocks)
        fields = blocks.get(OP_INSTALLER_ENERGY)
        if factor is None or fields is None or index >= len(fields):
            return None
        return signed(fields[index].raw) * factor

    return decode


def _electric_power(blocks: dict[int, list[Field]]):
    """weci, plus the circulation pump consumption when the UI includes it (eccop=1)."""
    fields = blocks.get(OP_INSTALLER_ENERGY)
    factor = _power_factor(blocks)
    if factor is None or fields is None or len(fields) < 32:
        return None
    raw = signed(fields[3].raw)
    if signed(fields[31].raw) == 1:
        raw += signed(fields[30].raw)
    return raw * factor


# Energy unit flags (DAU/MAU, DAAB/MAAB, last word of op 2154) are in tenths:
# 10 = Wh, 20 = kWh, 30 = MWh; values themselves are in tenths of that unit.
_ENERGY_TO_KWH = {1: 0.001, 2: 1, 3: 1000}


def _energy_factor(raw_flag: str | None) -> float | None:
    if raw_flag is None:
        return None
    return _ENERGY_TO_KWH.get(round(signed(raw_flag) / 10))


def _keyed(blocks: dict[int, list[Field]], operation: int) -> dict[str, str]:
    return {item.key: item.raw for item in blocks.get(operation) or [] if item.key}


def _energy(operation: int, key: str, unit_key: str):
    """Energy counter in kWh, scaled by the unit flag the controller sends with it."""

    def decode(blocks: dict[int, list[Field]]):
        values = _keyed(blocks, operation)
        factor = _energy_factor(values.get(unit_key))
        if key not in values or factor is None:
            return None
        return round(signed(values[key]) / 10 * factor, 3)

    return decode


def _include_pumps(blocks: dict[int, list[Field]]) -> bool:
    """Op 2149 index 31: the controller counts circulation pumps as consumption."""
    fields = blocks.get(OP_INSTALLER_ENERGY)
    return bool(fields and len(fields) > 31 and signed(fields[31].raw) == 1)


def _spf_month(blocks: dict[int, list[Field]]):
    heat = _energy(OP_ENERGY_MONTH, "MH", "MAU")(blocks)
    electric = _energy(OP_ENERGY_MONTH, "ME", "MAU")(blocks)
    if electric and _include_pumps(blocks):
        electric += _energy(OP_ENERGY_MONTH, "MCI", "MAU")(blocks) or 0
    if heat is None or not electric:
        return None
    return round(heat / electric, 2)


# --- monthly history (ops 2141 / 2143 / 2154), slot per calendar month --------
_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def _current_month(blocks: dict[int, list[Field]]) -> int | None:
    context = blocks.get(CONTEXT_MONTH)
    return int(context[0].raw) if context else None


def _history(blocks: dict[int, list[Field]], series: str) -> list[float] | None:
    """Twelve monthly values in kWh (index 0 = January) for heating, electric or pumps."""
    unit_flag = _keyed(blocks, OP_YEAR_DHW_HEATING).get("MAU")
    factor = _energy_factor(unit_flag)
    if factor is None:
        return None
    if series == "pumps":
        fields = blocks.get(OP_YEAR_PUMPS)
        if not fields or len(fields) < 12:
            return None
        raws = [f.raw for f in fields[:12]]
    else:
        operation, suffix = {"heating": (OP_YEAR_DHW_HEATING, "H"), "electric": (OP_YEAR_ELECTRIC, "E")}[series]
        values = _keyed(blocks, operation)
        raws = [values.get(m + suffix) for m in _MONTHS]
        if None in raws:
            return None
    return [round(signed(r) / 10 * factor, 3) for r in raws]


def _last_month(series: str):
    def decode(blocks: dict[int, list[Field]]):
        month, values = _current_month(blocks), _history(blocks, series)
        if month is None or values is None:
            return None
        return values[(month - 2) % 12]

    return decode


def _spf_last_month(blocks: dict[int, list[Field]]):
    heat = _last_month("heating")(blocks)
    electric = _last_month("electric")(blocks)
    if electric and _include_pumps(blocks):
        electric += _last_month("pumps")(blocks) or 0
    if heat is None or not electric:
        return None
    return round(heat / electric, 2)


def _last_12_months(series: str):
    """Eleven completed months from the history plus the running month (op 2140)."""

    def decode(blocks: dict[int, list[Field]]):
        month, values = _current_month(blocks), _history(blocks, series)
        key = {"heating": "MH", "electric": "ME", "pumps": "MCI"}[series]
        running = _energy(OP_ENERGY_MONTH, key, "MAU")(blocks)
        if month is None or values is None or running is None:
            return None
        return round(sum(v for i, v in enumerate(values) if i != month - 1) + running, 1)

    return decode


def _spf_12_months(blocks: dict[int, list[Field]]):
    heat = _last_12_months("heating")(blocks)
    electric = _last_12_months("electric")(blocks)
    if electric and _include_pumps(blocks):
        electric += _last_12_months("pumps")(blocks) or 0
    if heat is None or not electric:
        return None
    return round(heat / electric, 2)


# --- settings pages (keyed; some values are bare digits, not 4-digit hex) -------
def _setting(operation: int, key: str, conv: Callable[[str], Any] = tenths):
    def decode(blocks: dict[int, list[Field]]):
        raw = _keyed(blocks, operation).get(key)
        return None if raw is None else conv(raw)

    return decode


def _flag(raw: str) -> bool:
    return int(raw, 16) != 0


def _clock(operation: int, hour_key: str, minute_key: str):
    def decode(blocks: dict[int, list[Field]]):
        values = _keyed(blocks, operation)
        if hour_key not in values or minute_key not in values:
            return None
        return f"{signed(values[hour_key]):02d}:{signed(values[minute_key]):02d}"

    return decode


def _choice(operation: int, key: str, options: tuple[str, ...]):
    def decode(blocks: dict[int, list[Field]]):
        raw = _keyed(blocks, operation).get(key)
        if raw is None:
            return None
        index = signed(raw)
        return options[index] if 0 <= index < len(options) else None

    return decode


HEAT_PUMP_STATES = ("off", "on", "emergency")
PROGRAMS = ("winter", "summer", "auto", "combined", "remote")


def _heating_demand(blocks: dict[int, list[Field]]):
    fields = blocks.get(OP_INSTALLER_ENERGY)
    if not fields or len(fields) <= 7:
        return None
    return signed(fields[7].raw) != 0


def _joined(operation: int, high: int, low: int, factor: int):
    """Counter split over two words, shown by the web UI as high and low concatenated
    (hours: 3 digits per word, starts: 4 digits per word)."""

    def decode(blocks: dict[int, list[Field]]):
        fields = blocks.get(operation)
        if fields is None or max(high, low) >= len(fields):
            return None
        return signed(fields[high].raw) * factor + signed(fields[low].raw)

    return decode


def _starts_per_hour(blocks: dict[int, list[Field]]):
    """Web UI: integer part at index 1, three decimals at index 0."""
    fields = blocks.get(OP_INSTALLER_COMPRESSOR)
    if fields is None or len(fields) < 2:
        return None
    return round(signed(fields[1].raw) + signed(fields[0].raw) / 1000, 3)


def _cop(blocks: dict[int, list[Field]]):
    heat = _power(1)(blocks)
    electric = _electric_power(blocks)
    if not heat or not electric:
        return None  # no heating output is "no COP", not a COP of 0
    return round(heat / electric, 2)


# --- operating mode / defrost (op 2148) ------------------------------------
# Production mode flags as the web UI (principal.js) reads them:
# index 25 = DHW, 26 = heating, 29 = pool; 1 = producing, 2 = screed drying
# (heating) / legionella (DHW), 4 = defrosting. The defrost icon is shown when
# any of the three is 4.
_HEATING_MODES = {0: "off", 1: "heating", 2: "screed_drying", 4: "defrost"}
_MODE_INDEXES = (25, 26, 29)


def _mode_flags(blocks: dict[int, list[Field]]) -> list[int] | None:
    fields = blocks.get(OP_INSTALLER_GENERAL)
    if fields is None or max(_MODE_INDEXES) >= len(fields):
        return None
    return [signed(fields[i].raw) for i in _MODE_INDEXES]


def _defrost(blocks: dict[int, list[Field]]) -> bool | None:
    flags = _mode_flags(blocks)
    return None if flags is None else 4 in flags


def _operating_mode(blocks: dict[int, list[Field]]) -> str | None:
    flags = _mode_flags(blocks)
    if flags is None:
        return None
    if 4 in flags:
        return "defrost"
    return _HEATING_MODES.get(flags[1])


OPERATING_MODES = ["off", "heating", "screed_drying", "defrost"]

SENSORS: dict[str, SensorDef] = {
    "operating_mode": SensorDef(OP_INSTALLER_GENERAL, _operating_mode, "enum", tuple(OPERATING_MODES)),
    # op 2148 -- general installer page
    "outdoor_temperature": SensorDef(OP_INSTALLER_GENERAL, _pos(2148, 21), "temperature"),
    "circuit_supply_temperature": SensorDef(OP_INSTALLER_GENERAL, _pos(2148, 22), "temperature"),
    "circuit_return_temperature": SensorDef(OP_INSTALLER_GENERAL, _pos(2148, 19), "temperature"),
    "circuit_pressure": SensorDef(OP_INSTALLER_GENERAL, _pos(2148, 18), "pressure"),
    "circuit_pump_regulation": SensorDef(OP_INSTALLER_GENERAL, _pos(2148, 16), "percent"),
    # rvea: fan regulation of the unit. Index 31 (rvau, aerotherm fan for
    # hybrid installations) is not exposed; it reads 0 on an ecoAIR.
    "fan_speed": SensorDef(OP_INSTALLER_GENERAL, _pos(2148, 30), "percent"),
    # op 2149 -- energy / refrigerant page
    "heating_power": SensorDef(OP_INSTALLER_ENERGY, _power(1), "power"),
    "cooling_power": SensorDef(OP_INSTALLER_ENERGY, _power(2), "power"),
    "electric_power": SensorDef(OP_INSTALLER_ENERGY, _electric_power, "power"),
    "cop": SensorDef(OP_INSTALLER_ENERGY, _cop, "measurement"),
    "suction_pressure": SensorDef(OP_INSTALLER_ENERGY, _pos(2149, 19), "pressure"),
    "discharge_pressure": SensorDef(OP_INSTALLER_ENERGY, _pos(2149, 20), "pressure"),
    "suction_temperature": SensorDef(OP_INSTALLER_ENERGY, _pos(2149, 21), "temperature"),
    "expansion_valve_opening": SensorDef(OP_INSTALLER_ENERGY, _pos(2149, 22, _int), "percent"),
    "compressor_load": SensorDef(OP_INSTALLER_ENERGY, _pos(2149, 23), "percent"),
    "compressor_speed": SensorDef(OP_INSTALLER_ENERGY, _pos(2149, 24, _int), "speed"),
    "discharge_temperature": SensorDef(OP_INSTALLER_ENERGY, _pos(2149, 25), "temperature"),
    "superheat": SensorDef(OP_INSTALLER_ENERGY, _pos(2149, 26), "temperature_delta"),
    "condensing_temperature": SensorDef(OP_INSTALLER_ENERGY, _pos(2149, 27), "temperature"),
    "evaporation_temperature": SensorDef(OP_INSTALLER_ENERGY, _pos(2149, 28), "temperature"),
    # op 2151 -- setpoints / tanks page
    "heating_setpoint_dg1": SensorDef(OP_INSTALLER_SETPOINTS, _pos(2151, 0), "temperature"),
    "buffer_temperature_heating": SensorDef(OP_INSTALLER_SETPOINTS, _pos(2151, 20), "temperature"),
    "buffer_setpoint_heating": SensorDef(OP_INSTALLER_SETPOINTS, _pos(2151, 21), "temperature"),
    "dhw_setpoint": SensorDef(OP_INSTALLER_SETPOINTS, _pos(2151, 26), "temperature"),
    "dhw_temperature": SensorDef(OP_INSTALLER_SETPOINTS, _pos(2151, 28), "temperature"),
    # op 2153 -- compressor / defrost page (optional)
    "compressor_hours": SensorDef(OP_INSTALLER_COMPRESSOR, _joined(2153, 27, 28, 1000), "hours"),
    "compressor_starts": SensorDef(OP_INSTALLER_COMPRESSOR, _joined(2153, 2, 3, 10000), "count"),
    "compressor_starts_per_hour": SensorDef(OP_INSTALLER_COMPRESSOR, _starts_per_hour, "measurement"),
    "inverter_temperature": SensorDef(OP_INSTALLER_COMPRESSOR, _pos(2153, 4, _int), "temperature"),
    "evaporator_delta_t": SensorDef(OP_INSTALLER_COMPRESSOR, _pos(2153, 5), "temperature_delta"),
    "frost_level": SensorDef(OP_INSTALLER_COMPRESSOR, _pos(2153, 6), "percent"),
    # optional blocks
    "alarm": SensorDef(OP_ALARMS, _key(OP_ALARMS, "get_alarmas", _text), "text"),
    "energy_electric_today": SensorDef(OP_ENERGY_TODAY, _energy(2137, "DE", "DAU"), "energy"),
    "energy_heating_today": SensorDef(OP_ENERGY_TODAY, _energy(2137, "DH", "DAU"), "energy"),
    "energy_electric_month": SensorDef(OP_ENERGY_MONTH, _energy(2140, "ME", "MAU"), "energy"),
    "energy_heating_month": SensorDef(OP_ENERGY_MONTH, _energy(2140, "MH", "MAU"), "energy"),
    "energy_pumps_today": SensorDef(OP_ENERGY_TODAY, _energy(2137, "DCI", "DAU"), "energy"),
    "energy_pumps_month": SensorDef(OP_ENERGY_MONTH, _energy(2140, "MCI", "MAU"), "energy"),
    "energy_heater_today": SensorDef(OP_ENERGY_TODAY, _energy(2137, "DBEH", "DAAB"), "energy"),
    "energy_heater_month": SensorDef(OP_ENERGY_MONTH, _energy(2140, "MBEH", "MAAB"), "energy"),
    "spf_month": SensorDef(OP_ENERGY_MONTH, _spf_month, "measurement"),
    # monthly history (hourly)
    "energy_heating_last_month": SensorDef(OP_YEAR_DHW_HEATING, _last_month("heating"), "energy_period"),
    "energy_electric_last_month": SensorDef(OP_YEAR_ELECTRIC, _last_month("electric"), "energy_period"),
    "energy_pumps_last_month": SensorDef(OP_YEAR_PUMPS, _last_month("pumps"), "energy_period"),
    "spf_last_month": SensorDef(OP_YEAR_ELECTRIC, _spf_last_month, "measurement"),
    "energy_heating_12_months": SensorDef(OP_YEAR_DHW_HEATING, _last_12_months("heating"), "energy_period"),
    "energy_electric_12_months": SensorDef(OP_YEAR_ELECTRIC, _last_12_months("electric"), "energy_period"),
    "spf_12_months": SensorDef(OP_YEAR_ELECTRIC, _spf_12_months, "measurement"),
    # settings (every 10 min)
    "heat_pump_state": SensorDef(OP_SETTINGS_SYSTEM, _choice(2110, "KO", HEAT_PUMP_STATES), "enum", HEAT_PUMP_STATES),
    "program": SensorDef(OP_SETTINGS_SYSTEM, _choice(2110, "OPK", PROGRAMS), "enum", PROGRAMS),
    "heating_cutoff_temperature": SensorDef(OP_SETTINGS_HEATING_CURVE, _setting(2107, "TCC"), "temperature"),
    "heating_curve_design_outdoor": SensorDef(OP_SETTINGS_HEATING_CURVE, _setting(2107, "TDE"), "temperature"),
    "heating_curve_design_supply": SensorDef(OP_SETTINGS_HEATING_CURVE, _setting(2107, "TIDE"), "temperature"),
    # Base point of the curve (room temperature; supply = room temperature there).
    # The controller's setpoints follow 20 + (55-20) * ((20-T_out)/30)^(1/1.3) for
    # TDE -10 / TIDE 55 / TDI 20 with radiators, checked against the live unit.
    "heating_curve_room_temperature": SensorDef(OP_SETTINGS_HEATING_CURVE, _setting(2107, "TDI"), "temperature"),
    "night_mode_start": SensorDef(OP_SETTINGS_SCHEDULE, _clock(2109, "HHNS", "MHNS"), "text"),
    "night_mode_end": SensorDef(OP_SETTINGS_SCHEDULE, _clock(2109, "HHNE", "MHNE"), "text"),
    "night_mode_compressor_max": SensorDef(OP_SETTINGS_SCHEDULE, _setting(2109, "PMHN"), "percent"),
    "night_mode_fan_max": SensorDef(OP_SETTINGS_SCHEDULE, _setting(2109, "FMPNT"), "percent"),
}

BINARY_SENSORS: dict[str, SensorDef] = {
    "defrost": SensorDef(OP_INSTALLER_GENERAL, _defrost, "binary"),
    "heating_demand": SensorDef(OP_INSTALLER_ENERGY, _heating_demand, "binary"),
    "heating_enabled": SensorDef(OP_SETTINGS_HEATING, _setting(2108, "ECU", _flag), "binary"),
    "night_mode": SensorDef(OP_SETTINGS_SCHEDULE, _setting(2109, "EHN", _flag), "binary"),
}



@dataclass
class Snapshot:
    """One poll of the gateway."""

    values: dict[str, Any] = field(default_factory=dict)
    raw: dict[int, list[Field]] = field(default_factory=dict)
    failed_operations: list[int] = field(default_factory=list)


class EasynetClient:
    """Reads the page operations of one gateway, one request at a time."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        host: str,
        username: str,
        password: str,
        timeout: float = 10.0,
        intervals: dict[str, int] | None = None,
    ) -> None:
        self._client = client
        self._url = host.rstrip("/") + CGI_PATH
        self._auth = httpx.BasicAuth(username, password)
        self._timeout = timeout
        self._lock = asyncio.Lock()
        self._intervals = {**DEFAULT_INTERVALS, **(intervals or {})}
        # Last successful read per operation (outside the live section).
        self._cache: dict[int, tuple[float, list[Field]]] = {}

    async def read(self, operation: int) -> list[Field]:
        """Send one read operation and parse its response."""
        if operation not in READ_OPERATIONS:
            raise ValueError(f"operation {operation} is not an allowed read")
        try:
            response = await self._client.post(
                self._url,
                auth=self._auth,
                data={"idOperacion": str(operation)},
                timeout=self._timeout,
            )
        except httpx.HTTPError as err:
            raise EcoforestConnectionError(f"op {operation}: {err!r}") from err
        if response.status_code in (401, 403):
            raise EcoforestAuthError(f"HTTP {response.status_code}")
        if response.status_code != 200:
            raise EcoforestConnectionError(f"op {operation}: HTTP {response.status_code}")
        return parse_response(operation, response.text)

    async def _read_retry(self, operation: int) -> list[Field]:
        # The gateway answers "bad response" when it is busy (e.g. web UI open),
        # so one quiet retry before giving up.
        try:
            return await self.read(operation)
        except EcoforestAuthError:
            raise
        except EcoforestConnectionError:
            await asyncio.sleep(1.0)
            return await self.read(operation)

    def _due(self, now: float) -> list[int]:
        """Operations to read at this poll: live always, others when their interval passed.

        A failed read is not cached, so it is retried at the next poll.
        """
        due = []
        for operation, section in SECTION_OF.items():
            cached = self._cache.get(operation)
            if (
                section == LIVE_SECTION
                or cached is None
                or now - cached[0] + _DUE_SLACK >= self._intervals[section]
            ):
                due.append(operation)
        return due

    async def snapshot(self) -> Snapshot:
        """Read all page operations and decode every sensor."""
        async with self._lock:
            blocks: dict[int, list[Field]] = {}
            failed: list[int] = []
            now = time.monotonic()
            for operation in self._due(now):
                try:
                    blocks[operation] = await self._read_retry(operation)
                except EcoforestAuthError:
                    raise
                except EcoforestConnectionError as err:
                    if operation not in OPTIONAL_OPERATIONS:
                        raise
                    _LOGGER.debug("Optional %s", err)
                    failed.append(operation)
                else:
                    if operation in OPTIONAL_OPERATIONS:
                        self._cache[operation] = (now, blocks[operation])
                await asyncio.sleep(0.1)
            # Sections not due this time keep their last values; values older
            # than three intervals (repeated failures) are dropped.
            for operation, (read_at, fields) in self._cache.items():
                if now - read_at <= 3 * self._intervals[SECTION_OF[operation]]:
                    blocks.setdefault(operation, fields)
            blocks[CONTEXT_MONTH] = [Field(None, str(datetime.now().month))]

        values = {name: sensor.decode(blocks) for name, sensor in {**SENSORS, **BINARY_SENSORS}.items()}
        return Snapshot(values, blocks, failed)
