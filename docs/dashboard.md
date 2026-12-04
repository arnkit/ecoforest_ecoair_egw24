# Dashboard

> View, hydraulic schematic and generator scripts were created by Claude
> (Anthropic's AI assistant). The schematic carries a small credit line at the
> bottom; remove it in `dashboard/tools/make_svg.py` if you prefer.

A ready-made Home Assistant view for an ecoAIR outdoor unit with a Hidrokit
HK-EH-S indoor unit (plate heat exchanger), a direct heating group without
mixer and a series buffer in the return. It uses only standard cards – no
custom frontend cards.

![Dashboard preview](../dashboard/preview.png)

*Preview rendered outside Home Assistant with values from the test unit; the
energy bars show example data. Fonts and spacing differ slightly in Home
Assistant.*

## Files

| File | Purpose |
|---|---|
| [`dashboard/ecoair_hydraulik.svg`](../dashboard/ecoair_hydraulik.svg) | Background picture (own drawing) |
| [`dashboard/ecoair_dashboard.yaml`](../dashboard/ecoair_dashboard.yaml) | The view (sections layout) |
| [`dashboard/tools/make_svg.py`](../dashboard/tools/make_svg.py) | Generates the SVG |
| [`dashboard/tools/gen_dashboard.py`](../dashboard/tools/gen_dashboard.py) | Generates the YAML (`--preview` also writes an HTML mock-up) |

## Install

1. Copy `dashboard/ecoair_hydraulik.svg` to `/config/www/pictures/`
   (create the folder; restart Home Assistant once if `/config/www` is new).
   The view loads it as `/local/pictures/ecoair_hydraulik.svg`.
2. Open an existing dashboard → pencil (edit) → **+** next to the tabs.
3. In the *Add view* dialog: three-dot menu → **Edit in YAML**.
4. Replace the content with `dashboard/ecoair_dashboard.yaml`, save.

Files in `/config/www` can be fetched without login. The schematic contains
no live data, so this is harmless – do not put anything sensitive there.

## Layout

**Schematic (two columns wide).** Values sit where they are measured:

| Where | Values |
|---|---|
| Top left | heating power, electric power, COP |
| Outdoor air | outdoor temperature |
| Evaporator | evaporation temperature, frost level, evaporator ΔT; defrost icon while defrosting |
| Fan | fan speed |
| Refrigerant lines | suction gas, hot gas, condensing temperature; LP / HP / superheat chips; expansion valve opening |
| Compressor | speed, load |
| Primary (glycol) circuit | supply / return temperature, pressure, outdoor-unit pump |
| Hidrokit | flow setpoint (heating curve) |
| Buffer | buffer temperature |
| Top centre | alarm (only when an alarm is active) |

**Status / energy (right).** Operating mode, defrost, heating demand,
program, power, COP, compressor, outdoor and primary temperatures, setpoint,
alarm; energy today / this month / last month, SPF (month, last month,
12 months), pump and backup-heater energy; daily energy bars (14 days).

**History (48 h).** Temperatures with setpoint; heating and electric power;
defrost, fan, compressor and frost level.

**Refrigerant circuit, settings, compressor.** All refrigerant values,
heating cutoff, night mode with times and limits, heating curve points,
compressor hours, starts, starts per hour and inverter temperature.

## Entity IDs

The view uses the IDs from [entities.md](entities.md) (device
**Ecoforest ecoAIR**, entity ID format *device + entity*). If your IDs carry
an area prefix or another device name, replace `sensor.ecoforest_ecoair_` and
`binary_sensor.ecoforest_ecoair_` with find & replace – or regenerate the
IDs: *Settings → System → Entity ID format* without area, then select the
entities of the device and choose **Recreate entity IDs** (history is kept).

## Adapting the schematic

The picture matches one installation: ecoAIR 3-18, Hidrokit HK-EH-S, direct
group with overflow valve before the pump group, radiators, series buffer in
the return, DHW by a separate heat pump. To change it, edit
`dashboard/tools/make_svg.py`, run it, and move the overlay positions in
`dashboard/tools/gen_dashboard.py` (pixel coordinates on the 1200 × 720
picture) if components move. Then run `gen_dashboard.py` again.

Labels in the view are German; change the `name:` values or the generator.
