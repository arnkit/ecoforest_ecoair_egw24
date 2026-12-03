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
    }
)

#: Operations whose failure must not fail the whole update (not every
#: firmware populates them).
OPTIONAL_OPERATIONS = frozenset({OP_INSTALLER_COMPRESSOR, OP_ALARMS, OP_ENERGY_TODAY, OP_ENERGY_MONTH})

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
    kind: str  # temperature | temperature_delta | pressure | power | percent | speed | energy | hours | count | enum | defrost | text | measurement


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


def _energy(operation: int, key: str, unit_key: str):
    """Energy counter in kWh.

    The block carries a unit flag (DAU/MAU) in tenths, like the power flag in
    op 2149. Only 20 (0.1 kWh steps) has been observed; any other unit is
    reported as unavailable rather than guessed.
    """

    def decode(blocks: dict[int, list[Field]]):
        values = {item.key: item.raw for item in blocks.get(operation) or [] if item.key}
        if key not in values or signed(values.get(unit_key, "0000")) != 20:
            return None
        return round(signed(values[key]) / 10, 1)

    return decode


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
    "operating_mode": SensorDef(OP_INSTALLER_GENERAL, _operating_mode, "enum"),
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
}

BINARY_SENSORS: dict[str, SensorDef] = {
    "defrost": SensorDef(OP_INSTALLER_GENERAL, _defrost, "defrost"),
}

POLL_OPERATIONS = (
    OP_INSTALLER_GENERAL,
    OP_INSTALLER_ENERGY,
    OP_INSTALLER_SETPOINTS,
    OP_INSTALLER_COMPRESSOR,
    OP_ALARMS,
    OP_ENERGY_TODAY,
    OP_ENERGY_MONTH,
)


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
    ) -> None:
        self._client = client
        self._url = host.rstrip("/") + CGI_PATH
        self._auth = httpx.BasicAuth(username, password)
        self._timeout = timeout
        self._lock = asyncio.Lock()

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

    async def snapshot(self) -> Snapshot:
        """Read all page operations and decode every sensor."""
        async with self._lock:
            blocks: dict[int, list[Field]] = {}
            failed: list[int] = []
            for operation in POLL_OPERATIONS:
                try:
                    blocks[operation] = await self._read_retry(operation)
                except EcoforestAuthError:
                    raise
                except EcoforestConnectionError as err:
                    if operation not in OPTIONAL_OPERATIONS:
                        raise
                    _LOGGER.debug("Optional %s", err)
                    failed.append(operation)
                await asyncio.sleep(0.1)

        values = {name: sensor.decode(blocks) for name, sensor in {**SENSORS, **BINARY_SENSORS}.items()}
        return Snapshot(values, blocks, failed)
