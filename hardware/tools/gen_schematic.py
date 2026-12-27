#!/usr/bin/env python3
"""Genererer hardware/nixie-clock.kicad_sch fra en netteliste i Python.

Skjemaet er delt i funksjonsblokker med stiplet ramme. Innenfor en blokk kobles komponentene med
ledninger, forsyningene med strømsymboler (GND, VBUS, +3V3, +5V, +170V), og labels brukes
bare for signaler som går mellom blokkene. Koordinatene er i mm på et rutenett på 1,27 mm.
Kjør på nytt etter endringer:

    python3 hardware/tools/gen_schematic.py

NB: Skriptet overskriver skjemaet. Når du begynner å redigere for hånd i
KiCad, slutter du å bruke skriptet (eller overfører endringene hit først).
"""
import os
import subprocess
import sys
import uuid

sys.path.insert(0, os.path.dirname(__file__))
from sexpr import Sym, dump, find, find1, parse  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.dirname(HERE)
from kicad_paths import FPDIR, symbol_lib_files  # noqa: E402
OUT = os.path.join(HW, "nixie-clock.kicad_sch")
ROOT_UUID = "6f1b2a3c-0d4e-4f50-8a61-72b8c9d0e1f2"
PROJECT = "nixie-clock"

# Stabile UUID-er (samme hver gang skriptet kjøres → små git-differ)
_ns = uuid.UUID("0b5e7c1e-6e1c-4a4b-9a55-6c6f636b0000")


def uid(*key):
    return str(uuid.uuid5(_ns, "/".join(str(k) for k in key)))


# ---------------------------------------------------------------------------
# Symbolbibliotek
# ---------------------------------------------------------------------------
_libs = {}


def _lib(name):
    if name not in _libs:
        paths = [os.path.join(HW, "nixie.kicad_sym")] if name == "nixie" else symbol_lib_files(name)
        lib = None
        for path in paths:   # KiCad 10: én fil per symbol, slås sammen til ett bibliotek
            s = parse(open(path, encoding="utf-8").read())
            if lib is None:
                lib = s
            else:
                lib.extend(find(s, "symbol"))
        _libs[name] = lib
    return _libs[name]


def _raw(lib, name):
    for s in find(_lib(lib), "symbol"):
        if s[1] == name:
            return s
    raise KeyError(f"{lib}:{name}")


def lib_symbol(lib_id):
    """Flatet symbol (extends løst opp) slik det lagres i lib_symbols."""
    lib, name = lib_id.split(":")
    s = _raw(lib, name)
    ext = find1(s, "extends")
    body = _raw(lib, ext[1]) if ext else s
    parent = ext[1] if ext else name
    out = [Sym("symbol"), lib_id]
    for e in body[2:]:
        if isinstance(e, list) and e[0] in ("property", "symbol", "extends", "embedded_fonts"):
            continue
        out.append(e)
    for e in s[2:]:
        if isinstance(e, list) and e[0] == "property":
            out.append(e)
    for e in find(body, "symbol"):
        sub = list(e)
        sub[1] = name + sub[1][len(parent):]
        out.append(sub)
    out.append([Sym("embedded_fonts"), Sym("no")])
    return out


# TPIC6B595-kjeden: nivåskifter → U10 → U11 → … → U15 (SER OUT → SER IN). For hver brikke: DRAIN0–7 →
# (rør, katode). Høyre halvdel: U13 og U15 står rett under N2 og N1, U14 mellom dem; de fire nederste
# katodene (K4–K7) går rett ned gjennom kanalen under brikken, sidekatodene og desimalpunktet utenfor.
# Venstre halvdel (plassering 2026-11-15): U10, U11 og U12 står til høyre for N4 og N3. N4 føder hele U10
# gjennom kanalen og venstre kolonne på U11 utenfra; N3 føder høyre kolonne på U11 fra kanalen og hele
# U12 gjennom kanalen. Rekkefølgen er valgt slik at sporene ikke krysser hverandre og aldri går mellom
# rørbena; firmware oversetter (core/src/display.rs, DIGIT_OUTPUT/DP_OUTPUT).
TPIC_MAP = {
    "U10": [(4, "K7"), (4, "K6"), (4, "K5"), (4, "K4"), (4, "RDP"), (4, "K0"), (4, "K9"), (4, "K8")],
    "U11": [(3, "RDP"), (3, "K0"), (3, "K9"), (3, "K8"), (4, "LDP"), (4, "K1"), (4, "K2"), (4, "K3")],
    "U12": [(3, "K3"), (3, "K2"), (3, "K1"), (3, "LDP"), (3, "K7"), (3, "K6"), (3, "K5"), (3, "K4")],
    "U13": [(2, "K7"), (2, "K6"), (2, "K5"), (2, "K4"), (2, "K8"), (2, "K9"), (2, "K0"), (2, "RDP")],
    "U14": [(1, "K8"), (1, "K9"), (1, "K0"), (1, "RDP"), (2, "LDP"), (2, "K1"), (2, "K2"), (2, "K3")],
    "U15": [(1, "LDP"), (1, "K1"), (1, "K2"), (1, "K3"), (1, "K7"), (1, "K6"), (1, "K5"), (1, "K4")],
}


def pins_of(lib_id, unit):
    sym = lib_symbol(lib_id)
    name = lib_id.split(":")[1]
    pins = []
    for sub in find(sym, "symbol"):
        u = int(sub[1][len(name) + 1:].split("_")[0])
        if u not in (0, unit):
            continue
        for p in find(sub, "pin"):
            at = find1(p, "at")
            pins.append({
                "num": find1(p, "number")[1],
                "name": find1(p, "name")[1],
                "type": str(p[1]),
                "x": float(at[1]), "y": float(at[2]), "a": int(float(at[3])),
            })
    return pins


def units_of(lib_id):
    name = lib_id.split(":")[1]
    us = {int(s[1][len(name) + 1:].split("_")[0]) for s in find(lib_symbol(lib_id), "symbol")}
    return sorted(u for u in us if u > 0) or [1]


def prop_of(lib_id, key):
    for p in find(lib_symbol(lib_id), "property"):
        if p[1] == key:
            return p[2]
    return ""


# ---------------------------------------------------------------------------
# Skjemaobjekter
# ---------------------------------------------------------------------------
G = 2.54
items = []        # symboler, labels, ledninger, no_connect, tekst
used_libs = {}
refs = {}
nets_seen = {}
NC = None         # markør for ikke tilkoblet
conn_pts = set()  # pinneender: ledninger deles der de passerer en pinne


def split_wires():
    """Del ledninger ved alle tilkoblingspunkter som ligger midt på dem (pinneender, knutepunkter,
    labels og andre ledningsender). KiCad kobler bare i endepunktene til en ledning."""
    pts = set(conn_pts)
    for it in items:
        if it[0] == "wire":
            for xy in find(find1(it, "pts"), "xy"):
                pts.add((xy[1], xy[2]))
        elif it[0] in ("junction", "label"):
            at = find1(it, "at")
            pts.add((at[1], at[2]))
    out = []
    tees = set()
    have = {(find1(it, "at")[1], find1(it, "at")[2]) for it in items if it[0] == "junction"}
    for it in items:
        if it[0] != "wire":
            out.append(it)
            continue
        (_, x1, y1), (_, x2, y2) = find(find1(it, "pts"), "xy")
        inner = sorted({p for p in pts if p not in ((x1, y1), (x2, y2)) and
                        min(x1, x2) <= p[0] <= max(x1, x2) and min(y1, y2) <= p[1] <= max(y1, y2) and
                        (x1 == x2 == p[0] or y1 == y2 == p[1])},
                       key=lambda p: abs(p[0] - x1) + abs(p[1] - y1))
        chain = [(x1, y1)] + inner + [(x2, y2)]
        tees.update(inner)
        for (a, b), (c, d) in zip(chain, chain[1:]):
            out.append([Sym("wire"), [Sym("pts"), [Sym("xy"), a, b], [Sym("xy"), c, d]],
                        [Sym("stroke"), [Sym("width"), 0], [Sym("type"), Sym("default")]],
                        [Sym("uuid"), uid("wire", a, b, c, d)]])
    items[:] = out
    for p in tees - have:
        junction(*p)

