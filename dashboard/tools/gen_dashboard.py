"""Generate the HA dashboard YAML (and optionally an HTML preview) from one layout spec.

    python3 dashboard/tools/gen_dashboard.py [--preview]
"""
import json
import pathlib
import sys

OUT = pathlib.Path(__file__).resolve().parents[1]

P = "sensor.ecoforest_ecoair_"  # entity prefix of the integration (device "Ecoforest ecoAIR")
IMAGE = "/local/pictures/ecoair_hydraulik.svg"
W, H = 1200, 720

# Values from the live capture (3 Dec 2026), used only for the preview.
DEMO = {
    "outdoor_temperature": ("3.8", "°C"), "circuit_supply_temperature_tic": ("42.6", "°C"),
    "circuit_return_temperature_trc": ("37.8", "°C"), "buffer_temperature_heating": ("37.6", "°C"),
    "heating_setpoint_dg1": ("41.8", "°C"),
    "circuit_pressure_pcc": ("1.5", "bar"), "circuit_pump_regulation_bc": ("43.1", "%"),
    "fan_speed": ("100.0", "%"), "heating_power": ("6346", "W"), "electric_power": ("1483", "W"),
    "cop": ("4.28", ""), "compressor_speed": ("2509", "rpm"), "compressor_load": ("34.8", "%"),
    "alarm": ("N", ""), "energy_heating_today": ("86.8", "kWh"), "energy_electric_today": ("24.1", "kWh"),
    "energy_heating_month": ("383.9", "kWh"), "energy_electric_month": ("105.1", "kWh"),
    "suction_pressure": ("3.6", "bar"), "discharge_pressure": ("13.7", "bar"),
    "suction_temperature": ("3.0", "°C"), "discharge_temperature": ("57.3", "°C"),
    "superheat": ("3.7", "K"), "condensing_temperature": ("43.1", "°C"),
    "evaporation_temperature": ("-0.7", "°C"), "expansion_valve_opening": ("26", "%"),
    "frost_level": ("68.5", "%"), "evaporator_delta_t": ("5.5", "K"), "compressor_hours": ("476", "h"),
    "compressor_starts": ("25", ""), "compressor_starts_per_hour": ("0.053", ""), "inverter_temperature": ("39", "°C"),
}

GREEN, ORANGE, BLUE, GREY, RED, PINK = "#2e7d32", "#ef6c00", "#1e63c4", "#757575", "#c62828", "#ad1457"

# Temperature badges (round, like the Tesy dashboard): key, x px, y px on the 1200x720 SVG
BADGES_PX = [
    ("outdoor_temperature", 480, 55),
    ("evaporation_temperature", 84, 380),
    ("suction_temperature", 240, 188),
    ("discharge_temperature", 372, 245),
    ("condensing_temperature", 435, 370),
    ("circuit_supply_temperature_tic", 600, 175),
    ("circuit_return_temperature_trc", 600, 450),
    ("buffer_temperature_heating", 1035, 480),
]

# Chips: key, icon, colour, icon x px, y px, prefix, width px
CHIPS_PX = [
    ("heating_power", "mdi:heat-wave", ORANGE, 32, 28, "", 80),
    ("electric_power", "mdi:flash", GREEN, 32, 64, "", 80),
    ("cop", "mdi:gauge", GREEN, 175, 28, "COP ", 74),
    ("fan_speed", "mdi:fan", GREEN, 168, 400, "", 62),
    ("suction_pressure", "mdi:gauge-low", BLUE, 150, 430, "ND ", 80),
    ("discharge_pressure", "mdi:gauge-full", PINK, 150, 462, "HD ", 80),
    ("superheat", "mdi:thermometer-plus", BLUE, 150, 494, "ÜH ", 80),
    ("compressor_speed", "mdi:engine", GREEN, 282, 470, "", 76),
    ("compressor_load", "mdi:speedometer", GREEN, 282, 502, "", 76),
    ("expansion_valve_opening", "mdi:valve", BLUE, 262, 612, "EV ", 64),
    ("frost_level", "mdi:snowflake", BLUE, 56, 440, "", 50),
    ("evaporator_delta_t", "mdi:delta", BLUE, 56, 472, "", 50),
    ("circuit_pressure_pcc", "mdi:gauge", BLUE, 452, 462, "", 50),
    ("circuit_pump_regulation_bc", "mdi:pump", BLUE, 452, 494, "", 50),
    ("heating_setpoint_dg1", "mdi:target", RED, 838, 290, "Soll ", 92),
]

