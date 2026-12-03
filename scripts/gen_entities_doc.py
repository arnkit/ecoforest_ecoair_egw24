#!/usr/bin/env python3
"""Generate docs/entities.md from the integration's sensor definitions.

    python3 scripts/gen_entities_doc.py          # write docs/entities.md
    python3 scripts/gen_entities_doc.py --check  # exit 1 if the file is outdated

Every sensor needs an entry in SOURCES below; the test suite runs --check.
"""

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PKG = ROOT / "custom_components" / "ecoforest_ecoair_egw24"
sys.path.insert(0, str(PKG))

import protocol as p  # noqa: E402

DOC = ROOT / "docs" / "entities.md"

PAGES = {
    2148: "Installer → information (general)",
    2149: "Installer → information (energy / refrigerant)",
    2151: "Installer → information (setpoints / tanks)",
    2153: "Installer → information (compressor / defrost)",
    1079: "Alarms",
    2137: "Energy today",
    2140: "Energy this month",
    2107: "Settings → heating (curve)",
    2108: "Settings → heating (enable)",
    2109: "Settings → scheduling (night mode)",
    2110: "Settings → system",
    2141: "History → heating / DHW per month",
    2143: "History → electric per month",
    2154: "History → circulation pumps per month",
}

# Verification levels
UI = "✅ EasyNet UI"          # value compared with the EasyNet web interface / owner's settings
CAP = "☑️ capture"            # live capture, physically consistent, not shown 1:1 in the UI
JS = "◻️ web UI script"       # mapping from the gateway's web UI script only
NA = "– not on test unit"     # field exists, but the test unit has no such component