# Forsyningsnett tegnes med strømsymboler (globale nett uten «/» foran navnet)
POWER = {"GND": "power:GND", "VBUS": "power:VBUS", "+3V3": "power:+3V3", "+5V": "power:+5V",
         "+170V": "power:HT"}
_npwr = [0]


def snap(v):
    return round(round(v / 1.27) * 1.27, 2)


def rot(dx, dy, r):
    # lib-koordinater (y opp) → skjerm (y ned), deretter rotasjon r (CCW)
    sx, sy = dx, -dy
    for _ in range((r // 90) % 4):
        sx, sy = sy, -sx
    return sx, sy


def font(size=1.27, bold=False):
    f = [Sym("font"), [Sym("size"), size, size]]
    if bold:
        f.append([Sym("bold"), Sym("yes")])
    return f


def text(s, x, y, size=1.27, bold=False):
    items.append([Sym("text"), s, [Sym("exclude_from_sim"), Sym("no")], [Sym("at"), x, y, 0],
                  [Sym("effects"), font(size, bold), [Sym("justify"), Sym("left"), Sym("bottom")]],
                  [Sym("uuid"), uid("text", s, x, y)]])


def notes(x, y, *lines):
    for i, s in enumerate(lines):
        text(s, x, y + i * 3.5)


def frame(x0, y0, x1, y1, title):
    """Stiplet ramme rundt en funksjonsblokk, med tittel øverst til venstre."""
    items.append([Sym("rectangle"), [Sym("start"), x0, y0], [Sym("end"), x1, y1],
                  [Sym("stroke"), [Sym("width"), 0.3], [Sym("type"), Sym("dash")]],
                  [Sym("fill"), [Sym("type"), Sym("none")]], [Sym("uuid"), uid("frame", title)]])
    text(title, x0 + 2, y0 + 5, 2.2, True)


def logo(x, y, d):
    """Tårnseiler-logoen (tools/logo.py) som fylte polylinjer, sentrert i (x, y), ytre diameter d mm."""
    from logo import logo_polygons
    for i, poly in enumerate(logo_polygons(d)):
        pts = [Sym("pts")] + [[Sym("xy"), round(x + px, 3), round(y + py, 3)] for px, py in poly + poly[:1]]
        items.append([Sym("polyline"), pts, [Sym("stroke"), [Sym("width"), 0], [Sym("type"), Sym("solid")], [Sym("color"), 31, 42, 58, 1]],
                      [Sym("fill"), [Sym("type"), Sym("color")], [Sym("color"), 31, 42, 58, 1]],
                      [Sym("uuid"), uid("logo", i)]])


def label(net, x, y, ang=0):
    x, y = round(x, 2), round(y, 2)
    just = {0: "left", 90: "left", 180: "right", 270: "right"}[ang]
    items.append([Sym("label"), net, [Sym("at"), x, y, ang],
                  [Sym("effects"), font(), [Sym("justify"), Sym(just), Sym("bottom")]],
                  [Sym("uuid"), uid("label", net, x, y)]])


def wire(x1, y1, x2, y2):
    items.append([Sym("wire"), [Sym("pts"), [Sym("xy"), x1, y1], [Sym("xy"), x2, y2]],
                  [Sym("stroke"), [Sym("width"), 0], [Sym("type"), Sym("default")]],
                  [Sym("uuid"), uid("wire", x1, y1, x2, y2)]])


def w(*pts):
    """Ledning gjennom punktene (rette strekk)."""
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        wire(round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2))


def junction(x, y):
    items.append([Sym("junction"), [Sym("at"), round(x, 2), round(y, 2)], [Sym("diameter"), 0],
                  [Sym("color"), 0, 0, 0, 0], [Sym("uuid"), uid("junction", x, y)]])


def rail(pts):
    """Skinne gjennom punkter på en rett linje: delt i strekk, med knutepunkt på de indre punktene."""
    pts = sorted(pts)
    for a, b in zip(pts, pts[1:]):
        w(a, b)
    for p in pts[1:-1]:
        junction(*p)


def hrail(y, xs):
    rail([(x, y) for x in xs])


def no_connect(x, y):
    items.append([Sym("no_connect"), [Sym("at"), x, y], [Sym("uuid"), uid("nc", x, y)]])


def pwr(net, x, y, ang):
    """Strømsymbol med pinnen i (x, y), vendt bort i retning ang (0 høyre, 90 opp, 180 venstre, 270 ned)."""
    lib_id = POWER[net]
    used_libs[lib_id] = True
    x, y = round(x, 2), round(y, 2)
    conn_pts.add((x, y))
    r = ({270: 0, 0: 90, 90: 180, 180: 270} if net == "GND" else {90: 0, 180: 90, 270: 180, 0: 270})[ang]
    _npwr[0] += 1
    ref = f"#PWR{_npwr[0]:03d}"
    vx, vy = 0, 0
    for pr in find(lib_symbol(lib_id), "property"):
        if pr[1] == "Value":
            at = find1(pr, "at")
            vx, vy = rot(float(at[1]), float(at[2]), r)
    hide = [Sym("hide"), Sym("yes")]

    def prop(k, v, px, py, hidden=False):
        e = [Sym("effects"), font()]
        if hidden:
            e.append(hide)
        return [Sym("property"), k, v, [Sym("at"), round(px, 2), round(py, 2), 0], e]

    items.append([Sym("symbol"), [Sym("lib_id"), lib_id], [Sym("at"), x, y, r], [Sym("unit"), 1],
                  [Sym("exclude_from_sim"), Sym("no")], [Sym("in_bom"), Sym("no")], [Sym("on_board"), Sym("yes")],
                  [Sym("dnp"), Sym("no")], [Sym("uuid"), uid("pwr", net, x, y)],
                  prop("Reference", ref, x, y, True), prop("Value", net, x + vx, y + vy),
                  prop("Footprint", "", x, y, True), prop("Datasheet", "", x, y, True),
                  [Sym("pin"), "1", [Sym("uuid"), uid("pwr", net, x, y, "pin")]],
                  [Sym("instances"), [Sym("project"), PROJECT,
                   [Sym("path"), "/" + ROOT_UUID, [Sym("reference"), ref], [Sym("unit"), 1]]]]])


def check_footprint(fp):
    if not fp:
        return
    lib, name = fp.split(":")
    base = os.path.join(HW, "nixie.pretty") if lib == "nixie" else os.path.join(FPDIR, lib + ".pretty")
    path = os.path.join(base, name + ".kicad_mod")
    if not os.path.exists(path):
        print(f"ADVARSEL: fotavtrykk finnes ikke: {fp}", file=sys.stderr)


def place(lib_id, ref, value, x, y, nets, r=0, unit=1, fp=None, stub=2.54, props_at=None, extra=None, bare=(),
          dnp=False, in_bom=True):
    """Plasser et symbol. `nets` mapper pinnenummer eller -navn → nett (None = ikke tilkoblet).
    Pinner i `bare` kobles med ledninger av den som kaller. Andre pinner får en kort stubb med
    strømsymbol (forsyningsnett) eller label (signaler mellom blokker)."""
    x, y = snap(x), snap(y)
    used_libs[lib_id] = True
    fp = fp if fp is not None else prop_of(lib_id, "Footprint")
    check_footprint(fp)
    pins = pins_of(lib_id, unit)
    seen_pos = set()
    pin_entries = []
    ends = {}
    for p in pins:
        dx, dy = rot(p["x"], p["y"], r)
        px, py = round(x + dx, 2), round(y + dy, 2)
        pin_entries.append([Sym("pin"), p["num"], [Sym("uuid"), uid(ref, unit, "pin", p["num"])]])
        ends[p["num"]] = ends[p["name"]] = (px, py)
        conn_pts.add((px, py))
        key = (px, py)
        net = nets.get(p["name"], nets.get(p["num"], "__unset__"))
        if key in seen_pos:
            continue  # stablede (skjulte) pinner på samme punkt
        seen_pos.add(key)
        if p["type"] == "no_connect":
            continue
        if net == "__unset__" or net is None:
            no_connect(px, py)
            continue
        nets_seen.setdefault(net, []).append(f"{ref}.{p['num']}")
        if p["num"] in bare or p["name"] in bare:
            continue
        # retning ut fra symbolet = pinnevinkel + 180, etter rotasjon
        ang = (p["a"] + r + 180) % 360
        ux, uy = {0: (1, 0), 90: (0, -1), 180: (-1, 0), 270: (0, 1)}[ang]
        ex, ey = round(px + ux * stub, 2), round(py + uy * stub, 2)
        wire(px, py, ex, ey)
        if net in POWER:
            pwr(net, ex, ey, ang)
        else:
            label(net, ex, ey, ang)
    unknown = set(nets) - {p["num"] for p in pins} - {p["name"] for p in pins}
    if unknown:
        raise SystemExit(f"{ref}: ukjente pinner {unknown}")

    hide = [Sym("hide"), Sym("yes")]
    # Feltvinkel lagres relativt til symbolet: for roterte symboler gir 90 vannrett tekst.
    fa = 90 if r in (90, 270) else 0

    def lib_pos(key):
        for pr in find(lib_symbol(lib_id), "property"):
            if pr[1] == key:
                at = find1(pr, "at")
                dx, dy = rot(float(at[1]), float(at[2]), r)
                eff = find1(pr, "effects")
                j = find1(eff, "justify") if eff else None
                return round(x + dx, 2), round(y + dy, 2), (str(j[1]) if j and len(j) > 1 else None)
        return x, y, None

    def prop(k, v, px, py, hidden=False, j="left"):
        e = [Sym("effects"), font()]
        if j:
            e.append([Sym("justify"), Sym(j)])
        if hidden:
            e.append(hide)
        return [Sym("property"), k, v, [Sym("at"), px, py, fa], e]

    if props_at is None:
        (rx, ry, rj), (vx, vy, vj) = lib_pos("Reference"), lib_pos("Value")
        ref_p, val_p = prop("Reference", ref, rx, ry, j=rj), prop("Value", value, vx, vy, j=vj)
    else:
        rx, ry = props_at
        ref_p, val_p = prop("Reference", ref, rx, ry), prop("Value", value, rx, ry + 2.54)

    sym = [Sym("symbol"), [Sym("lib_id"), lib_id], [Sym("at"), x, y, r], [Sym("unit"), unit],
           [Sym("exclude_from_sim"), Sym("no")], [Sym("in_bom"), Sym("yes" if in_bom else "no")],
           [Sym("on_board"), Sym("yes")], [Sym("dnp"), Sym("yes" if dnp else "no")], [Sym("uuid"), uid(ref, unit)],
           ref_p, val_p,
           prop("Footprint", fp, x, y, True),
           prop("Datasheet", prop_of(lib_id, "Datasheet"), x, y, True)]
    for k, v in (extra or {}).items():
        sym.append(prop(k, v, x, y, True))
    for e in (ref_p, val_p):
        if fa:
            e[3][3] = 0 if e[1] in ("Reference", "Value") and props_at is None else fa
    sym += pin_entries
    sym.append([Sym("instances"), [Sym("project"), PROJECT,
                [Sym("path"), "/" + ROOT_UUID, [Sym("reference"), ref], [Sym("unit"), unit]]]])
    items.append(sym)
    refs[ref] = value
    return ends


# Små hjelpere for passive komponenter --------------------------------------
R0805 = "Resistor_SMD:R_0805_2012Metric"
R1206 = "Resistor_SMD:R_1206_3216Metric"
R0603 = "Resistor_SMD:R_0603_1608Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
C1210 = "Capacitor_SMD:C_1210_3225Metric"


def _two(lib_id, ref, val, x, y, a, b, fp, r, bare, props_at):
    if props_at is None:
        props_at = (x + 2.54, y - 1.27) if r in (0, 180) else (x - 2.54, y - 3.81)
    return place(lib_id, ref, val, x, y, {"1": a, "2": b}, r=r, fp=fp, props_at=props_at, bare=bare)


def R(ref, val, x, y, a, b, fp=R0805, r=0, bare=(), props_at=None):
    """Motstand. r=0: pinne 1 opp; 90: pinne 1 til venstre; 180: ned; 270: til høyre."""
    return _two("Device:R", ref, val, x, y, a, b, fp, r, bare, props_at)


def C(ref, val, x, y, a, b, fp=C0805, r=0, bare=(), props_at=None):
    return _two("Device:C", ref, val, x, y, a, b, fp, r, bare, props_at)


def shunt(kind, ref, val, x, ytop, top, bot, fp=None, bare_bot=False):
    """Loddrett komponent med pinne 1 på en skinne i (x, ytop); pinne 2 til `bot`."""
    f = kind if fp is None else None
    fn = R if kind == "R" else C
    kw = {"fp": fp} if fp else {}
    return fn(ref, val, x, ytop + 3.81, top, bot, bare=("1", "2") if bare_bot else ("1",), **kw)


_nflg = [0]


def flag(net, x, y):
    """PWR_FLAG med pinnen på et punkt på en ledning."""
    _nflg[0] += 1
    place("power:PWR_FLAG", f"#FLG{_nflg[0]:02d}", "PWR_FLAG", x, y, {"1": net}, fp="",
          props_at=(x + 1.27, y - 3.81), bare=("1",))


# ---------------------------------------------------------------------------
# Kretsen
# ---------------------------------------------------------------------------
def build():
    usb_pd()
    ldo_3v3()
    ldo()
    boost()
    mcu()
    rtc_etc()
    drivers()


def usb_pd():
    frame(10, 15, 160, 128, "1  USB-C inn og USB PD")
    # Vertikal («top entry») USB-C på undersiden; kabel fra panelkontakt i boksen.
    j1 = place("Connector:USB_C_Receptacle_USB2.0_16P", "J1", "GT-USB-7051A", 30.48, 76.2,
               {"A4": "VBUS_IN", "A5": "CC1", "B5": "CC2", "A7": "USB_DM", "B7": "USB_DM", "A6": "USB_DP",
                "B6": "USB_DP", "A8": None, "B8": None, "A1": "GND", "SH": "GND"},
               fp="Connector_USB:USB_C_Receptacle_G-Switch_GT-USB-7051x",
               bare=("A4", "A5", "B5", "A7", "B7", "A6", "B6", "A1", "SH"))
    gm = (j1["SH"][0] + 2.54, j1["SH"][1])
    w(j1["SH"], gm, j1["A1"])
    junction(*gm)
    pwr("GND", *j1["A1"], 270)
    flag("GND", *gm)
    for a, b, net in (("A7", "B7", "USB_DM"), ("A6", "B6", "USB_DP")):
        w(j1[a], j1[b])
        w(j1[a], (j1[a][0] + 12.7, j1[a][1]))
        label(net, j1[a][0] + 12.7, j1[a][1])
    vx, vy = j1["A4"]
    ry = 40.64          # VBUS-skinna
    w((vx, vy), (vx + 2.54, vy), (vx + 2.54, ry), (vx + 7.62, ry))
    label("VBUS_IN", vx + 2.54, vy - 5.08, 90)
    # Polyfuse først, så TVS: leder TVS-en ved overspenning, går sikringen i stedet for at noe brenner.
    f1 = place("Device:Polyfuse", "F1", "0.5A hold ≥24V 1812", vx + 11.43, ry, {"1": "VBUS_IN", "2": "VBUS"},
               r=90, fp="Fuse:Fuse_1812_4532Metric", props_at=(vx + 7.62, ry - 6.35), bare=("1", "2"))
    x0 = f1["2"][0]
    u1 = place("Interface_USB:STUSB4500QTR", "U1", "STUSB4500QTR", 119.38, 91.44,
               {"RESET": "GND", "CC1": "CC1", "CC1DB": "CC1", "CC2": "CC2", "CC2DB": "CC2",
                "VBUS_VS_DISCH": "VBUS", "SCL": "I2C_SCL", "SDA": "I2C_SDA", "ALERT": "PD_ALERT",
                "ADDR0": "GND", "ADDR1": "GND", "VDD": "VBUS", "VSYS": "GND", "GND": "GND",
                "VREG_1V2": "PD_VREG1V2", "VREG_2V7": "PD_VREG2V7", "VBUS_EN_SNK": None,
                "POWER_OK2": None, "POWER_OK3": None, "DISCH": "PD_DISCH", "A_B_SIDE": None,
                "ATTACH": None, "GPIO": None},
               bare=("CC1", "CC1DB", "CC2", "CC2DB", "VDD", "VREG_1V2", "VREG_2V7", "DISCH"))
    vdd = u1["VDD"]
    hrail(ry, [x0, x0 + 5.08, x0 + 15.24, x0 + 27.94, x0 + 38.1, x0 + 48.26, vdd[0]])
    w((vdd[0], ry), vdd)
    place("Device:D_TVS", "D1", "SMAJ24CA",   # toveis: symbolet er toveis, så polariteten spiller ingen rolle
          x0 + 5.08, ry + 3.81, {"1": "GND", "2": "VBUS"}, r=90,
          fp="Diode_SMD:D_SMA", props_at=(x0 - 6.35, ry + 6.35), bare=("2",))
    shunt("C", "C1", "10u 50V", x0 + 15.24, ry, "VBUS", "GND", fp=C1206)
    shunt("C", "C2", "1u 50V", x0 + 27.94, ry, "VBUS", "GND")
    pwr("VBUS", x0 + 38.1, ry, 90)
    flag("VBUS", x0 + 48.26, ry)
    # CC-linjene (CC1/CC1DB og CC2/CC2DB koblet sammen ved brikken)
    for cc, db, xt, net in (("A5", "CC1", 96.52, "CC1"), ("B5", "CC2", 93.98, "CC2")):
        a, p1, p2 = j1[cc], u1[db], u1[db + "DB"]
        w(a, (xt, a[1]), (xt, p2[1]), p2)
        w((xt, p1[1]), p1)
        junction(xt, p1[1])
        label(net, a[0] + 2.54, a[1])
    # VREG-kondensatorene til høyre for brikken
    p = u1["VREG_1V2"]
    w(p, (p[0], 55.88), (147.32, 55.88))
    shunt("C", "C3", "1u 50V", 147.32, 55.88, "PD_VREG1V2", "GND")
    p = u1["VREG_2V7"]
    w(p, (p[0], 60.96), (139.7, 60.96))
    shunt("C", "C4", "1u 50V", 139.7, 60.96, "PD_VREG2V7", "GND")
    # Utladning av VBUS via R1
    d = u1["DISCH"]
    R("R1", "1k", d[0] + 7.62, d[1] - 6.35, "VBUS", "PD_DISCH", bare=("2",))
    w((d[0] + 7.62, d[1] - 2.54), (d[0] + 7.62, d[1]), d)
    notes(15, 112, "STUSB4500 (adr. 0x28): firmware ber om 20 V, så 15 V og til slutt 12 V,",
          "etter laderens profiler (lest via ALERT).",
          "F1 (polyfuse), TVS og C1 nær kontakten. VBUS kan bli 20 V.")


def ldo_3v3():
    frame(165, 15, 300, 75, "2  Forsyning 3,3 V (lineær)")
    # HT7533-1 (SOT-89, maks 30 V inn, 100 mA, basisdel hos JLCPCB) rett fra VBUS. Last ca. 20 mA:
    # (20 V − 3,3 V) × 20 mA ≈ 0,33 W. Pinne 2 (VIN) er kjøleflaten, så den får kobber på VBUS.
    u2 = place("Regulator_Linear:HT75xx-1-SOT89", "U2", "HT7533-1", 210.82, 45.72,
               {"VIN": "VBUS", "GND": "GND", "VOUT": "+3V3"}, bare=("VIN", "VOUT"))
    i, o = u2["VIN"], u2["VOUT"]
    hrail(i[1], [i[0] - 15.24, i[0] - 10.16, i[0]])
    pwr("VBUS", i[0] - 15.24, i[1], 90)
    shunt("C", "C5", "10u 50V", i[0] - 10.16, i[1], "VBUS", "GND", fp=C1206)
    hrail(o[1], [o[0], o[0] + 12.7, o[0] + 25.4, o[0] + 33.02])
    shunt("C", "C7", "22u 10V", o[0] + 12.7, o[1], "+3V3", "GND", fp=C1206)
    shunt("C", "C8", "22u 10V", o[0] + 25.4, o[1], "+3V3", "GND", fp=C1206)
    pwr("+3V3", o[0] + 33.02, o[1], 90)
    notes(170, 66, "HT7533-1: fast 3,3 V, lineær. Inn: VBUS (12–20 V), maks 30 V.",
          "Tap ca. 0,33 W ved 20 V inn og 20 mA. Kobberflate på VIN (pinne 2).")


def ldo():
    frame(165, 80, 300, 160, "3  Forsyning 5 V (lineær)")
    # --- 5 V til nivåskifter, TPIC6B595 og nRF-ens VBUS (tåler maks 5,5 V)
    # 78L05 (SOT-89, maks 30 V inn, 100 mA, basisdel hos JLCPCB). Pinne 2 (GND) er kjøleflaten.
    u = place("Regulator_Linear:L78L05_SOT89", "U3", "78L05", 200.66, 116.84,
              {"IN": "VBUS", "GND": "GND", "OUT": "+5V"}, bare=("IN", "OUT"))
    i, o = u["IN"], u["OUT"]
    hrail(i[1], [i[0] - 20.32, i[0] - 15.24, i[0]])
    pwr("VBUS", i[0] - 20.32, i[1], 90)
    shunt("C", "C9", "1u 50V", i[0] - 15.24, i[1], "VBUS", "GND")
    hrail(o[1], [o[0], o[0] + 15.24, o[0] + 22.86])
    shunt("C", "C10", "2u2", o[0] + 15.24, o[1], "+5V", "GND")
    pwr("+5V", o[0] + 22.86, o[1], 90)
    notes(255, 114, "78L05: fast 5 V. Last: TPIC6B595,", "CD40109B og nRF VBUS (få mA).")


def boost():
    frame(305, 15, 585, 132, "4  Boost 170 V (av når HV_EN er lav)")
    text("FARE: 170 V – minst 2,5 mm avstand til lavspenning på kortet", 307, 26, 1.5, True)
    u4 = place("Regulator_Switching:LT3757EMSE", "U4", "LT3757EMSE", 365.76, 71.12,
               {"~{SHDN}/UVLO": "HV_EN", "SYNC": "GND", "RT": "HV_RT", "SS": "HV_SS", "VC": "HV_VC",
                "VIN": "VBUS", "GND": "GND", "GATE": "HV_GATE", "SENSE": "HV_ISENSE", "FBX": "HV_FB",
                "INTVCC": "HV_INTVCC"},
               bare=("~{SHDN}/UVLO", "RT", "SS", "VC", "VIN", "GATE", "SENSE", "FBX", "INTVCC"))
    ry = 38.1
    # Venstre side: hver pinne til sin egen kolonne, komponenten ned til GND
    sh = u4["~{SHDN}/UVLO"]
    w(sh, (312.42, sh[1]))
    label("HV_EN", 312.42, sh[1], 180)
    R("R2", "100k", 320.04, sh[1] + 3.81, "HV_EN", "GND", bare=("1",))
    p = u4["RT"]
    w(p, (327.66, p[1]))
    R("R3", "150k", 327.66, p[1] + 3.81, "HV_RT", "GND", bare=("1",))
    p = u4["SS"]
    w(p, (335.28, p[1]))
    C("C12", "100n", 335.28, p[1] + 3.81, "HV_SS", "GND", fp=C0603, bare=("1",))
    vc = u4["VC"]
    hrail(vc[1], [342.9, 350.52, vc[0]])
    C("C13", "100p", 342.9, vc[1] + 3.81, "HV_VC", "GND", fp=C0603, bare=("1",))
    R("R4", "10k", 350.52, vc[1] + 3.81, "HV_VC", "HV_VC_RC", bare=("1", "2"))
    C("C14", "10n", 350.52, vc[1] + 11.43, "HV_VC_RC", "GND", fp=C0603, bare=("1",))
    # Inngang
    vin = u4["VIN"]
    w(vin, (vin[0], ry))
    l2 = place("Device:L", "L2", "100u SMDRI127-101M", 394.97, ry, {"1": "VBUS", "2": "HV_SW"}, r=90,
               fp="Inductor_SMD:L_Coilcraft_MSS1278-XXX", props_at=(381.0, ry - 7.62), bare=("1", "2"))
    hrail(ry, [320.04, 327.66, 342.9, vin[0], l2["1"][0]])
    pwr("VBUS", 320.04, ry, 90)
    # 2 × 10 µF 50 V (basisdel hos JLCPCB, ca. 5 µF hver ved 20 V)
    shunt("C", "C11", "10u 50V", 327.66, ry, "VBUS", "GND", fp=C1206)
    shunt("C", "C34", "10u 50V", 342.9, ry, "VBUS", "GND", fp=C1206)
    # Bryter, diode og utgang
    gate = u4["GATE"]
    q1 = place("Transistor_FET:IPD50R380CE", "Q1", "IPD60R1K0CE",   # samme symbol og pinnefordeling (CoolMOS CE, DPAK)
               396.24, gate[1],
               {"G": "HV_GATE", "D": "HV_SW", "S": "HV_ISENSE"}, props_at=(401.32, gate[1] - 1.27),
               bare=("G", "D", "S"))
    w(gate, q1["G"])
    label("HV_GATE", gate[0] + 2.54, gate[1])
    d2 = place("Device:D", "D2", "US1M 1000V", 406.4, ry, {"2": "HV_SW", "1": "+170V"}, r=180,
               fp="Diode_SMD:D_SMA", props_at=(403.86, ry - 10.16), bare=("1", "2"))
    node = l2["2"]
    w(node, d2["2"])
    w(node, q1["D"])
    junction(*node)
    label("HV_SW", node[0], node[1] + 12.7, 90)
    sen = u4["SENSE"]
    w(sen, q1["S"])
    label("HV_ISENSE", sen[0] + 2.54, sen[1])
    shunt("R", "R5", "0.1 1%", q1["S"][0], q1["S"][1], "HV_ISENSE", "GND", fp=R1206)   # ca. 15 mW, basisdel
    junction(*q1["S"])
    # 170 V-skinna med filmkondensator, keramisk kondensator og tilbakekoblingskjeden
    k = d2["1"][0]
    xs = [k, k + 8.89, k + 15.24, k + 21.59, k + 39.37, k + 46.99]
    hrail(ry, xs)
    # Filmkondensator på 170 V: lang levetid, og keramiske X7R med høy spenning «synger» (piezo).
    place("Device:C", "C16", "1u 250V film ECQ-E2105KF", xs[1], ry + 3.81, {"1": "+170V", "2": "GND"},
          fp="Capacitor_THT:C_Rect_L19.0mm_W8.0mm_P15.00mm_MKS4", props_at=(xs[1] - 6.35, ry + 15.24), bare=("1",))
    flag("+170V", xs[2], ry)
    shunt("C", "C17", "100n 250V", xs[3], ry, "+170V", "GND", fp=C1206)
    pwr("+170V", xs[5], ry, 90)
    cx = xs[4]
    # Basisdeler hos JLCPCB: 470k + 470k + 100k + 68k = 1108k over R10 = 10k (ca. 72 V over R6/R7)
    chain = [("R6", "470k", "+170V", "HV_FB1", R0805), ("R7", "470k", "HV_FB1", "HV_FB2", R0805),
             ("R8", "100k", "HV_FB2", "HV_FB3", R1206), ("R9", "68k", "HV_FB3", "HV_FB", R0805),
             ("R10", "12k 1%", "HV_FB", "GND", R0805)]
    y = ry
    for i, (ref, val, a, b, fp) in enumerate(chain):
        last = i == len(chain) - 1
        R(ref, val, cx, y + 3.81, a, b, fp=fp, bare=("1",) if last else ("1", "2"))
        y += 7.62
        if not last:
            w((cx, y), (cx, y + 2.54))
            if i < 3:   # HV_FB1–3: faste navn, så nettklassen HV treffer (FBX-noden heter Net-(U4-FBX))
                label(b, cx, y + 1.27, 180)
            y += 2.54
    # 170V FEEDBACK: egen deler fra +170V til nRF AIN1 (P0.03), så firmware kan måle skinna.
    # 3 × 1 MΩ i serie (1206, ca. 57 V hver) over 27 kΩ: 170 V gir 1,52 V. 1 % (basisdeler) gir ca. ±2 V.
    mx = 551.18
    text("170V FEEDBACK (måling)", mx - 10.16, ry - 5.08, 1.5, True)
    seq = [("R12", "1M", "+170V", "HV_MAAL1", R1206), ("R13", "1M", "HV_MAAL1", "HV_MAAL2", R1206),
           ("R14", "1M", "HV_MAAL2", "170V_FEEDBACK", R1206), ("R15", "27k", "170V_FEEDBACK", "GND", R0805)]
    y = ry + 7.62
    for i, (ref, val, a, b, fpr) in enumerate(seq):
        R(ref, val, mx, y + 3.81, a, b, fp=fpr, bare=("2",) if i == 0 else ("1", "2") if i < 3 else ("1",))
        y += 7.62
        if i < 3:
            w((mx, y), (mx, y + 2.54))
            if i < 2:   # HV_MAAL1–2: faste navn for nettklassen HV
                label(b, mx, y + 1.27, 180)
            if i == 2:
                ytap = y + 1.27
            y += 2.54
    w((mx, ytap), (mx + 12.7, ytap))
    junction(mx, ytap)
    shunt("C", "C19", "100n", mx + 12.7, ytap, "170V_FEEDBACK", "GND", fp=C0603)
    w((mx + 12.7, ytap), (mx + 17.78, ytap))
    label("170V_FEEDBACK", mx + 17.78, ytap)
    # FBX tas ut mellom R9 og R10
    fbx = u4["FBX"]
    fb_y = ry + 4 * 10.16 - 1.27            # midt på ledningen R9–R10
    w(fbx, (388.62, fbx[1]), (388.62, 93.98), (cx - 5.08, 93.98), (cx - 5.08, fb_y), (cx, fb_y))
    junction(cx, fb_y)
    # Justering: PWM fra nRF (P0.28) gjennom to RC-ledd (R37/C18 og R43/C29, 10k og 1 µF) og R11 (56k)
    # inn i FBX. Høy Vc løfter FBX og senker 170 V. Filtermotstandene ligger i serie, så Ri er 76k
    # effektivt. R38 (100k) parallelt med R10 gir 10,7k under FBX.
    shunt("R", "R38", "100k 1%", cx + 12.7, fb_y, "HV_FB", "GND")
    r11 = R("R11", "56k 1%", cx + 25.4, fb_y, "HV_FB", "HV_PWM_F", r=90, bare=("1", "2"), fp=R0603,
            props_at=(cx + 22.86, fb_y - 3.81))
    w((cx, fb_y), r11["1"])
    junction(cx + 12.7, fb_y)
    na = cx + 35.56
    w(r11["2"], (na, fb_y))
    shunt("C", "C29", "1u 50V", na, fb_y, "HV_PWM_F", "GND")
    r43 = R("R43", "10k", na + 7.62, fb_y, "HV_PWM_F", "HV_PWM_F2", r=90, bare=("1", "2"),
            props_at=(na + 5.08, fb_y - 3.81))
    w((na, fb_y), r43["1"])
    junction(na, fb_y)
    nb = na + 17.78
    w(r43["2"], (nb, fb_y))
    shunt("C", "C18", "1u 50V", nb, fb_y, "HV_PWM_F2", "GND")
    r37 = R("R37", "10k", nb + 7.62, fb_y, "HV_PWM_F2", "HV_PWM", r=90, bare=("1",), props_at=(nb + 5.08, fb_y - 3.81))
    w((nb, fb_y), r37["1"])
    junction(nb, fb_y)
    ic = u4["INTVCC"]
    w(ic, (ic[0] + 2.54, ic[1]))
    C("C15", "4u7 16V", ic[0] + 2.54, ic[1] + 3.81, "HV_INTVCC", "GND", bare=("1",))
    notes(310, 106,
          "Vout = 1,6 V + 1108k × (1,6 V / 10,7k + (1,6 V − Vc) / 76k), Vc = PWM (P0.28, 16 kHz) filtrert i R37/C18 og R43/C29.",
          "Vc = 0 (pinnen lav) ≈ 190 V (taket), 3,3 V (100 %) ≈ 142 V. Firmware starter på 100 % før HV_EN,",
          "og regulerer mot 170V FEEDBACK (core/src/hv.rs). Kjeden (≈ 1 MΩ) er også bleeder.",
          "R3 = 140 kΩ ≈ 100 kHz (DCM, maks pulsbredde 97,8 %). R5 = 0,1 Ω: grense ca. 1,1 A, trenger 0,73 A.",
          "Mot summing: skjermet spole (SMDRI127) og filmkondensator (ikke keramisk) på 170 V.",
          "C16 og C23 er hullmonterte (loddes for hånd).",
          "Kontrollert mot LT3757-databladet (rev. H). Kompenseringen R4/C14/C13 må prøves ut på benken.")


def mcu():
    frame(10, 160, 198, 318, "5  nRF52840 (Ebyte E73-2G4M08S1CX), programmering og status")
    ux, uy = 86.36, 254.0
    # E73 har ikke P0.27, så SCL er på P0.07. Ingen 32 kHz-krystall: BLE bruker intern RC.
    u5 = place("nixie:E73-2G4M08S1CX", "U6", "E73-2G4M08S1CX", ux, uy,
               {"VDD": "+3V3", "VDDH": "+3V3", "GND": "GND", "VBUS": "+5V", "DCCH": None,
                "D+": "USB_DP", "D-": "USB_DM",
                "SWDIO": "SWDIO", "SWDCLK": "SWDCLK", "P0.02": "VBUS_SENSE", "P0.03": "170V_FEEDBACK",
                "P0.06": "RTC_INT", "P0.08": "LED_STATUS",
                "P0.13": "HV_SCK_3V3", "P0.15": "HV_DIN_3V3", "P0.17": "HV_LE_3V3", "P0.18": "NRESET",
                "P0.20": "HV_BL_3V3", "P0.22": "HV_EN", "P0.24": "PD_ALERT", "P0.26": "I2C_SDA", "P0.28": "HV_PWM",
                "P0.07": "I2C_SCL",
                # v1.1: knappene og utvidelsesheaderen J5
                "P1.10": "BTN_HOUR", "P0.29": "BTN_MIN",
                "P1.11": "EXP_P1.11", "P1.13": "EXP_P1.13", "P0.31": "EXP_P0.31", "P0.30": "EXP_P0.30",
                "P0.05": "EXP_P0.05", "P1.09": "EXP_P1.09"},
               fp="nixie:Ebyte_E73-2G4M08S1CX",
               bare=("VDD", "VDDH", "SWDIO", "SWDCLK", "D+", "D-", "P0.08", "P0.24"))
    # Forsyning og avkobling over modulen
    vdd, vddh = u5["VDD"], u5["VDDH"]
    ry = vdd[1] - 15.24
    w(vdd, (vdd[0], ry))
    w(vddh, (vddh[0], vddh[1] - 2.54), (vdd[0], vddh[1] - 2.54))
    junction(vdd[0], vddh[1] - 2.54)
    hrail(ry, [vdd[0] - 22.86, vdd[0] - 17.78, vdd[0] - 10.16, vdd[0]])
    pwr("+3V3", vdd[0] - 22.86, ry, 90)
    shunt("C", "C20", "10u", vdd[0] - 17.78, ry, "+3V3", "GND")
    shunt("C", "C21", "100n", vdd[0] - 10.16, ry, "+3V3", "GND", fp=C0603)
    # SWD: standard ARM Cortex Debug-header (2 × 5, 1,27 mm), som på Nordics DK-er (J-Link, ST-Link, Pico-probe)
    # ARM-pinnefølge: 1 VTref, 2 SWDIO, 3/5/9 GND, 4 SWCLK, 6 SWO, 7 nøkkel, 8 NC, 10 nRESET.
    sw = u5["SWDIO"]
    jx = sw[0] - 30.48 - 7.62
    j3 = place("Connector_Generic:Conn_02x05_Odd_Even", "J2", "SWD 2x5 1.27mm (ARM)", jx, sw[1] + 5.08,
               {"1": "+3V3", "2": "SWDIO", "3": "GND", "4": "SWDCLK", "5": "GND", "6": None,
                "7": None, "8": None, "9": "GND", "10": "NRESET"},
               fp="Connector_PinHeader_1.27mm:PinHeader_2x05_P1.27mm_Vertical",
               props_at=(jx - 2.54, sw[1] - 8.89), bare=("1", "2", "4", "3", "5", "9", "10"))
    p1 = j3["1"]
    w(p1, (p1[0] - 5.08, p1[1]))
    pwr("+3V3", p1[0] - 5.08, p1[1], 90)
    for p, net in (("2", "SWDIO"), ("4", "SWDCLK")):
        w(j3[p], u5[net])
        label(net, j3[p][0] + 2.54, j3[p][1])
    gx = j3["3"][0] - 2.54
    w(j3["3"], (gx, j3["3"][1]), (gx, j3["9"][1] + 2.54))
    for p in ("5", "9"):
        w(j3[p], (gx, j3[p][1]))
        junction(gx, j3[p][1])
    pwr("GND", gx, j3["9"][1] + 2.54, 270)
    # J3: 1 × 5 2,54 mm for jumperledninger fra P20 på nRF52 DK (PCA10040), i samme rekkefølge
    # som der (VTG, SWDIO, SWDCLK, RESET, GND; SWO hoppes over). GND DETECT på DK-en kobles til GND.
    place("Connector_Generic:Conn_01x05", "J3", "SWD 1x5 2.54mm (nRF52 DK)", 33.02, 182.88,
          {"1": "+3V3", "2": "SWDIO", "3": "SWDCLK", "4": "NRESET", "5": "GND"},
          fp="Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical", props_at=(35.56, 177.8))
    text("J3: jumperledninger til nRF52 DK P20 (VTG, SWD IO, SWD CLK, RESET, GND).", 45.72, 168.91, 1.27)
    text("GND DETECT på DK-en til GND. Kortet må ha egen strøm.", 45.72, 171.45, 1.27)
    # Reset-knapp
    n = j3["10"]
    sx = n[0] + 5.08
    s1 = place("Switch:SW_Push", "SW1", "RESET", sx, n[1] + 12.7, {"1": "NRESET", "2": "GND"}, r=270,
               fp="Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A", props_at=(sx + 2.54, n[1] + 11.43), bare=("1",))
    w(n, (sx, n[1]), s1["1"])
    label("NRESET", sx, n[1])
    # USB fra kontakten, med ESD-vern
    for p, net in (("D-", "USB_DM"), ("D+", "USB_DP")):
        a = u5[p]
        w(a, (a[0] - 12.7, a[1]))
        label(net, a[0] - 12.7, a[1], 180)
    place("Power_Protection:USBLC6-2SC6", "U7", "USBLC6-2SC6", 30.48, u5["D+"][1] + 17.78,
          {"1": "USB_DP", "6": "USB_DP", "3": "USB_DM", "4": "USB_DM", "5": "+5V", "2": "GND"})
    # Status-LED
    p = u5["P0.08"]
    r19 = R("R16", "1k", p[0] + 26.67, p[1], "LED_STATUS", "LED_A", r=90, props_at=(p[0] + 24.13, p[1] + 3.81),
            bare=("1", "2"))
    w(p, r19["1"])
    d3 = place("Device:LED", "D3", "Status", r19["2"][0] + 7.62, p[1], {"2": "LED_A", "1": "GND"}, r=180,
               fp="LED_SMD:LED_0805_2012Metric", props_at=(r19["2"][0] + 5.08, p[1] + 3.81), bare=("1", "2"))
    w(r19["2"], d3["2"])
    w(d3["1"], (d3["1"][0] + 2.54, p[1]))
    pwr("GND", d3["1"][0] + 2.54, p[1], 270)
    # PD_ALERT med pullup
    p = u5["P0.24"]
    w(p, (p[0] + 30.48, p[1]))
    label("PD_ALERT", p[0] + 30.48, p[1])
    R("R17", "10k", p[0] + 20.32, p[1] - 3.81, "+3V3", "PD_ALERT", bare=("2",))
    junction(p[0] + 20.32, p[1])
    # v1.1: knappene for time og minutt (samme som knappekortet i hardware/buttons kobles til J4),
    # og en utvidelsesheader med de ledige GPIO-ene.
    place("Connector_Generic:Conn_01x03", "J4", "Buttons (HOUR GND MIN)", 137.16, 180.34,
          {"1": "BTN_HOUR", "2": "GND", "3": "BTN_MIN"},
          fp="Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical", props_at=(139.7, 175.26))
    for ref, val, net, x in (("SW2", "MIN", "BTN_MIN", 162.56), ("SW3", "HOUR", "BTN_HOUR", 180.34)):
        place("Switch:SW_Push", ref, val, x, 182.88, {"1": net, "2": "GND"}, r=270,
              fp="Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A", props_at=(x + 2.54, 181.61))
    text("J4, SW2, SW3: knapper til GND, interne pull-ups i nRF-en.", 134.62, 196.85, 1.27)
    place("Connector_Generic:Conn_02x05_Odd_Even", "J5", "Expansion 2x5 1.27mm", 170.18, 274.32,
          {"1": "+3V3", "2": "GND", "3": "EXP_P1.11", "4": "EXP_P1.13", "5": "EXP_P0.31", "6": "EXP_P0.30",
           "7": "EXP_P0.05", "8": "EXP_P1.09", "9": "+5V", "10": "GND"},
          fp="Connector_PinHeader_1.27mm:PinHeader_2x05_P1.27mm_Vertical", props_at=(167.64, 264.16))
    notes(100, 300, "Reset: dobbelttrykk = USB DFU (dfu-util).",
          "Nettsida kan også starte DFU, eller oppdatere over BLE.",
          "nRF VBUS tåler maks 5,5 V: 5 V fra LDO-en U3.")


def rtc_etc():
    frame(10, 323, 198, 410, "6  RTC, VBUS-måling og festehull")
    u6 = place("nixie:RV-3032-C7", "U8", "RV-3032-C7", 71.12, 375.92,
               {"SCL": "I2C_SCL", "SDA": "I2C_SDA", "EVI": "GND", "VDD": "+3V3", "VBACKUP": "VBACKUP",
                "VSS": "GND", "~{INT}": "RTC_INT", "CLKOUT": None},
               bare=("SCL", "SDA", "VDD", "VBACKUP", "~{INT}"))
    vdd = u6["VDD"]
    ry = 350.52
    hrail(ry, [25.4, 45.72, 55.88, vdd[0]])
    w(vdd, (vdd[0], ry))
    pwr("+3V3", 25.4, ry, 90)
    # I2C-pullups (felles for STUSB4500 og RTC)
    scl, sda = u6["SCL"], u6["SDA"]
    R("R18", "4k7", 25.4, ry + 3.81, "+3V3", "I2C_SDA", bare=("1", "2"))
    w((25.4, ry + 7.62), (25.4, sda[1]), sda)
    label("I2C_SDA", 30.48, sda[1])
    R("R19", "4k7", 45.72, ry + 3.81, "+3V3", "I2C_SCL", bare=("1", "2"))
    w((45.72, ry + 7.62), (45.72, scl[1]))
    w((35.56, scl[1]), scl)
    junction(45.72, scl[1])
    label("I2C_SCL", 35.56, scl[1])
    shunt("C", "C22", "100n", 55.88, ry, "+3V3", "GND", fp=C0603)
    # Superkondensator som reserve
    vb = u6["VBACKUP"]
    by = vb[1] - 5.08
    hrail(by, [vb[0], vb[0] + 5.08, vb[0] + 10.16])
    w(vb, (vb[0], by))
    flag("VBACKUP", vb[0] + 5.08, by)
    shunt("C", "C23", "0.22F 5.5V", vb[0] + 10.16, by, "VBACKUP", "GND", fp="Capacitor_THT:CP_Radial_D14.0mm_P5.00mm")
    it = u6["~{INT}"]
    w(it, (it[0] + 20.32, it[1]))
    label("RTC_INT", it[0] + 20.32, it[1])
    R("R20", "10k", it[0] + 10.16, it[1] - 3.81, "+3V3", "RTC_INT", bare=("2",))
    junction(it[0] + 10.16, it[1])
    notes(15, 396, "RV-3032 (adr. 0x51) på samme I2C-buss som STUSB4500.",
          "Superkondensatoren lades av RV-3032 (ladepumpe 3,0 V, 7 kΩ, settes i firmware).")
    # VBUS-måling: 100k/10k → AIN0 (P0.02)
    x = 139.7
    R("R21", "100k 1%", x, 344.17, "VBUS", "VBUS_SENSE", bare=("2",))
    w((x, 347.98), (x, 350.52))
    R("R22", "10k 1%", x, 354.33, "VBUS_SENSE", "GND", bare=("1",))
    w((x, 349.25), (x + 15.24, 349.25))
    junction(x, 349.25)
    shunt("C", "C24", "100n", x + 10.16, 349.25, "VBUS_SENSE", "GND", fp=C0603)
    junction(x + 10.16, 349.25)
    label("VBUS_SENSE", x + 15.24, 349.25)
    notes(120, 368, "VBUS-måling: 20 V gir 1,82 V på AIN0.")
    # Belagte hull mot GND: aluplaten på toppen jordes via avstandsboltene
    for i in range(4):
        place("Mechanical:MountingHole_Pad", f"H{i + 1}", "M3 GND", 125 + i * 15, 385, {"1": "GND"},
              fp="MountingHole:MountingHole_3.2mm_M3_Pad_Via", props_at=(127 + i * 15, 381))


def drivers():
    frame(203, 165, 585, 368, "7  Nivåskifter 3,3 → 5 V, 6 × TPIC6B595 og 4 × IN-14")
    # --- Nivåskifter (CD40109B, ikke-inverterende): TPIC6B595 har 5 V-logikk med VIH ≥ 0,85 × VCC = 4,25 V
    u7 = place("Logic_LevelTranslator:CD40109BPW", "U9", "CD40109BPW", 251.46, 233.68,
               {"A": "HV_SCK_3V3", "B": "HV_DIN_3V3", "C": "HV_LE_3V3", "D": "HV_BL_3V3",
                "ENABLE_A": "+3V3", "ENABLE_B": "+3V3", "ENABLE_C": "+3V3", "ENABLE_D": "+3V3",
                "V_{CC}": "+3V3", "V_{DD}": "+5V", "V_{SS}": "GND",
                "E": "HV_CLK", "F": "HV_DATA", "G": "HV_LE", "H": "HV_BL"},
               bare=("A", "B", "C", "D", "ENABLE_A", "ENABLE_B", "ENABLE_C", "ENABLE_D", "V_{DD}"))
    for p, x0 in (("A", 205.74), ("B", 205.74), ("C", 205.74), ("D", 223.52)):
        w(u7[p], (x0, u7[p][1]))
    label("HV_SCK_3V3", 205.74, u7["A"][1])
    label("HV_DIN_3V3", 205.74, u7["B"][1])
    label("HV_LE_3V3", 205.74, u7["C"][1])
    label("HV_BL_3V3", 223.52, u7["D"][1])
    # Pulldown på LE (RCK hviler lavt). Pullup på BL: G høy slår av alle utganger mens MCU er i reset.
    R("R23", "100k", 218.44, u7["C"][1] + 3.81, "HV_LE_3V3", "GND", bare=("1",),
      props_at=(210.82, u7["C"][1] + 5.08))
    junction(218.44, u7["C"][1])
    R("R24", "100k", 236.22, u7["D"][1] + 3.81, "HV_BL_3V3", "+3V3", bare=("1",),
      props_at=(228.6, u7["D"][1] + 5.08))
    junction(236.22, u7["D"][1])
    ea, ed = u7["ENABLE_A"], u7["ENABLE_D"]
    ex = ea[0] - 2.54
    w(ea, (ex, ea[1]), (ex, ed[1] + 2.54))
    for p in ("ENABLE_B", "ENABLE_C", "ENABLE_D"):
        w(u7[p], (ex, u7[p][1]))
        junction(ex, u7[p][1])
    pwr("+3V3", ex, ed[1] + 2.54, 270)
    vdd = u7["V_{DD}"]
    w(vdd, (vdd[0], vdd[1] - 5.08))
    pwr("+5V", vdd[0], vdd[1] - 5.08, 90)
    C("C25", "100n", 226.06, 205.74, "+3V3", "GND", fp=C0603)
    C("C26", "100n", 233.68, 205.74, "+5V", "GND", fp=C0603)
    text("ENABLE til VCC-siden (3,3 V).", 205.74, 252)

    # --- 6 × TPIC6B595 i kjede, to kolonner med tre
    refs = sorted(TPIC_MAP)
    for n, ref in enumerate(refs):
        x, y = 304.8 + (n // 3) * 66.04, 198.12 + (n % 3) * 63.5
        nets = {"VCC": "+5V", "GND": "GND", "~{SRCLR}": "+5V", "~{G}": "HV_BL", "RCLK": "HV_LE", "SRCK": "HV_CLK",
                "SER_IN": "HV_DATA" if n == 0 else f"HV_DATA{n + 1}",
                "SER_OUT": f"HV_DATA{n + 2}" if n + 1 < len(refs) else None}
        for d, (t, c) in enumerate(TPIC_MAP[ref]):
            nets[f"DRAIN{d}"] = f"T{t}_{c}"
        place("nixie:TPIC6B595", ref, "TPIC6B595", x, y, nets, fp="Package_SO:SOIC-20W_7.5x12.8mm_P1.27mm")
    # Avkobling 100 nF per brikke, ved VCC-pinnen på kortet
    for n, ref in enumerate(["C27", "C28", "C30", "C31", "C32", "C33"]):
        C(ref, "100n", 215.9 + n * 10.16, 340.36, "+5V", "GND", fp=C0603)
    text("C27, C28, C30–C33: 100 nF ved VCC på U10–U15.", 210.82, 355.6)

    # --- Rør med anodemotstand og katodemotstander for desimalpunktene
    for t in range(1, 5):
        j = (t - 1) % 2
        x, y = 441.96 + j * 66.04, 233.68 + ((t - 1) // 2) * 101.6
        nets = {str(k): f"T{t}_K{k}" for k in range(10)}
        nets.update({"A": f"ANODE{t}", "LDP": f"T{t}_LDP_K", "RDP": f"T{t}_RDP_K"})
        n = place("nixie:IN-14", f"N{t}", "IN-14", x, y, nets, fp="nixie:IN-14",
                  props_at=(x + 5.08, y - 15.24), bare=("A", "LDP", "RDP"))
        a = n["A"]
        # Anodemotstand 14,7 kΩ = 10k + 4k7 i serie (1206-basisdeler hos JLCPCB; 15k finnes bare som utvidet)
        ra = R(f"R{22 + 3 * t}", "10k", a[0], a[1] - 17.78, "+170V", f"ANODE{t}_R", fp=R1206, bare=("2",),
               props_at=(a[0] + 2.54, a[1] - 19.05))
        rb = R(f"R{38 + t}", "4k7", a[0], a[1] - 7.62, f"ANODE{t}_R", f"ANODE{t}", fp=R1206, bare=("1", "2"),
               props_at=(a[0] + 2.54, a[1] - 8.89))
        w(ra["2"], rb["1"])
        label(f"ANODE{t}_R", a[0], a[1] - 12.7)   # fast navn, så nettklassen HV treffer
        w((a[0], a[1] - 3.81), a)
        label(f"ANODE{t}", a[0], a[1] - 1.27)
        # Desimalpunktene er laget for ca. 0,3 mA (sifrene ca. 2,5 mA). Egen
        # katodemotstand hindrer at punktet trekker for mye strøm fra anoden.
        for k, (pin, xo) in enumerate((("LDP", 7.62), ("RDP", 17.78))):
            p = n[pin]
            rr = R(f"R{23 + 3 * t + k}", "82k", p[0] + xo, p[1], f"T{t}_{pin}", f"T{t}_{pin}_K", r=270, fp=R0603,
                   props_at=(p[0] + xo - 2.54, p[1] - 1.27 if k == 0 else p[1] + 3.81), bare=("2",))
            w(p, rr["2"])
    notes(426.72, 261.62,
          "TPIC6B595: åpen drain, 50 V. Slukket katode blir liggende rundt 50 V (utgangens klemme), så",
          "anode–katode blir ca. 120 V, under tennspenningen. Data skiftes inn på stigende SRCK (SPI mode 0),",
          "RCK (LE) kopierer til utgangene, G (BL) høy slukker alt (PWM gir lysstyrke). Tilordning: TPIC_MAP.",
          "Anodemotstand 14,7 kΩ (10k + 4k7) fra 170 V. R26/R27, R29/R30, R32/R33 og R35/R36: katodemotstand for",
          "desimalpunktene (IN-14 DP ≈ 0,3 mA); 82 kΩ ≈ 25 V fall ved 0,3 mA.")


# ---------------------------------------------------------------------------
def main():
    build()
    logo(452, 393, 24)          # til venstre for tittelfeltet
    split_wires()
    lib_syms = [lib_symbol(l) for l in sorted(used_libs)]
    sch = [Sym("kicad_sch"),
           [Sym("version"), 20250114],
           [Sym("generator"), "eeschema"],
           [Sym("generator_version"), "9.0"],
           [Sym("uuid"), ROOT_UUID],
           [Sym("paper"), "A2"],
           [Sym("title_block"),
            [Sym("title"), "Nixie-klokke"],
            [Sym("date"), "2026-11-13"],
            [Sym("rev"), "1.1"],
            [Sym("comment"), 1, "4 × IN-14, 6 × TPIC6B595, nRF52840, STUSB4500 (≥ 12 V), RV-3032"],
            [Sym("comment"), 2, "Generert av hardware/tools/gen_schematic.py – se docs/maskinvare.md"],
            [Sym("comment"), 3, "Verdier merket kandidat/verifiser må sjekkes mot datablad"]],
           [Sym("lib_symbols")] + lib_syms]
    sch += items
    sch.append([Sym("sheet_instances"), [Sym("path"), "/", [Sym("page"), "1"]]])
    sch.append([Sym("embedded_fonts"), Sym("no")])
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(dump(sch) + "\n")
    # Skriptet skriver KiCad 9-formatet; kicad-cli lagrer det i formatet til KiCad-versjonen som er installert
    subprocess.run(["kicad-cli", "sch", "upgrade", OUT], check=True, stdout=subprocess.DEVNULL)
    # Oppgraderingen migrerer nettklasse-mønstrene i .kicad_pro (setter «/» foran alle, så +170V,
    # VBUS osv. havner i Default). Skriv dem på nytt.
    from gen_pcb import write_netclasses
    write_netclasses()

    single = sorted(n for n, p in nets_seen.items() if len(p) == 1)
    print(f"Skrev {OUT}: {len(refs)} komponenter, {len(nets_seen)} nett")
    if single:
        print("Nett med bare én tilkobling:", ", ".join(f"{n} ({nets_seen[n][0]})" for n in single))


if __name__ == "__main__":
    main()