def pct(x, y):
    return round(x / W * 100, 2), round(y / H * 100, 2)

BADGES = [(k, *pct(x, y)) for k, x, y in BADGES_PX]
CHIPS = [(k, i, c, *pct(x, y), p, w) for k, i, c, x, y, p, w in CHIPS_PX]


def badge_yaml(key, left, top):
    return {
        "type": "state-badge", "entity": P + key, "name": None,
        "style": {"left": f"{left}%", "top": f"{top}%",
                  "--label-badge-text-color": "black", "--label-badge-background-color": "white"},
    }


def chip_yaml(key, icon, color, left, top, prefix, width):
    label_style = {
        "left": f"{left + 22 / W * 100:.2f}%", "top": f"{top}%", "transform": "translate(0, -50%)",
        "color": "white", "background": color, "width": f"{width}px", "height": "26px",
        "box-sizing": "border-box", "display": "flex", "align-items": "center",
        "justify-content": "flex-end", "padding": "0 6px", "border-radius": "5px",
        "font-size": "12px", "font-weight": "600", "white-space": "nowrap",
    }
    label = {"type": "state-label", "entity": P + key, "style": label_style}
    if prefix:
        label["prefix"] = prefix
    return [
        {"type": "icon", "icon": icon, "entity": P + key, "tap_action": {"action": "more-info"},
         "style": {"left": f"{left}%", "top": f"{top}%", "color": color, "--mdc-icon-size": "26px"}},
        label,
    ]


def picture_card():
    elements = [badge_yaml(*b) for b in BADGES]
    for c in CHIPS:
        elements += chip_yaml(*c)
    # defrost: only shown while the heat pump is defrosting
    elements.append({
        "type": "conditional",
        "conditions": [{"condition": "state", "entity": "binary_sensor.ecoforest_ecoair_defrost", "state": "on"}],
        "elements": [
            {"type": "icon", "icon": "mdi:snowflake-melt", "entity": "binary_sensor.ecoforest_ecoair_defrost",
             "tap_action": {"action": "more-info"},
             "style": {"left": f"{84 / W * 100:.2f}%", "top": f"{290 / H * 100:.2f}%", "color": "#1e63c4",
                       "--mdc-icon-size": "40px", "background": "white", "border-radius": "50%"}},
            {"type": "state-label", "entity": "sensor.ecoforest_ecoair_operating_mode",
             "style": {"left": f"{84 / W * 100:.2f}%", "top": f"{330 / H * 100:.2f}%", "color": "white",
                       "background": "#1e63c4", "padding": "2px 8px", "border-radius": "5px",
                       "font-size": "12px", "font-weight": "600"}},
        ],
    })
    # alarm: only shown when the controller reports something other than "N"
    elements.append({
        "type": "conditional",
        "conditions": [{"condition": "state", "entity": P + "alarm", "state_not": "N"}],
        "elements": [
            {"type": "icon", "icon": "mdi:alert", "entity": P + "alarm",
             "tap_action": {"action": "more-info"},
             "style": {"left": "50%", "top": "5%", "color": "#d32f2f", "--mdc-icon-size": "34px"}},
            {"type": "state-label", "entity": P + "alarm", "prefix": "Alarm ",
             "style": {"left": "53%", "top": "5%", "transform": "translate(0, -50%)", "color": "white",
                       "background": "#d32f2f", "padding": "2px 8px", "border-radius": "5px",
                       "font-size": "12px", "font-weight": "600"}},
        ],
    })
    return {"type": "picture-elements", "image": IMAGE, "elements": elements}


