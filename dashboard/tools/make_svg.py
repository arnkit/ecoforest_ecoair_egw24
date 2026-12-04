"""Background picture: ecoAIR 3-18 (outdoor unit with refrigerant circuit) + Hidrokit HK-EH-S,
heating circuit and series buffer (1200 x 720). Own drawing, no manufacturer artwork.

    python3 dashboard/tools/make_svg.py
"""
W, H = 1200, 720
RED, BLUE, ORANGE, PINK = "#e8336d", "#3b7dd8", "#f39c12", "#d81b60"
SUCTION, COLDLIQ = "#7fb3e8", "#2f6fd1"
TXT, LINE = "#5f6368", "#c9c9c9"

out = []
def add(s): out.append(s)
def text(x, y, s, size=13, anchor="middle", weight=400, color=TXT):
    for i, l in enumerate(s.split("|")):
        add(f'<text x="{x}" y="{y + i*size*1.2:.1f}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" fill="{color}">{l}</text>')
def pipe(d, color, w=8):
    add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>')
def arrow(x, y, d, color, s=9):
    rot = {"r": 0, "d": 90, "l": 180, "u": 270}[d]
    add(f'<path d="M{x-s} {y-s*1.1} L{x+s} {y} L{x-s} {y+s*1.1} Z" fill="{color}" transform="rotate({rot} {x} {y})"/>')
def valve(x, y, color, vertical=False):
    rot = f' transform="rotate(90 {x} {y})"' if vertical else ""
    add(f'<g{rot}><path d="M{x-10} {y-9} L{x+10} {y+9} L{x+10} {y-9} L{x-10} {y+9} Z" fill="white" stroke="{color}" stroke-width="2.5"/></g>')
def pump(x, y, r=20):
    add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="white" stroke="#5f6368" stroke-width="3"/>')
    add(f'<path d="M{x-r*0.5} {y+r*0.5} L{x} {y-r*0.55} L{x+r*0.5} {y+r*0.5} Z" fill="#5f6368"/>')

add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Roboto, Arial, sans-serif">')
add('<title>ecoAIR hydraulic schematic</title>')
add('<desc>Drawn by Claude (Anthropic AI assistant) for github.com/arnkit/ecoforest_ecoair_egw24. Own drawing, no manufacturer artwork.</desc>')
add(f'''<defs>
<linearGradient id="unit" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#eeeeee"/></linearGradient>
<linearGradient id="outside" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#e8f1fb"/><stop offset="1" stop-color="#f5f9fd"/></linearGradient>
<linearGradient id="tank" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#e8336d"/><stop offset="0.5" stop-color="#b04fa8"/><stop offset="1" stop-color="#3b7dd8"/></linearGradient>
<linearGradient id="comp" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f06292"/><stop offset="1" stop-color="#c2185b"/></linearGradient>
<linearGradient id="cond" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f06292"/><stop offset="1" stop-color="#f5a623"/></linearGradient>
<linearGradient id="hx" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f48fb1"/><stop offset="1" stop-color="#90caf9"/></linearGradient>
<linearGradient id="coil" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7fb3e8"/><stop offset="1" stop-color="#2f6fd1"/></linearGradient>
<pattern id="hatch" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="10" stroke="#9aa0a6" stroke-width="2"/></pattern>
</defs>''')
add(f'<rect width="{W}" height="{H}" fill="white"/>')

# ---------------- outside + wall
WALL = 545
add(f'<rect x="0" y="0" width="{WALL}" height="{H}" fill="url(#outside)"/>')
add(f'<rect x="{WALL}" y="0" width="12" height="{H}" fill="url(#hatch)"/>')
add(f'<line x1="{WALL+12}" y1="0" x2="{WALL+12}" y2="{H}" stroke="#9aa0a6" stroke-width="2"/>')
text(30, 708, "AUSSEN", 12, "start", 600, "#8ab4e8")
text(1185, 708, "TECHNIKRAUM", 12, "end", 600, "#b0b0b0")

text(440, 60, "Außenluft", 12, "end", 600, "#5b8fd0")
# ---------------- outdoor unit casing
add(f'<rect x="20" y="105" width="505" height="570" rx="16" fill="url(#unit)" stroke="{LINE}" stroke-width="2"/>')
text(272, 130, "ecoAIR 3-18 kW · Außeneinheit (R290)", 15, weight=600)