# key -> (field, decoding, verification)
SOURCES = {
    "operating_mode": ("index 25 / 26 / 29", "production flags DHW / heating / pool: 0 off, 1 heating, 2 screed drying, 4 defrost (any = 4 → defrost)", CAP),
    "outdoor_temperature": ("index 21", "signed ÷ 10 °C", UI),
    "circuit_supply_temperature": ("index 22 (TIC)", "signed ÷ 10 °C — primary circuit, outdoor unit outlet", UI),
    "circuit_return_temperature": ("index 19 (TRC)", "signed ÷ 10 °C — primary circuit, outdoor unit inlet", UI),
    "circuit_pressure": ("index 18 (PCC)", "÷ 10 bar", UI),
    "circuit_pump_regulation": ("index 16 (BC)", "÷ 10 % — outdoor unit pump", UI),
    "fan_speed": ("index 30 (RVEA)", "÷ 10 %", UI),
    "heating_power": ("index 1, unit index 0", "raw × unit (index 0 ÷ 10: 1 = W, 2 = 0.1 kW, 3 = 0.1 MW) → W", UI),
    "cooling_power": ("index 2, unit index 0", "as heating power", CAP),
    "electric_power": ("index 3 (+ index 30 if index 31 = 1)", "as heating power; pumps added when the controller counts them", UI),
    "cop": ("derived", "heating power ÷ electric power; empty when no heating output", UI),
    "suction_pressure": ("index 19 (PAC)", "÷ 10 bar", UI),
    "discharge_pressure": ("index 20 (PDC)", "÷ 10 bar", UI),
    "suction_temperature": ("index 21 (TAC)", "signed ÷ 10 °C", UI),
    "expansion_valve_opening": ("index 22", "%", UI),
    "compressor_load": ("index 23", "÷ 10 %", UI),
    "compressor_speed": ("index 24", "rpm", UI),
    "discharge_temperature": ("index 25 (TDC)", "signed ÷ 10 °C", UI),
    "superheat": ("index 26", "signed ÷ 10 K", UI),
    "condensing_temperature": ("index 27", "signed ÷ 10 °C", UI),
    "evaporation_temperature": ("index 28", "signed ÷ 10 °C", UI),
    "heating_setpoint_dg1": ("index 0", "signed ÷ 10 °C — flow setpoint from the heating curve", UI),
    "buffer_temperature_heating": ("index 20", "signed ÷ 10 °C (buffer probe AI3)", CAP),
    "buffer_setpoint_heating": ("index 21", "signed ÷ 10 °C", CAP),
    "dhw_setpoint": ("index 26", "signed ÷ 10 °C; ≤ −90 → unavailable", NA),
    "dhw_temperature": ("index 28", "signed ÷ 10 °C; ≤ −90 → unavailable", NA),
    "compressor_hours": ("index 27 (high) / 28 (low)", "high × 1000 + low", UI),
    "compressor_starts": ("index 2 (high) / 3 (low)", "high × 10000 + low", UI),
    "compressor_starts_per_hour": ("index 1 / 0", "index 1 + index 0 ÷ 1000", UI),
    "inverter_temperature": ("index 4", "°C", UI),
    "evaporator_delta_t": ("index 5", "÷ 10 K (EasyNet: DT Wärmetauscher)", UI),
    "frost_level": ("index 6", "÷ 10 %", JS),
    "alarm": ("key get_alarmas", "alarm code, N = none", CAP),
    "energy_electric_today": ("key DE, unit DAU", "÷ 10 × unit (DAU ÷ 10: 1 = Wh, 2 = kWh, 3 = MWh) → kWh", CAP),
    "energy_heating_today": ("key DH, unit DAU", "as above", CAP),
    "energy_electric_month": ("key ME, unit MAU", "as above", CAP),
    "energy_heating_month": ("key MH, unit MAU", "as above", CAP),
    "energy_pumps_today": ("key DCI, unit DAU", "as above", CAP),
    "energy_pumps_month": ("key MCI, unit MAU", "as above", CAP),
    "energy_heater_today": ("key DBEH, unit DAAB", "as above", CAP),
    "energy_heater_month": ("key MBEH, unit MAAB", "as above", CAP),
    "spf_month": ("derived (MH, ME, MCI)", "MH ÷ ME (+ MCI if op 2149 index 31 = 1)", CAP),
    "energy_heating_last_month": ("key <MON>H, unit MAU", "slot of the previous calendar month", CAP),
    "energy_electric_last_month": ("key <MON>E, unit MAU of op 2141", "slot of the previous calendar month", CAP),
    "energy_pumps_last_month": ("index 0–11 (Jan–Dec), unit MAU of op 2141", "slot of the previous calendar month", CAP),
    "spf_last_month": ("derived", "heating ÷ electric (+ pumps if counted)", CAP),
    "energy_heating_12_months": ("all <MON>H + MH (op 2140)", "11 completed months + running month", CAP),
    "energy_electric_12_months": ("all <MON>E + ME (op 2140)", "11 completed months + running month", CAP),
    "spf_12_months": ("derived", "heating ÷ electric (+ pumps if counted) over 12 months", CAP),
    "heat_pump_state": ("key KO", "0 off, 1 on, 2 emergency", UI),
    "program": ("key OPK", "0 winter, 1 summer, 2 auto, 3 combined, 4 remote", UI),
    "heating_cutoff_temperature": ("key TCC", "signed ÷ 10 °C", UI),
    "heating_curve_design_outdoor": ("key TDE", "signed ÷ 10 °C", UI),
    "heating_curve_design_supply": ("key TIDE", "signed ÷ 10 °C", UI),
    "heating_curve_room_temperature": ("key TDI", "signed ÷ 10 °C — base point (room = supply)", UI),
    "night_mode_start": ("keys HHNS / MHNS", "hh:mm", UI),
    "night_mode_end": ("keys HHNE / MHNE", "hh:mm", UI),
    "night_mode_compressor_max": ("key PMHN", "÷ 10 %", UI),
    "night_mode_fan_max": ("key FMPNT", "÷ 10 %", UI),
    # binary sensors
    "defrost": ("index 25 / 26 / 29", "on when any production flag = 4 (web UI shows its defrost icon)", JS),
    "heating_demand": ("index 7", "on when ≠ 0", UI),
    "heating_enabled": ("key ECU", "on when ≠ 0", UI),
    "night_mode": ("key EHN", "on when ≠ 0", UI),
}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def fmt_seconds(seconds: int) -> str:
    if seconds % 3600 == 0:
        return f"{seconds // 3600} h"
    if seconds % 60 == 0 and seconds >= 60:
        return f"{seconds // 60} min"
    return f"{seconds} s"


def interval(operation: int) -> str:
    section = p.SECTION_OF[operation]
    return f"{section} ({fmt_seconds(p.DEFAULT_INTERVALS[section])})"


