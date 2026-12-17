#!/usr/bin/env python3
"""Generates old_board_2017/kicad/nixie-2017.kicad_sch: the 2017 board, reconstructed from photos.

Every signal is drawn as a wire; only supplies use power symbols (+12V, +5V, +3V3, GND, +170V).
Run with the KiCad 10 python, then check the result:

    kicad-python old_board_2017/kicad/tools/gen_sch.py

The script records the intended net of every pin, exports KiCad's own netlist from the finished
schematic and stops with an error if the two differ, so a wire that touches the wrong pin is caught.
Which nets were traced in the photos and which were filled in from the circuit's function is listed
in old_board_2017/kicad/README.md.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(PROJ))
sys.path.insert(0, os.path.join(REPO, "hardware", "tools"))
sys.path.insert(0, HERE)
import gen_schematic as g  # noqa: E402
from gen_schematic import Sym, dump, w, frame, notes, place, rail, junction, find, find1, parse  # noqa: E402
from parts import PARTS  # noqa: E402

NAME = "nixie-2017"
g.OUT = os.path.join(PROJ, NAME + ".kicad_sch")
g.PROJECT = NAME
g.ROOT_UUID = "3e8a3c52-71f4-4c2e-b0f6-5a1d2e4c9b17"
g.POWER["+12V"] = "power:+12V"
LIBFILE = os.path.join(PROJ, "old2017.kicad_sym")
TMP = os.environ.get("TMPDIR", "/tmp")


# --- symbol library ----------------------------------------------------------------------------
def _font():
    return [Sym("effects"), [Sym("font"), [Sym("size"), 1.27, 1.27]]]


def _prop(k, v, x, y, hide=False):
    e = _font()
    if hide:
        e.append([Sym("hide"), Sym("yes")])
    return [Sym("property"), k, v, [Sym("at"), x, y, 0], e]


def _pin(num, name, x, y, ang, kind="passive", hidden=False):
    p = [Sym("pin"), Sym(kind), Sym("line"), [Sym("at"), x, y, ang], [Sym("length"), 2.54]]
    if hidden:
        p.append([Sym("hide"), Sym("yes")])
    return p + [[Sym("name"), name, _font()], [Sym("number"), num, _font()]]


def _symbol(name, ref, value, fp, body, pins, descr):
    return [Sym("symbol"), name, [Sym("pin_names"), [Sym("offset"), 1.016]],
            [Sym("exclude_from_sim"), Sym("no")], [Sym("in_bom"), Sym("yes")], [Sym("on_board"), Sym("yes")],
            _prop("Reference", ref, 0, 22.86), _prop("Value", value, 0, -22.86),
            _prop("Footprint", fp, 0, 0, True), _prop("Datasheet", "", 0, 0, True),
            _prop("Description", descr, 0, 0, True),
            [Sym("symbol"), name + "_0_1"] + body, [Sym("symbol"), name + "_1_1"] + pins,
            [Sym("embedded_fonts"), Sym("no")]]


def _poly(*pts, fill="none"):
    return [Sym("polyline"), [Sym("pts")] + [[Sym("xy"), x, y] for x, y in pts],
            [Sym("stroke"), [Sym("width"), 0.254], [Sym("type"), Sym("default")]], [Sym("fill"), [Sym("type"), Sym(fill)]]]


def _rect(x0, y0, x1, y1):
    return [Sym("rectangle"), [Sym("start"), x0, y0], [Sym("end"), x1, y1],
            [Sym("stroke"), [Sym("width"), 0.254], [Sym("type"), Sym("default")]],
            [Sym("fill"), [Sym("type"), Sym("background")]]]


NODEMCU = {1: "3V3", 2: "GND", 3: "TX", 4: "RX", 5: "D8", 6: "D7", 7: "D6", 8: "D5", 9: "GND", 10: "3V3",
           11: "D4", 12: "D3", 13: "D2", 14: "D1", 15: "D0", 16: "A0", 17: "RSV", 18: "RSV", 19: "SD3",
           20: "SD2", 21: "SD1", 22: "CMD", 23: "SD0", 24: "CLK", 25: "GND", 26: "3V3", 27: "EN", 28: "RST",
           29: "GND", 30: "VIN"}


def write_library():
    """old2017.kicad_sym: the drivers and the tube from the main project, plus the NodeMCU and two
    transistors whose pin numbers match their footprints (HEXDIP-4: 1 S, 2 G, 3 + 4 D; MPSA55: E B C,
    mounted turned round on this board so its pad numbers read C B E)."""
    syms = []
    for name in ("TPIC6B595", "IN-14"):
        syms.append(g._raw("nixie", name))
    pins = []
    for k, n in NODEMCU.items():
        if k <= 15:
            pins.append(_pin(str(k), n, 12.7, 17.78 - 2.54 * (k - 1), 180))
        else:
            pins.append(_pin(str(k), n, -12.7, 17.78 - 2.54 * (30 - k), 0))
    syms.append(_symbol("NodeMCU", "U", "NodeMCU", "old2017:NodeMCU_v2", [_rect(-10.16, 20.32, 10.16, -20.32)],
                        pins, "NodeMCU v2/v3 (ESP8266, ESP-12E/F), 2 × 15 pins"))
    # N-MOSFET: drain up, gate left, source down.
    fet = [_poly((-1.27, 2.54), (-1.27, -2.54)), _poly((-0.508, 2.794), (-0.508, 1.27)),
           _poly((-0.508, 0.762), (-0.508, -0.762)), _poly((-0.508, -1.27), (-0.508, -2.794)),
           _poly((-0.508, 2.032), (2.54, 2.032), (2.54, 2.54)), _poly((-0.508, -2.032), (2.54, -2.032), (2.54, -2.54)),
           _poly((-0.508, 0), (2.54, 0), (2.54, -2.032)), _poly((-0.254, 0), (0.762, 0.508), (0.762, -0.508), (-0.254, 0), fill="outline"),
           _poly((-2.54, 0), (-1.27, 0))]
    syms.append(_symbol("IRFD220", "Q", "IRFD220", "Package_DIP:DIP-4_W7.62mm", fet,
                        [_pin("3", "D", 2.54, 5.08, 270), _pin("4", "D", 2.54, 5.08, 270, hidden=True),
                         _pin("1", "G", -5.08, 0, 0), _pin("2", "S", 2.54, -5.08, 90)],
                        "IRFD220 N-MOSFET, 200 V, HEXDIP-4, pins as wired on the 2017 board (1 G, 2 S, 3/4 D)"))
    # PNP: base left, emitter up, collector down.
    pnp = [_poly((0.635, 1.905), (0.635, -1.905)), _poly((-2.54, 0), (0.635, 0)),
           _poly((0.635, 0.635), (2.54, 2.54)), _poly((0.635, -0.635), (2.54, -2.54)),
           _poly((1.016, 1.016), (1.524, 2.032), (2.032, 1.524), (1.016, 1.016), fill="outline")]
    syms.append(_symbol("MPSA55", "Q", "MPSA55", "Package_TO_SOT_THT:TO-92_Inline", pnp,
                        [_pin("3", "E", 2.54, 5.08, 270), _pin("2", "B", -5.08, 0, 0), _pin("1", "C", 2.54, -5.08, 90)],
                        "MPSA55 PNP, TO-92. Pad numbers of the 2017 board, which has the square pad (1) on GND: "
                        "the transistor goes in turned round, E in pad 3, B in 2, C in pad 1"))
    lib = [Sym("kicad_symbol_lib"), [Sym("version"), 20241209], [Sym("generator"), "nixie-clock"],
           [Sym("generator_version"), "10.0"]] + syms
    with open(LIBFILE, "w", encoding="utf-8") as f:
        f.write(dump(lib) + "\n")
    g._libs["old2017"] = parse(open(LIBFILE, encoding="utf-8").read())


def by_number(lib_id, x, y, r=0, unit=1):
    """Pin end points keyed by pin number only (place() also keys by name, and the IN-14's pin
    names "0"…"9" collide with its pin numbers)."""
    x, y = g.snap(x), g.snap(y)
    out = {}
    for p in g.pins_of(lib_id, unit):
        dx, dy = g.rot(p["x"], p["y"], r)
        out[p["num"]] = (round(x + dx, 2), round(y + dy, 2))
    return out


def fp(ref):
    return PARTS[ref][0]


# --- intended netlist (checked against KiCad's export at the end) --------------------------------
INTENDED = {}


def P(lib_id, ref, value, x, y, nets, **kw):
    for pin, net in nets.items():
        if net is not None:
            INTENDED[(ref, pin)] = net
    kw.setdefault("fp", fp(ref) if ref in PARTS else "")
    return place(lib_id, ref, value, x, y, nets, **kw)


def R(ref, val, x, y, a, b, r=0, bare=()):
    props = (x + 2.54, y - 1.27) if r in (0, 180) else (x - 2.54, y - 3.81)
    return P("Device:R", ref, val, x, y, {"1": a, "2": b}, r=r, bare=bare, props_at=props)


def C(ref, val, x, y, a, b, polar=True, r=0, bare=()):
    lib = "Device:C_Polarized" if polar else "Device:C"
    return P(lib, ref, val, x, y, {"1": a, "2": b}, r=r, bare=bare, props_at=(x + 2.54, y - 1.27))


def jw(*pts):
    """Wire through points with a junction dot on the first point (a tee into a wire or pin)."""
    w(*pts)
    junction(*pts[0])


# --- tubes and drivers --------------------------------------------------------------------------
TUBE_X = {"NX1": 228.6, "NX2": 381.0, "NX3": 533.4, "NX4": 685.8}
TUBE_Y = 110.49
ANODE_R = {"NX1": "R9", "NX2": "R10", "NX3": "R11", "NX4": "R12"}
DP_R = {"NX1": ("R2", "R1"), "NX2": ("R4", "R3"), "NX3": ("R6", "R5"), "NX4": ("R8", "R7")}   # (LDP, RDP)

CHAIN = ["U5", "U6", "U7", "U9", "U8", "U10", "U12"]
PULLUP = {"U5": "R21", "U6": "R22", "U7": "R23", "U9": "R25", "U8": "R24", "U10": "R26", "U12": "R19"}
DECOUP = {"U5": "C5", "U6": "C6", "U7": "C7", "U9": "C9", "U8": "C8", "U10": "C10", "U12": "C14"}
DRV_Y = 330.2
DRV_X0, DRV_DX = 190.5, 78.74
SRCK_Y, RCK_Y = 358.14, 363.22

# Tube pads: 1 A, 2 LDP, 3–11 digits 1–9, 12 digit 0, 13 RDP.
FULL = lambda t: {4: (t, "5"), 5: (t, "4"), 6: (t, "3"), 7: (t, "2"), 14: (t, "13"), 15: (t, "12"),  # noqa: E731
                  16: (t, "11"), 17: (t, "10")}
HALF = lambda t, lo: {(lo + i): (t, str(9 - i)) for i in range(4)}  # noqa: E731  # → digits 7, 6, 5, 4
DRAINS = {
    "U5": FULL("NX1"),
    "U6": {**HALF("NX1", 4), **HALF("NX2", 14)},
    "U7": FULL("NX2"),
    "U9": HALF("NX3", 14),
    "U8": FULL("NX3"),
    "U10": FULL("NX4"),
    "U12": HALF("NX4", 14),           # drains 4–7, as NX2 on U6 (traced in the scans)
}
DRAIN_ROW = {4: -10.16, 5: -7.62, 6: -5.08, 7: -2.54, 14: 0.0, 15: 2.54, 16: 5.08, 17: 7.62}   # screen dy


def cathode_net(tube, pad):
    return f"{tube}_K{pad}"


def tubes():
    """Places the tubes, their anode and dot resistors. Returns, per (tube, pad), the point where
    the wire from the driver ends and the x of the vertical channel that reaches it."""
    ends = {}
    for t, x in TUBE_X.items():
        y = TUBE_Y
        nets = {str(p): cathode_net(t, p) for p in range(2, 13)}
        nets["1"] = f"{t}_A"
        ldp, rdp = DP_R[t]
        nets["2"], nets["13"] = f"{t}_LDP", f"{t}_RDP"
        P("old2017:IN-14", t, "IN-14", x, y, nets, bare=tuple(str(p) for p in range(1, 14)),
          props_at=(x + 7.62, y - 21.59))
        pins = by_number("old2017:IN-14", x, y)
        ra = ANODE_R[t]
        r = R(ra, "22k", x, y - 17.78 - 1.27 - 3.81, "+170V", f"{t}_A", r=0, bare=("2",))
        w(r["2"], pins["1"])
        # Dot resistors to the right of the tube, pin 1 at the tube.
        for pad, ref in (("2", ldp), ("13", rdp)):
            py = pins[pad][1]
            rr = R(ref, "100k", x + 10.16 + 1.27 + 3.81, py, f"{t}_{'LDP' if pad == '2' else 'RDP'}",
                   cathode_net(t, pad), r=90, bare=("1", "2"))
            w(pins[pad], rr["1"])
            ends[(t, pad)] = rr["2"]
        for p in range(3, 13):
            ends[(t, str(p))] = pins[str(p)]
        # Channels: left side lowest row innermost; right side RDP, LDP, digit 9 outwards.
        left = sorted((p for p in ("3", "4", "5", "6", "7", "8", "9", "10", "12")), key=lambda q: -pins[q][1])
        for j, p in enumerate(left):
            ends[(t, p)] = (ends[(t, p)], round(x - 10.16 - 1.27 - 2.54 * j, 2))
        for j, p in enumerate(("13", "2", "11")):
            e = ends[(t, p)]
            ends[(t, p)] = (e, round(x + 10.16 + 8.89 + 2.54 * (j + 1), 2))
    return ends


def drivers(tube_ends):
    """Places the TPIC6B595 chain and wires every drain to its tube pin through a lane."""
    conns = []      # (x_channel_driver, drain point, x_channel_tube, tube point)
    serial_out = None
    srck_pts, rck_pts = [], []
    for k, u in enumerate(CHAIN):
        x, y = round(DRV_X0 + DRV_DX * k, 2), DRV_Y
        nets = {"2": "+5V", "9": "GND", "10": "GND", "11": "GND", "19": "GND",
                "3": f"SER_{u}", "13": "SRCK", "12": "RCK", "8": f"SRCLR_{u}"}
        drains = DRAINS[u]
        for pin in DRAIN_ROW:
            if pin in drains:
                t, pad = drains[pin]
                nets[str(pin)] = cathode_net(t, pad)
            else:
                nets[str(pin)] = None
        nxt = CHAIN[k + 1] if k + 1 < len(CHAIN) else None
        nets["18"] = f"SER_{nxt}" if nxt else None
        bare = ("3", "13", "12", "8", "18") + tuple(str(p) for p in drains)
        pins = P("old2017:TPIC6B595", u, "TPIC6B595", x, y, nets, bare=bare, props_at=(x + 2.54, y + 21.59))
        # SRCLR pull-up, horizontal, pin 2 at the input.
        pu = R(PULLUP[u], "10k", x - 17.78, y - 2.54, "+5V", f"SRCLR_{u}", r=90, bare=("2",))
        w(pu["2"], pins["8"])
        C(DECOUP[u], "electrolytic", x + 6.35, y - 22.86, "+5V", "GND")
        # Bus taps.
        xs, xr, xm = round(x - 33.02, 2), round(x - 30.48, 2), round(x - 35.56, 2)
        w(pins["13"], (xs, pins["13"][1]), (xs, SRCK_Y))
        w(pins["12"], (xr, pins["12"][1]), (xr, RCK_Y))
        srck_pts.append((xs, SRCK_Y))
        rck_pts.append((xr, RCK_Y))
        if serial_out is not None:
            w(serial_out, (xm, serial_out[1]), (xm, pins["3"][1]), pins["3"])
        else:
            first_ser_in = (pins["3"], xm)
        serial_out = pins["18"] if nxt else None
        # Drains: top row innermost channel.
        for i, pin in enumerate(sorted(drains, key=lambda p: DRAIN_ROW[p])):
            t, pad = drains[pin]
            tp, xq = tube_ends[(t, pad)]
            conns.append((round(x + 12.7 + 2.54 * (i + 1), 2), pins[str(pin)], xq, tp))
    # Lanes: interval colouring so lanes that share a y never overlap in x.
    lanes = []      # list of lists of (lo, hi)
    for xc, dp, xq, tp in sorted(conns, key=lambda c: min(c[0], c[2])):
        lo, hi = min(xc, xq) - 1.27, max(xc, xq) + 1.27
        for i, used in enumerate(lanes):
            if all(hi < a or lo > b for a, b in used):
                used.append((lo, hi))
                break
        else:
            i = len(lanes)
            lanes.append([(lo, hi)])
        yl = round(294.64 - 2.54 * i, 2)
        if yl < TUBE_Y + 25:
            raise SystemExit("out of lanes")
        w(dp, (xc, dp[1]), (xc, yl), (xq, yl), (xq, tp[1]), tp)
    xs_all = [c[0] for c in conns] + [c[2] for c in conns]
    if len(xs_all) != len(set(xs_all)):
        raise SystemExit("two channels share an x")
    return srck_pts, rck_pts, first_ser_in


# --- NodeMCU, level shifter, buttons ---------------------------------------------------------------
def controller(srck_pts, rck_pts, first_ser_in):
    mx, my = 76.2, 330.2
    nets = {str(k): None for k in NODEMCU}
    for k, n in NODEMCU.items():
        if n == "GND":
            nets[str(k)] = "GND"
        elif n == "3V3":
            nets[str(k)] = "+3V3"
    nets.update({"30": "+5V", "5": "D8", "6": "D7", "7": "D6", "15": "BTN_HOUR", "11": "BTN_MIN", "14": "SCL", "13": "SDA"})
    u1 = P("old2017:NodeMCU", "U1", "NodeMCU", mx, my, nets, bare=("5", "6", "7", "15", "11", "14", "13"),
           props_at=(mx - 7.62, my - 24.13))
    # 74HCT04-type hex inverter U13: D8 → 13/12 (SRCK), D7 → 11/10 (RCK), D6 → 9/8 (SER).
    hx = 119.38
    gates = [("6", "13", "12", "D8", "SRCK", 287.02, 96.52),
             ("5", "11", "10", "D7", "RCK", 297.18, 99.06),
             ("4", "9", "8", "D6", f"SER_{CHAIN[0]}", 307.34, 101.6)]
    outs = {}
    for unit, a, yout, src, dst, gy, cx in gates:
        pins = P("74xx:74HC04", "U13", "74HCT04", hx, gy, {a: src, yout: dst}, unit=int(unit), bare=(a, yout),
                 props_at=(hx - 2.54, gy - 5.08))
        s = u1[{"D8": "5", "D7": "6", "D6": "7"}[src]]
        w(s, (cx, s[1]), (cx, pins[a][1]), pins[a])
        outs[dst] = pins[yout]
    for unit, a, yout, gy in (("1", "1", "2", 266.7), ("2", "3", "4", 276.86), ("3", "5", "6", 287.02)):
        P("74xx:74HC04", "U13", "74HCT04", 30.48, gy, {a: "+5V", yout: None}, unit=int(unit),
          props_at=(27.94, gy - 5.08))
    P("74xx:74HC04", "U13", "74HCT04", 55.88, 276.86, {"7": "GND", "14": "+5V"}, unit=7, props_at=(58.42, 271.78))
    # SRCK and RCK buses along the bottom of the chain.
    o = outs["SRCK"]
    w(o, (139.7, o[1]), (139.7, SRCK_Y))
    rail([(139.7, SRCK_Y)] + srck_pts)
    o = outs["RCK"]
    w(o, (137.16, o[1]), (137.16, RCK_Y))
    rail([(137.16, RCK_Y)] + rck_pts)
    o = outs[f"SER_{CHAIN[0]}"]
    si, xm = first_ser_in
    w(o, (xm, o[1]), (xm, si[1]), si)
    # U2: DS3231 RTC module (ZS-042), its 32K pin not fitted. U2 and U3 are numbered from the
    # square pad. Traced: 1 GND, 2 VCC = +3V3, 3 SDA = D2, 4 SCL = D1, 5 SQW = D0 (shared with the
    # HOUR button; the module's pull-up on SQW is the only pull-up D0 has).
    rtc = P("Connector:Conn_01x05_Pin", "U2", "DS3231 module (ZS-042)", 127.0, u1["13"][1],
            {"1": "GND", "2": "+3V3", "3": "SDA", "4": "SCL", "5": "BTN_HOUR"}, r=180,
            bare=("1", "3", "4", "5"), props_at=(129.54, u1["13"][1] - 12.7))
    gx = rtc["1"][0] - 7.62   # longer stub, so GND and the +3V3 on pin 2 do not overlap
    w(rtc["1"], (gx, rtc["1"][1]))
    g.pwr("GND", gx, rtc["1"][1], 180)
    w(u1["13"], rtc["3"])
    x0 = u1["15"][0] + 2.54
    x1 = u1["11"][0] + 5.08
    xm = rtc["4"][0] - 10.16
    xq = x1 + 10.16
    assert xm > xq + 2.54, (xm, xq)
    w(u1["14"], (xm, u1["14"][1]), (xm, rtc["4"][1]), rtc["4"])
    # U3: header to the two set buttons (off the board). Measured: 5 = minutes (D4, U1-11); traced:
    # 4 = hours (D0, U1-15, shared with SQW),
    # 3 = GND (a press pulls the line to GND), 2 has a track to +3V3.
    btn = P("Connector:Conn_01x06_Pin", "U3", "Buttons (MIN, HOUR)", 127.0, u1["15"][1] + 15.24,
            {"1": None, "2": "+3V3", "3": "GND", "4": "BTN_HOUR", "5": "BTN_MIN", "6": None}, r=180,
            bare=("2", "4", "5"), props_at=(129.54, u1["15"][1] + 2.54))
    px = btn["2"][0] - 7.62   # longer stub, so +3V3 and the GND on pin 3 do not overlap
    w(btn["2"], (px, btn["2"][1]))
    g.pwr("+3V3", px, btn["2"][1], 180)
    w(u1["15"], (x0, u1["15"][1]), (x0, btn["4"][1]), btn["4"])
    # SQW joins D0 to the right of U1, clear of the power symbols on U1's 3V3 and GND pins.
    jw((x0, u1["15"][1]), (xq, u1["15"][1]), (xq, rtc["5"][1]), rtc["5"])
    w(u1["11"], (x1, u1["11"][1]), (x1, btn["5"][1]), btn["5"])

# --- supplies -----------------------------------------------------------------------------------
def supplies():
    y = 198.12
    con = P("Connector:Conn_01x03_Pin", "CON1", "12 V in", 30.48, y + 2.54, {"1": "+12V", "2": "GND", "3": "GND"},
            bare=("1",), props_at=(22.86, y - 5.08))
    reg = P("Regulator_Linear:L7805", "U4", "7805", 93.98, y, {"1": "+12V", "2": "GND", "3": "+5V"},
            bare=("1", "3"), props_at=(90.17, y - 6.35))
    caps12 = [("C11", 45.72), ("C4", 55.88), ("C15", 66.04), ("C1", 76.2)]
    pts = [con["1"], reg["1"]]
    for ref, cx in caps12:
        c = C(ref, {"C4": "220u 35V", "C1": "?"}.get(ref, "electrolytic"), cx, y + 3.81, "+12V", "GND", bare=("1",))
        pts.append((cx, y))
    pts.append((81.28, y))
    rail(pts)
    g.pwr("+12V", 81.28, y, 90)
    c12 = C("C12", "electrolytic", 106.68, y + 3.81, "+5V", "GND", bare=("1",))
    rail([reg["3"], (106.68, y), (111.76, y)])
    g.pwr("+5V", 111.76, y, 90)
    caps = {}
    for i, (ref, net) in enumerate((("C13", "+5V"), ("C16", "+3V3"), ("C17", "+3V3"))):
        caps[ref] = C(ref, "electrolytic", 127.0 + 10.16 * i, y + 3.81, net, "GND")
    # ERC: the supplies come from a connector and regulators that KiCad does not see as drivers.
    g.flag("+12V", 81.28, y)
    g.flag("+3V3", *caps["C16"]["1"])
    g.flag("GND", *caps["C16"]["2"])


# --- 170 V boost (MC34063 + IRFD220) ------------------------------------------------------------
def boost():
    u = P("Regulator_Switching:MC34063AP", "U11", "MC34063", 101.6, 127.0,
          {"1": "ISENSE", "2": "DRV", "3": "CT", "4": "GND", "5": "FB", "6": "ISENSE", "7": "ISENSE", "8": "ISENSE"},
          bare=("1", "2", "3", "5", "6", "7", "8"), props_at=(93.98, 114.3))
    top, node = 101.6, 116.84
    # Current sense: R13 ∥ R14 from +12 V to the node.
    for ref, rx in (("R13", 76.2), ("R14", 81.28)):
        r = R(ref, "1R2", rx, 109.22, "+12V", "ISENSE", bare=("1", "2"))
        w(r["2"], (rx, node))
        w(r["1"], (rx, top))
    rail([(68.58, top), (76.2, top), (81.28, top)])
    g.flag("ISENSE", 91.44, node)
    g.pwr("+12V", 68.58, top, 90)
    lx = 144.78
    rail([(76.2, node), (81.28, node), (91.44, node), (114.3, node), (lx, node)])
    w(u["6"], (91.44, node))
    for pn in ("7", "8", "1"):
        w(u[pn], (114.3, u[pn][1]))
    rail([(114.3, node), (114.3, u["7"][1]), (114.3, u["8"][1]), (114.3, u["1"][1])])
    # Inductor, MOSFET, output diode.
    l1 = P("Device:L", "L1", "220u", lx, 120.65, {"1": "ISENSE", "2": "SW"}, bare=("1", "2"), props_at=(lx + 2.54, 119.38))
    w((lx, node), l1["1"])
    q1 = P("old2017:IRFD220", "Q1", "IRFD220", 142.24, 134.62, {"3": "SW", "4": "SW", "1": "GATE", "2": "GND"},
           bare=("3", "4", "1"), props_at=(147.32, 137.16))
    w(l1["2"], q1["3"])
    d1 = P("Device:D", "D1", "MUR160", 152.4, 129.54, {"1": "+170V", "2": "SW"}, r=180, bare=("1", "2"),
           props_at=(149.86, 124.46))
    jw(q1["3"], d1["2"])
    # Gate drive: SwE → D2 → gate; Q2 (PNP) empties the gate; R15 pulls SwE down. The board has
    # Q2's square pad (1) on GND, so the MPSA55 (1 E, 2 B, 3 C) goes in turned round: E in pad 3.
    drv = 116.84
    w(u["2"], (drv, u["2"][1]))
    d2 = P("Device:D", "D2", "1N914", 121.92, u["2"][1], {"1": "GATE", "2": "DRV"}, r=180, bare=("1", "2"),
           props_at=(119.38, 127.0))
    w((drv, u["2"][1]), d2["2"])
    q2 = P("old2017:MPSA55", "Q2", "MPSA55", 124.46, 142.24, {"3": "GATE", "2": "DRV", "1": "GND"}, bare=("3", "2"),
           props_at=(127.0, 149.86))
    r15 = R("R15", "1k", drv, 151.13, "DRV", "GND", bare=("1",))
    w((drv, 142.24), q2["2"])
    rail([(drv, u["2"][1]), (drv, 142.24), (drv, r15["1"][1])])
    junction(drv, u["2"][1])
    gx = 130.81
    w(d2["1"], (gx, d2["1"][1]))
    w(q2["E"], (gx, q2["E"][1]))
    w((gx, q1["1"][1]), q1["1"])
    rail([(gx, d2["1"][1]), (gx, q1["1"][1]), (gx, q2["E"][1])])
    # Timing capacitor (680 pF disc).
    c2 = C("C2", "680p 2kV", 86.36, 135.89, "CT", "GND", polar=False, bare=("1",))
    w(u["3"], c2["1"])
    # Output: D1 → +170 V and the divider R16 / (R17 ∥ (R18 + RV1)). C3 (10 nF 2 kV) sits from the
    # divider tap to GND: the scans show a track from U11 pin 5 to it.
    hv = d1["1"][1]
    r16 = R("R16", "473k", 170.18, 135.89, "+170V", "FB", bare=("1", "2"))
    rail([d1["1"], (170.18, hv), (182.88, hv)])
    w(r16["1"], (170.18, hv))
    g.pwr("+170V", 182.88, hv, 90)
    g.flag("+170V", 182.88, hv)
    fbn = (170.18, 142.24)
    w(r16["2"], fbn)
    r17 = R("R17", "13.7k", 170.18, 148.59, "FB", "GND", bare=("1",))
    w(fbn, r17["1"])
    c3 = C("C3", "10n 2kV", 160.02, 148.59, "FB", "GND", polar=False, bare=("1",))
    jw((166.37, fbn[1]), (160.02, fbn[1]), c3["1"])
    r18 = R("R18", "4k", 177.8, 148.59, "FB", "RVA", bare=("1", "2"))
    w(fbn, (177.8, 142.24), r18["1"])
    # RV1 as wired on the board: its wiper and one end both go to the GND pour, so it works as a
    # variable resistor from R18 to GND.
    rv = P("Device:R_Potentiometer_Trim", "RV1", "20k", 177.8, 158.75, {"1": "RVA", "2": "GND", "3": "GND"},
           bare=("1",), props_at=(181.61, 165.1))
    w(r18["2"], rv["1"])
    # FB back to pin 5 under the gate drive.
    w(u["5"], (114.3, u["5"][1]), (114.3, 162.56), (166.37, 162.56), (166.37, fbn[1]), fbn)
    junction(*fbn)


def build():
    frame(10, 15, 830, 580, "Nixie clock, 2017 board (reconstructed from photos)")
    ends = tubes()
    srck, rck, first = drivers(ends)
    controller(srck, rck, first)
    supplies()
    boost()
    notes(200, 420,
          "Reconstructed from photos of a bare board (2026-12-15). Part positions match the board;",
          "nets marked as assumed in README.md were filled in from the circuit's function.",
          "Tubes: pad 1 anode, 2 left dot, 3-11 digits 1-9, 12 digit 0, 13 right dot.",
          "Driver chain: U5 > U6 > U7 > U9 > U8 > U10 > U12 (SER OUT to SER IN).",
          "G of every TPIC6B595 is tied to GND: the outputs are always enabled.",
          "U13 inverts: firmware must send data, clock and latch inverted (also with U13 bridged and the perfboard adapter).",
          "U2 is the DS3231 module (SCL D1, SDA D2). U3 is the header to the two set buttons (MIN on D4, HOUR on D0, press = GND). SQW shares D0.")


def kicad_netlist():
    path = os.path.join(TMP, NAME + ".net")
    subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "-o", path, g.OUT],
                   check=True, capture_output=True)
    n = parse(open(path, encoding="utf-8").read())
    groups = []
    for net in find(find1(n, "nets"), "net"):
        nodes = frozenset((find1(nd, "ref")[1], find1(nd, "pin")[1]) for nd in find(net, "node"))
        groups.append((find1(net, "name")[1], nodes))
    return groups


def check():
    want = {}
    for key, net in INTENDED.items():
        want.setdefault(net, set()).add(key)
    want = {frozenset(v) for v in want.values()}
    got = kicad_netlist()
    gotsets = {nodes for name, nodes in got if len(nodes) > 1 or not name.startswith("unconnected")}
    single_want = {s for s in want if len(s) == 1}
    gotsets = {s for s in gotsets if len(s) > 1} | {s for s in gotsets if s in single_want}
    want_multi = {s for s in want if len(s) > 1}
    bad = False
    for s in sorted(want_multi - gotsets, key=lambda s: sorted(s)):
        print("MISSING/SPLIT:", sorted(s))
        bad = True
    for s in sorted({x for x in gotsets if len(x) > 1} - want_multi, key=lambda s: sorted(s)):
        print("UNEXPECTED:", sorted(s))
        bad = True
    if bad:
        raise SystemExit("netlist check failed")
    print(f"Netlist check: {len(want_multi)} nets match")


def main():
    write_library()
    build()
    g.split_wires()
    lib_syms = [g.lib_symbol(lid) for lid in sorted(g.used_libs)]
    sch = [Sym("kicad_sch"), [Sym("version"), 20250114], [Sym("generator"), "eeschema"],
           [Sym("generator_version"), "9.0"], [Sym("uuid"), g.ROOT_UUID], [Sym("paper"), "A1"],
           [Sym("title_block"), [Sym("title"), "Nixie clock, 2017 board (reconstructed)"],
            [Sym("date"), "2026-12-15"], [Sym("rev"), "2017"],
            [Sym("comment"), 1, "Reconstructed from photos of the bare board; see README.md for what is traced"],
            [Sym("comment"), 2, "Generated by old_board_2017/kicad/tools/gen_sch.py"]],
           [Sym("lib_symbols")] + lib_syms]
    sch += g.items
    sch.append([Sym("sheet_instances"), [Sym("path"), "/", [Sym("page"), "1"]]])
    sch.append([Sym("embedded_fonts"), Sym("no")])
    with open(g.OUT, "w", encoding="utf-8") as f:
        f.write(dump(sch) + "\n")
    subprocess.run(["kicad-cli", "sch", "upgrade", g.OUT], check=True, stdout=subprocess.DEVNULL)
    print(f"Wrote {g.OUT}: {len(g.refs)} symbols")
    check()


if __name__ == "__main__":
    main()