def tile(key, name, icon=None):
    t = {"type": "tile", "entity": P + key, "name": name}
    if icon:
        t["icon"] = icon
    return t


def view():
    return {
        "title": "Wärmepumpe",
        "path": "waermepumpe",
        "icon": "mdi:heat-pump",
        "type": "sections",
        "max_columns": 3,
        "sections": [
            {"type": "grid", "column_span": 2, "cards": [
                {"type": "heading", "heading": "Ecoforest ecoAIR 3-18 kW", "heading_style": "title",
                 "icon": "mdi:heat-pump"},
                {**picture_card(), "grid_options": {"columns": "full"}},
            ]},
            {"type": "grid", "cards": [
                {"type": "heading", "heading": "Status", "icon": "mdi:information-outline"},
                {"type": "tile", "entity": P + "operating_mode", "name": "Betriebsart", "icon": "mdi:heat-pump-outline"},
                {"type": "tile", "entity": "binary_sensor.ecoforest_ecoair_defrost", "name": "Abtauen"},
                {"type": "tile", "entity": "binary_sensor.ecoforest_ecoair_heating_demand", "name": "Heizanforderung"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_program", "name": "Programm", "icon": "mdi:calendar-sync"},
                tile("heating_power", "Heizleistung"),
                tile("electric_power", "Stromaufnahme"),
                tile("cop", "COP aktuell", "mdi:gauge"),
                tile("compressor_load", "Verdichter", "mdi:engine"),
                tile("outdoor_temperature", "Außen"),
                tile("circuit_supply_temperature_tic", "Primär Vorlauf"),
                tile("circuit_return_temperature_trc", "Primär Rücklauf"),
                tile("buffer_temperature_heating", "Puffer"),
                tile("heating_setpoint_dg1", "Vorlauf-Soll", "mdi:target"),
                tile("alarm", "Alarm", "mdi:alert-circle-outline"),
                {"type": "heading", "heading": "Energie", "icon": "mdi:lightning-bolt"},
                tile("energy_heating_today", "Wärme heute"),
                tile("energy_electric_today", "Strom heute"),
                tile("energy_heating_month", "Wärme Monat"),
                tile("energy_electric_month", "Strom Monat"),
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_spf_this_month", "name": "JAZ Monat", "icon": "mdi:chart-bell-curve"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_spf_last_month", "name": "JAZ Vormonat", "icon": "mdi:chart-bell-curve"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_spf_last_12_months", "name": "JAZ 12 Monate", "icon": "mdi:chart-bell-curve-cumulative"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_circulation_pump_energy_this_month", "name": "Pumpen Monat", "icon": "mdi:pump"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_backup_heater_energy_this_month", "name": "Heizstab Monat", "icon": "mdi:heating-coil"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_heating_energy_last_month", "name": "Wärme Vormonat"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_electric_energy_last_month", "name": "Strom Vormonat"},
                {"type": "statistics-graph", "title": "Energie pro Tag", "chart_type": "bar",
                 "period": "day", "days_to_show": 14, "stat_types": ["change"],
                 "entities": [{"entity": P + "energy_heating_month", "name": "Wärme"},
                              {"entity": P + "energy_electric_month", "name": "Strom"}],
                 "grid_options": {"columns": "full"}},
            ]},
            {"type": "grid", "column_span": 2, "cards": [
                {"type": "heading", "heading": "Verlauf 48 h", "icon": "mdi:chart-line"},
                {"type": "history-graph", "hours_to_show": 48, "grid_options": {"columns": "full"},
                 "entities": [{"entity": P + "circuit_supply_temperature_tic", "name": "Primär VL"},
                              {"entity": P + "circuit_return_temperature_trc", "name": "Primär RL"},
                              {"entity": P + "buffer_temperature_heating", "name": "Puffer"},
                              {"entity": P + "outdoor_temperature", "name": "Außen"},
                              {"entity": P + "heating_setpoint_dg1", "name": "VL-Soll"}]},
                {"type": "history-graph", "hours_to_show": 48, "grid_options": {"columns": "full"},
                 "entities": [{"entity": P + "heating_power", "name": "Heizleistung"},
                              {"entity": P + "electric_power", "name": "Stromaufnahme"}]},
                {"type": "history-graph", "hours_to_show": 48, "grid_options": {"columns": "full"},
                 "entities": [{"entity": "binary_sensor.ecoforest_ecoair_defrost", "name": "Abtauen"},
                              {"entity": P + "fan_speed", "name": "Lüfter"},
                              {"entity": P + "compressor_load", "name": "Verdichter"},
                              {"entity": P + "frost_level", "name": "Vereisung"}]},
            ]},
            {"type": "grid", "cards": [
                {"type": "heading", "heading": "Kältekreis", "icon": "mdi:snowflake-thermometer"},
                tile("evaporation_temperature", "Verdampfung"),
                tile("condensing_temperature", "Kondensation"),
                tile("suction_temperature", "Sauggas"),
                tile("discharge_temperature", "Heißgas"),
                tile("superheat", "Überhitzung", "mdi:thermometer-plus"),
                tile("expansion_valve_opening", "Expansionsventil", "mdi:valve"),
                tile("suction_pressure", "Niederdruck", "mdi:gauge-low"),
                tile("discharge_pressure", "Hochdruck", "mdi:gauge-full"),
                tile("compressor_speed", "Verdichter-Drehzahl", "mdi:engine"),
                tile("frost_level", "Vereisung Verdampfer", "mdi:snowflake"),
                tile("evaporator_delta_t", "ΔT Verdampfer", "mdi:delta"),
                tile("circuit_pressure_pcc", "Druck Primärkreis", "mdi:gauge"),
                tile("circuit_pump_regulation_bc", "Pumpe Primärkreis", "mdi:pump"),
                {"type": "heading", "heading": "Einstellungen", "icon": "mdi:cog-outline"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_heating_cutoff_temperature", "name": "Heizgrenze", "icon": "mdi:thermometer-off"},
                {"type": "tile", "entity": "binary_sensor.ecoforest_ecoair_night_mode", "name": "Nachtmodus"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_night_mode_start", "name": "Nacht von", "icon": "mdi:clock-start"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_night_mode_end", "name": "Nacht bis", "icon": "mdi:clock-end"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_night_mode_compressor_limit", "name": "Nacht Verdichter max", "icon": "mdi:engine"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_night_mode_fan_limit", "name": "Nacht Lüfter max", "icon": "mdi:fan"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_heating_curve_design_outdoor_temperature", "name": "Heizkurve Auslegung außen"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_heating_curve_design_supply_temperature", "name": "Heizkurve Auslegung VL"},
                {"type": "tile", "entity": "sensor.ecoforest_ecoair_heating_curve_room_temperature", "name": "Heizkurve Fußpunkt"},
                {"type": "heading", "heading": "Verdichter", "icon": "mdi:engine"},
                tile("compressor_hours", "Betriebsstunden", "mdi:timer-outline"),
                tile("compressor_starts", "Starts", "mdi:counter"),
                tile("compressor_starts_per_hour", "Starts pro Stunde", "mdi:repeat"),
                tile("inverter_temperature", "Inverter", "mdi:thermometer"),
            ]},
        ],
    }


HEADER = """# =============================================================================
# Ecoforest ecoAIR + Hidrokit HK-EH-S  -  Home Assistant view (sections)
# Part of github.com/arnkit/ecoforest_ecoair_egw24 - see docs/dashboard.md
# Generated by dashboard/tools/gen_dashboard.py - edit the generator, not this file.
#
#   1. Copy dashboard/ecoair_hydraulik.svg to /config/www/pictures/
#   2. Dashboard -> edit -> "+" (add view) -> three-dot menu -> "Edit in YAML"
#   3. Replace the content with this file (below these comments), save.
# =============================================================================
"""


class Dumper:
    """Tiny YAML emitter (block style) so no third-party module is needed."""

    @staticmethod
    def scalar(v):
        if v is None:
            return "null"
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return str(v)
        s = str(v)
        if s == "" or s[0] in "#-%@&*!|>'\"{}[]," or ": " in s or s.strip() != s or s in ("N", "Y", "on", "off", "yes", "no") or s.replace(".", "").isdigit():
            return json.dumps(s, ensure_ascii=False)
        return s

    @classmethod
    def dump(cls, obj, indent=0):
        pad = "  " * indent
        out = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, (dict, list)) and v:
                    out.append(f"{pad}{k}:")
                    out.append(cls.dump(v, indent + 1))
                else:
                    out.append(f"{pad}{k}: {cls.scalar(v) if not isinstance(v, (dict, list)) else ('{}' if isinstance(v, dict) else '[]')}")
        else:
            for item in obj:
                if isinstance(item, dict):
                    body = cls.dump(item, indent + 1).split("\n")
                    out.append(f"{pad}- {body[0].strip()}")
                    out += body[1:]
                elif isinstance(item, list):
                    out.append(f"{pad}-")
                    out.append(cls.dump(item, indent + 1))
                else:
                    out.append(f"{pad}- {cls.scalar(item)}")
        return "\n".join(out)


def fmt(key):
    value, unit = DEMO[key]
    value = value.replace(".", ",")
    return value, unit


def preview_html():
    svg = open(OUT / "ecoair_hydraulik.svg").read()
    over = []
    for key, left, top in BADGES:
        v, u = fmt(key)
        over.append(f'<div class="badge" style="left:{left}%;top:{top}%"><span>{v}</span><i>{u}</i></div>')
    icons = {"mdi:heat-wave": "&#9832;", "mdi:flash": "&#9889;", "mdi:gauge": "&#9719;", "mdi:engine": "&#9881;",
             "mdi:fan": "&#10059;", "mdi:target": "&#9678;", "mdi:pump": "&#9650;",
             "mdi:gauge-low": "&#9719;", "mdi:gauge-full": "&#9719;", "mdi:thermometer-plus": "&#127777;",
             "mdi:speedometer": "&#9719;", "mdi:valve": "&#8904;", "mdi:snowflake": "&#10052;", "mdi:delta": "&#916;"}
    for key, icon, color, left, top, prefix, width in CHIPS:
        v, u = fmt(key)
        over.append(f'<div class="icon" style="left:{left}%;top:{top}%;color:{color}">{icons[icon]}</div>'
                    f'<div class="chip" style="left:{left + 22 / W * 100:.2f}%;top:{top}%;background:{color};width:{width}px">'
                    f'{prefix}{v} {u}</div>')

    def tiles(keys):
        return "".join(f'<div class="tile"><b>{name}</b><span>{" ".join(fmt(k))}</span></div>' for k, name in keys)

    status = tiles([("heating_power", "Heizleistung"), ("electric_power", "Stromaufnahme"), ("cop", "COP aktuell"),
                    ("compressor_load", "Verdichter"), ("outdoor_temperature", "Außen"), ("alarm", "Alarm")])
    energy = tiles([("energy_heating_today", "Wärme heute"), ("energy_electric_today", "Strom heute"),
                    ("energy_heating_month", "Wärme Monat"), ("energy_electric_month", "Strom Monat")])
    bars = "".join(f'<div class="bar"><div style="height:{h}%;background:#f0a35e"></div><div style="height:{h/3.6}%;background:#7da7e8"></div><small>{d}</small></div>'
                   for d, h in [("20.11", 62), ("21.11", 70), ("22.11", 66), ("23.11", 80), ("24.11", 85), ("25.11", 74),
                                ("26.11", 78), ("27.11", 83), ("28.11", 88), ("29.11", 91), ("30.11", 86), ("1.12", 90), ("2.12", 95), ("3.12", 57)])
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
body{{margin:0;background:#fafafa;font-family:Roboto,Arial,sans-serif;color:#212121}}
.wrap{{display:grid;grid-template-columns:2fr 1fr;gap:16px;padding:16px;width:1500px}}
h2{{font-size:22px;font-weight:400;margin:4px 0 10px}} h3{{font-size:16px;font-weight:500;margin:6px 0 8px}}
.card{{background:white;border:1px solid #e0e0e0;border-radius:12px;overflow:hidden}}
.pic{{position:relative}} .pic svg{{display:block;width:100%;height:auto}}
.badge{{position:absolute;transform:translate(-50%,-50%);width:54px;height:54px;border-radius:50%;
  border:3px solid #df4c3c;background:white;display:flex;align-items:center;justify-content:center;font-size:16px;font-weight:500}}
.badge i{{position:absolute;bottom:-9px;left:50%;transform:translateX(-50%);background:#df4c3c;color:white;
  font-style:normal;font-size:10px;font-weight:700;padding:1px 6px;border-radius:8px}}
.icon{{position:absolute;transform:translate(-50%,-50%);font-size:22px}}
.chip{{position:absolute;transform:translate(0,-50%);height:26px;box-sizing:border-box;display:flex;align-items:center;
  justify-content:flex-end;padding:0 6px;border-radius:5px;color:white;font-size:12px;font-weight:600;white-space:nowrap}}
.tiles{{display:grid;grid-template-columns:1fr 1fr;gap:8px}}
.tile{{background:white;border:1px solid #e0e0e0;border-radius:12px;padding:10px 12px;display:flex;flex-direction:column;font-size:14px}}
.tile span{{color:#616161;font-size:13px;margin-top:2px}}
.chart{{padding:12px;margin-top:8px}} .bars{{display:flex;align-items:flex-end;gap:6px;height:160px}}
.bar{{flex:1;display:flex;flex-direction:column-reverse;align-items:stretch;height:100%;position:relative}}
.bar div{{border-radius:3px 3px 0 0;margin-top:1px}} .bar small{{position:absolute;bottom:-16px;font-size:9px;color:#757575}}
</style></head><body><div class="wrap">
<div><h2>&#9832; Ecoforest ecoAIR 3-18 kW</h2><div class="card pic">{svg}{''.join(over)}</div></div>
<div><h3>Status</h3><div class="tiles">{status}</div><h3 style="margin-top:14px">Energie</h3><div class="tiles">{energy}</div>
<div class="card chart"><h3>Energie pro Tag</h3><div class="bars">{bars}</div><div style="height:18px"></div>
<small style="color:#757575">&#9632; Wärme (orange) &#9632; Strom (blau) – Beispieldaten</small></div></div>
</div></body></html>"""


# Entity IDs as Home Assistant generated them from the entity names (en.json).
RENAME = {
    "circuit_supply_temperature_tic": "primary_supply_temperature_tic",
    "circuit_return_temperature_trc": "primary_return_temperature_trc",
    "circuit_pressure_pcc": "primary_circuit_pressure_pcc",
    "circuit_pump_regulation_bc": "primary_pump_regulation_outdoor_unit",
    "buffer_temperature_heating": "buffer_tank_temperature_heating",
    "energy_heating_today": "heating_energy_today",
    "energy_electric_today": "electric_energy_today",
    "energy_heating_month": "heating_energy_this_month",
    "energy_electric_month": "electric_energy_this_month",
}

if __name__ == "__main__":
    import re
    body = Dumper.dump(view())
    for old, new in RENAME.items():
        body = re.sub(rf"(sensor\.ecoforest_ecoair_){old}\b", rf"\g<1>{new}", body)
    (OUT / "ecoair_dashboard.yaml").write_text(HEADER + body + "\n")
    if "--preview" in sys.argv:  # HTML mock-up for screenshots (needs the SVG)
        (OUT / "preview.html").write_text(preview_html())
    print("written")