def render() -> str:
    names = json.loads((PKG / "translations" / "en.json").read_text())["entity"]
    sensor_names = {k: v["name"] for k, v in names["sensor"].items()}
    binary_names = {k: v["name"] for k, v in names["binary_sensor"].items()}

    lines = [
        "# Entities",
        "",
        "<!-- Generated by scripts/gen_entities_doc.py – do not edit by hand. -->",
        "",
        "All entities belong to the device **Ecoforest ecoAIR**. Entity IDs below are",
        "the ones Home Assistant creates for that device name with the default entity",
        "ID format (device + entity). With an area in the format, or for entities",
        "created by an older version under another name, the ID differs – the entity",
        "*name* and the key stay the same.",
        "",
        "**Source** is the EasyNet read operation (`idOperacion`) and the page of the",
        "EasyNet web interface it belongs to. **Field** is the line of the response:",
        "*index n* counts data lines from 0 after the `error_<op>=0` header; *key X*",
        "is the line `X=…`. Values are 16-bit hex words.",
        "",
        "**Verified:** " + " · ".join([
            f"{UI} = compared with the EasyNet interface or the installer's settings",
            f"{CAP} = from a live capture, physically consistent",
            f"{JS} = from the web UI script only",
            f"{NA} = field exists, component not present on the test unit",
        ]),
        "",
    ]

    def table(title, defs, names_, domain):
        rows = [f"## {title}", "", "| Entity ID | Name | Source | Field | Decoding | Read | Verified |", "|---|---|---|---|---|---|---|"]
        by_op = sorted(defs.items(), key=lambda kv: (list(PAGES).index(kv[1].operation), kv[0]))
        for key, definition in by_op:
            field, decoding, verified = SOURCES[key]
            op = definition.operation
            entity_id = f"{domain}.ecoforest_ecoair_{slug(names_[key])}"
            rows.append(
                f"| `{entity_id}` | {names_[key]} | {op} – {PAGES[op]} | {field} | {decoding} | {interval(op)} | {verified} |"
            )
        return rows + [""]

    lines += table("Sensors", p.SENSORS, sensor_names, "sensor")
    lines += table("Binary sensors", p.BINARY_SENSORS, binary_names, "binary_sensor")
    lines += [
        "## Heating curve",
        "",
        "The controller's flow setpoint (`heating_setpoint_dg1`) follows",
        "",
        "    T_flow = T_room + (T_design_supply − T_room) · ((T_room − T_out) / (T_room − T_design_outdoor))^(1/n)",
        "",
        "with the three curve sensors and the radiator exponent n = 1.3. On the test unit",
        "(−10 °C → 55 °C, base 20/20) this reproduces the displayed setpoints exactly",
        "(3.8 °C → 41.8 °C, 4.3 °C → 41.3 °C). The exponent itself is not read from",
        "the gateway.",
        "",
        "## Polling",
        "",
        "The **Read** column names the polling section and its default interval.",
        "Each interval can be changed under *Settings → Devices & services →",
        "Ecoforest ecoAIR → Configure*; saving reloads the integration.",
        "",
        "| Section | Options key | Operations | Default | Range |",
        "|---|---|---|---|---|",
        *[
            f"| {name} | `{'scan_interval' if name == 'live' else 'interval_' + name}` | "
            + ", ".join(str(op) for op in ops)
            + f" | {fmt_seconds(seconds)} | {'10–600 s' if name == 'live' else '10–86400 s'} |"
            for name, (ops, seconds) in p.POLL_SECTIONS.items()
        ],
        "",
        "The live interval sets the poll rate; at each poll the live pages are read,",
        "plus every other section whose interval has passed. The effective interval",
        "of a section is therefore a multiple of the live interval (live 30 s,",
        "settings 45 s → read every 60 s). Requests go out one after another.",
        "",
        "If the gateway rejects a section, it is retried at the next poll. Its",
        "entities keep their last values for up to three of its intervals and then",
        "become unavailable. Only a failure of the live section fails the update.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    missing = (set(p.SENSORS) | set(p.BINARY_SENSORS)) - set(SOURCES)
    if missing:
        sys.exit(f"No SOURCES entry for: {sorted(missing)}")
    text = render()
    if "--check" in sys.argv:
        if not DOC.exists() or DOC.read_text() != text:
            sys.exit("docs/entities.md is outdated – run scripts/gen_entities_doc.py")
        return
    DOC.parent.mkdir(exist_ok=True)
    DOC.write_text(text)
    print(f"wrote {DOC.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
