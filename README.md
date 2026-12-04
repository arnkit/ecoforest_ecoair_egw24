# Ecoforest ecoAIR – Easynet EGW24 (read-only)

> **Created by Claude.** The code, documentation, dashboard, hydraulic schematic
> and icon of this repository were written and drawn for the most part by
> Claude, Anthropic's AI assistant, on behalf of and tested by the repository
> owner. Review the code before you rely on it.

Home Assistant integration for Ecoforest **ecoAIR** heat pumps behind an
**Easynet gateway with EGW24 firmware**. Read-only: it creates sensors and binary sensors only;
there is no switch, number or button, and the client refuses every operation
that is not on a fixed read list.

Fork of [bytestorm/ecoforest_ecogeo](https://github.com/bytestorm/ecoforest_ecogeo).
The original targets the older EGW_v2 firmware and reads registers with the
generic operations 2001/2002. EGW24 rejects those (`error_2002=-4`). This fork
reads the gateway's page operations instead – the same requests its own web
interface makes.

Tested against: ecoAIR, heat pump `AWD24_HP_V02B03`, gateway `EGW24_V01.12`,
API `HP24_Gateway_V01.04`.

**Tested installation: heating only.** Domestic hot water is disabled on the
heat pump; DHW is produced by a separate DHW heat pump. The DHW sensors are
therefore unverified and stay *unavailable* on this installation. On a unit
that does produce DHW, check those values against the web interface first.

## Install

1. HACS → ⋮ → Custom repositories → this repository, category *Integration*.
2. Install, restart Home Assistant.
3. *Settings → Devices & services → Add integration → Ecoforest ecoAIR (Easynet EGW24)*.
   - **Protocol:** `https` (default)
   - **IP address:** the gateway's IP, e.g. `192.168.1.200`
   - **Port:** `8000` (default)
   - **Username:** serial number of the heat pump
   - **Password:** first 8 characters of the original WLAN password on the gateway label

Remove other Ecoforest integrations polling the same gateway first; the
gateway answers with errors when it gets too many requests at once.
Requires Home Assistant 2025.8 or newer.

## Documentation

- [docs/entities.md](docs/entities.md) – every entity with its source operation, field, decoding, read interval and verification status
- [docs/dashboard.md](docs/dashboard.md) – ready-made dashboard view with a hydraulic/refrigerant schematic

![Dashboard](dashboard/preview.png)

## Icon

The integration ships its own icon (`brand/`), shown from Home Assistant
2026.3 on. It is a generic heat-pump drawing by Claude, not the Ecoforest logo.

## Polling intervals

The gateway pages are read in sections, each with its own interval. Change
them under *Settings → Devices & services → Ecoforest ecoAIR → Configure*;
the integration reloads and applies them at once.

| Section | Pages | Default |
|---|---|---|
| Live values | 2148, 2149, 2151 | 30 s (10–600 s) |
| Alarms | 1079 | 30 s |
| Compressor counters | 2153 | 60 s |
| Energy today / this month | 2137, 2140 | 60 s |
| Settings | 2107–2110 | 10 min |
| Monthly history | 2141, 2143, 2154 | 1 h |

The live interval sets the poll rate; every other section is read at the
first poll after its interval has passed, so its effective interval is a
multiple of the live interval. Requests go out one at a time; the gateway
also serves the Ecoforest cloud and app, and very short intervals can make
it answer with errors. Details: [docs/entities.md](docs/entities.md#polling).

## What it reads

One request at a time, each page in its polling section:

| Operation | Web UI page | Used for |
|---|---|---|
| 2148 | Installer → information | operating mode and defrost (heating/DHW/pool production flag = 4, as the web UI shows the defrost icon); outdoor temperature; primary (glycol) circuit of the outdoor unit: supply/return (TIC/TRC), pressure, pump regulation; fan |
| 2149 | Installer → information | heating/cooling/electric power, COP, refrigerant circuit (pressures, temperatures, superheat, EEV, compressor) |
| 2151 | Installer → information | heating/buffer setpoints, buffer and DHW temperatures, DHW setpoint, recirculation |
| 2153 | Installer → information | compressor hours, starts, starts per hour, inverter temperature, evaporator ΔT, frost level – optional |
| 1079 | alarms | current alarm code (`N` = none) – optional |
| 2107 / 2108 / 2109 / 2110 | settings pages | heating cutoff and heating curve, heating enabled, night mode (on, start/end, compressor/fan limit), heat pump state and program – optional |
| 2141 / 2143 / 2154 | monthly history | heating, electric and circulation-pump energy per month → last month, last 12 months, SPF – optional |
| 2137 / 2140 | energy | today / month-to-date energy (heating, electric, circulation pumps, backup heater), SPF this month – optional |

Field positions and scaling come from the gateway's own web UI script
(`informacion_1_instalador.js`), which labels each index it reads. Power
uses the unit flag the controller reports (W, 0.1 kW or 0.1 MW); energy
counters are only reported when their unit flag reads 0.1 kWh. Absent
probes (-999.9 and similar) show as *unavailable*, not as a number – on a
unit without domestic hot water the DHW sensors stay unavailable.

With a Hidrokit HK-EH-S the heat pump circuit (glycol) and the heating circuit
are separated by a plate heat exchanger. TIC/TRC/PCC and the pump regulation
belong to the outdoor unit's primary circuit (the EasyNet web UI shows them on
the outdoor unit). The heating-circuit supply temperature is not available.

Energy units follow the unit flags the controller sends (Wh / kWh / MWh). The
SPF counts circulation pumps only when the controller is configured to
(op 2149 index 31), like the EasyNet UI does. Settings and history decoding
follows the EasyNet web UI and [mcalvete/easynet-web](https://github.com/mcalvete/easynet-web);
the heating-curve names are an interpretation (the values reproduce the
current flow setpoint).

The mapping was checked against a live capture
(`tests/fixtures/ecoair_egw24_v01_12.json`): the values are physically
consistent (superheat = suction − evaporation temperature, condensing and
evaporation temperatures match the measured pressures, COP and monthly SPF
plausible for the outdoor and flow temperatures).

Refrigerant-circuit values are diagnostic entities.

## Verify the mapping on your unit

On other firmware or another ecoAIR model, compare a few values once with the
Easynet web interface:

```bash
python3 scripts/capture.py https://<ip>:8000 <serial>
```

The script uses only the Python standard library, asks for the password
interactively, sends only read operations and prints the raw response with
indices. Its output contains no credentials.

## Security notes

- The gateway uses a self-signed certificate, so certificate verification is
  off. Put the gateway on a segment only Home Assistant can reach.
- The password is fixed by the label on the gateway; treat it as a shared secret.

## Credits

This integration builds on the work of others:

- [bytestorm/ecoforest_ecogeo](https://github.com/bytestorm/ecoforest_ecogeo) – the
  original integration this repository is forked from: gateway access via
  `recepcion_datos_4.cgi`, authentication, Home Assistant structure.
- [bytestorm/ecoforest_ecogeo PR #21](https://github.com/bytestorm/ecoforest_ecogeo/pull/21)
  by bhamiltoncx ("Add support for Ecogeo Easynet G2 heat pumps") – first description of the
  page operations on EGW24 gateways; its captures from an ecoGEO are used as
  test data.
- [radutopala/ecoforest_ecoair](https://github.com/radutopala/ecoforest_ecoair) – ecoAIR
  adaptation; its copies of the gateway's web UI scripts
  (`informacion_1_instalador.js` and others) were the reference for field
  positions and scaling.
- [gerthomas/ecoforest_ecogeo_ecoair](https://github.com/gerthomas/ecoforest_ecogeo_ecoair) –
  ecoGEO/ecoAIR register list; testing it on EGW24 showed that generic
  register reads are rejected, which led to the page-operation approach.
- [bytestorm/ecoforest_ecogeo issue #16](https://github.com/bytestorm/ecoforest_ecogeo/issues/16) –
  firmware families EGW_v2 vs. EGW24 and the community's findings on EGW24.
- [mcalvete/easynet-web](https://github.com/mcalvete/easynet-web) (MIT) – decoding of
  the settings pages, night mode, monthly history and energy unit flags.
- Ecoforest documentation – ecoAIR technical manuals and the Modbus quick guide
  (`Kurzanleitung_Modbus_2023_DE_v02`), used to identify sensors and circuits.

Thanks to all authors. Ecoforest is a trademark of its owner; this project is
not affiliated with or endorsed by Ecoforest.

## Development

```bash
pip install httpx pytest
python -m pytest tests
```