# evaporator coil (29)
for y in range(180, 590, 14):
    add(f'<line x1="44" y1="{y}" x2="124" y2="{y}" stroke="#cfd8e3" stroke-width="1"/>')
add('<path d="M84 592 H52 V170 H65 V588 H78 V170 H91 V588 H104 V170 H117 V588 H84" fill="none" stroke="url(#coil)" stroke-width="6" stroke-linejoin="round"/>')
text(128, 604, "Verdampfer", 13, "start", 600)
# air in
for y in (230, 330, 430, 530):
    add(f'<path d="M24 {y} h14" stroke="#7fb3e8" stroke-width="3"/>'); arrow(40, y, "r", "#7fb3e8", 6)

# fan (27)
FX, FY = 205, 285
add(f'<circle cx="{FX}" cy="{FY}" r="66" fill="#f1f1f1" stroke="#d6d6d6" stroke-width="3"/>')
for a in (0, 120, 240):
    add(f'<path d="M{FX} {FY} C{FX+20} {FY-32} {FX+50} {FY-26} {FX+47} {FY-4} C{FX+30} {FY-1} {FX+16} {FY+2} {FX} {FY} Z" fill="#9aa0a6" transform="rotate({a} {FX} {FY})"/>')
add(f'<circle cx="{FX}" cy="{FY}" r="8" fill="#5f6368"/>')
text(FX, 372, "Lüfter", 13, weight=600)

# ---------------- refrigerant circuit (thin lines)
# suction: evaporator top -> 4-way valve -> compressor
pipe("M84 168 V150 H300 V318", SUCTION, 5)
pipe("M300 342 V430", SUCTION, 5)
arrow(190, 150, "r", SUCTION, 7); arrow(300, 395, "d", SUCTION, 7)
# discharge: compressor -> 4-way -> condenser
pipe("M340 430 V342", PINK, 5)
pipe("M320 330 H372 V200 H410", PINK, 5)
arrow(340, 395, "u", PINK, 7); arrow(372, 260, "u", PINK, 7)
# liquid: condenser -> receiver -> expansion valve -> evaporator
pipe("M420 440 V470", ORANGE, 5)
pipe("M420 540 V640 H240", ORANGE, 5)
pipe("M220 640 H84 V592", COLDLIQ, 5)
arrow(340, 640, "l", ORANGE, 7); arrow(150, 640, "l", COLDLIQ, 7)
# 4-way valve (44)
add('<rect x="284" y="318" width="60" height="24" rx="5" fill="white" stroke="#5f6368" stroke-width="2.5"/>')
text(314, 334, "4-Wege", 10)
# compressor (40)
add('<rect x="270" y="430" width="100" height="120" rx="34" fill="url(#comp)" stroke="#ad1457" stroke-width="2"/>')
add('<rect x="262" y="545" width="116" height="12" rx="4" fill="#424242"/>')
text(320, 580, "Verdichter", 13, weight=600)
# condenser plate HX (28)
add('<rect x="405" y="185" width="60" height="255" rx="6" fill="url(#cond)" stroke="#c2185b" stroke-width="2"/>')
for y in range(198, 432, 12):
    add(f'<line x1="410" y1="{y}" x2="460" y2="{y}" stroke="white" stroke-width="1.5" opacity="0.7"/>')
text(435, 178, "Verflüssiger", 12, weight=600)
# receiver/filter (33/30)
add('<rect x="405" y="470" width="30" height="70" rx="10" fill="#ffe0b2" stroke="#f39c12" stroke-width="2"/>')
text(442, 560, "Sammler", 10, "start")
# expansion valve (32)
valve(230, 640, "#5f6368")
text(230, 665, "Expansionsventil", 12)
# refrigerant legend
for i, (c, l) in enumerate([(PINK, "Heißgas"), (ORANGE, "Flüssig, warm"), (COLDLIQ, "Flüssig, kalt"), (SUCTION, "Sauggas")]):
    add(f'<line x1="142" y1="{528+i*15}" x2="162" y2="{528+i*15}" stroke="{c}" stroke-width="5" stroke-linecap="round"/>')
    text(168, 532+i*15, l, 10, "start")

# ---------------- primary water/glycol circuit (outdoor <-> Hidrokit)
SUP_Y, RET_Y = 215, 410
pipe(f"M465 {SUP_Y} H700", RED)
pipe(f"M700 {RET_Y} H465", BLUE)
pump(495, RET_Y, 15)
arrow(600, SUP_Y, "r", RED); arrow(600, RET_Y, "l", BLUE)
text(600, 250, "Primärkreis|Glykol-Wasser", 11, color="#8a8a8a")

# ---------------- Hidrokit HK-EH-S
add('<rect x="640" y="160" width="185" height="420" rx="12" fill="url(#unit)" stroke="#c9c9c9" stroke-width="2"/>')
text(732, 150, "Hidrokit HK-EH-S", 15, weight=600)
# separator plate HX (12)
add('<rect x="700" y="200" width="52" height="230" rx="6" fill="url(#hx)" stroke="#9e9e9e" stroke-width="2"/>')
for y in range(212, 424, 12):
    add(f'<line x1="704" y1="{y}" x2="748" y2="{y}" stroke="white" stroke-width="1.5" opacity="0.8"/>')
text(726, 452, "Trenn-WT|(Platten)", 11)
# secondary out with heater (10)
pipe(f"M752 {SUP_Y} H900", RED)
add(f'<path d="M768 {SUP_Y} l6 -12 l8 24 l8 -24 l8 24 l8 -24 l6 12" fill="none" stroke="{ORANGE}" stroke-width="3.5" stroke-linejoin="round"/>')
text(791, 192, "E-Heizstab", 10)
# secondary return with pump (13)
pipe(f"M900 520 H790 V{RET_Y} H752", BLUE)
pump(790, 470, 17)
text(790, 505, "Pumpe", 10)

# ---------------- heating circuit
# supply up to pump group, bypass (overflow valve) BEFORE pump group
pipe(f"M900 {SUP_Y} V105 H935", RED)
pipe("M1000 105 H1040", RED)
arrow(900, 140, "u", RED)
add('<rect x="935" y="70" width="70" height="70" rx="10" fill="url(#unit)" stroke="#c9c9c9" stroke-width="2"/>')
pump(970, 105, 18)
text(970, 158, "Pumpengruppe|ohne Mischer", 11)
pipe(f"M900 180 H1165", "#b0b0b0", 6)
valve(1080, 180, "#8a8a8a")
text(1080, 204, "Überströmventil", 11)
# radiators
add(f'<rect x="1040" y="45" width="140" height="110" rx="6" fill="#fbe3ea" stroke="{RED}" stroke-width="2"/>')
for x in range(1052, 1176, 14):
    add(f'<rect x="{x}" y="55" width="8" height="90" rx="4" fill="#f5b8c9"/>')
text(1110, 36, "Heizkörper", 13, weight=600)
# return: radiators -> buffer
pipe("M1165 155 V380 H1110", BLUE)
arrow(1165, 270, "d", BLUE)
# buffer tank
add('<rect x="960" y="360" width="150" height="290" rx="40" fill="url(#tank)" stroke="#d0d0d0" stroke-width="3"/>')
add('<rect x="960" y="360" width="150" height="290" rx="40" fill="white" opacity="0.18"/>')
text(1035, 675, "Pufferspeicher 200 L", 14, weight=600)
text(1035, 692, "Reihenpuffer im Rücklauf", 11)
# buffer -> Hidrokit secondary return
pipe("M960 620 H900 V520", BLUE)
arrow(930, 620, "l", BLUE)
text(860, 600, "Heizkreis|Rücklauf", 11, color=BLUE, weight=600)
text(860, 245, "Heizkreis|Vorlauf", 11, color=RED, weight=600)

text(575, 708, "Schema erstellt von Claude (Anthropic) · github.com/arnkit/ecoforest_ecoair_egw24", size=10, anchor="start", color="#9aa0a6")
add("</svg>")
import pathlib
(pathlib.Path(__file__).resolve().parents[1] / "ecoair_hydraulik.svg").write_text("\n".join(out))
