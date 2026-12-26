"""Generates the two small boards for the HOUR/MIN buttons on the nRF clock board.

  kicad-python hardware/buttons/tools/gen_buttons.py

* e73-breakout: sits on top of the E73 module. Two 1.27 mm single-row headers soldered pointing
  down land on the module's castellated pads, 1-10 along one edge and the outer pads 11-25 along the
  next. On top, J3 (1x3 2.54 mm) carries the buttons, 1 HOUR (pad 2, P1.10), 2 GND (pad 5),
  3 MIN (pad 8, P0.29), and J4 (2x4 2.54 mm) the spare GPIO, 3V3 and GND.
* button-board: two Omron B3F-40xx (12 mm) through-hole switches 24 mm apart, with slotted holes so
  each switch can slide about +-1 mm along the row, a 1x3 header standing as a column on the back at
  the right end (same pin order), four M3 corner holes 55 mm apart and a GND pour on the top.
* buttons-panel: the two side by side with a V-cut between them, to order as one board.

Coordinates: the breakout's origin is the module centre, (75, 74) on the clock board.
The button board's origin is its centre.
"""
import json
import math
import os
import shutil
import subprocess
import zipfile
import sys

import pcbnew

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
from logo import logo_polygons   # noqa: E402  (the bird logo, hardware/logo/tarnseiler.svg)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FP = os.environ.get("KICAD10_FOOTPRINT_DIR",
                    os.path.expanduser("~/.local/share/kicad10/squashfs-root/usr/share/kicad/footprints"))


def mm(v):
    return pcbnew.FromMM(v)


def pt(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def new_board():
    b = pcbnew.BOARD()
    b.SetCopperLayerCount(2)
    ds = b.GetDesignSettings()
    ds.SetBoardThickness(mm(1.6))
    ds.m_CopperEdgeClearance = mm(0.3)   # JLCPCB: 0.3 mm
    return b


def nets(b, names):
    out = {}
    for n in names:
        ni = pcbnew.NETINFO_ITEM(b, n)
        b.Add(ni)
        out[n] = ni
    return out


def outline(b, x0, y0, x1, y1, r=1.0):
    """Rectangle with rounded corners on Edge.Cuts."""
    def seg(a, c):
        s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(pt(*a)); s.SetEnd(pt(*c)); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1)); b.Add(s)

    def arc(c, start, mid, end):
        s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_ARC)
        s.SetArcGeometry(pt(*start), pt(*mid), pt(*end)); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1)); b.Add(s)
    k = r * (1 - 0.70710678)
    seg((x0 + r, y0), (x1 - r, y0)); seg((x1, y0 + r), (x1, y1 - r))
    seg((x1 - r, y1), (x0 + r, y1)); seg((x0, y1 - r), (x0, y0 + r))
    arc(None, (x1 - r, y0), (x1 - k, y0 + k), (x1, y0 + r))
    arc(None, (x1, y1 - r), (x1 - k, y1 - k), (x1 - r, y1))
    arc(None, (x0 + r, y1), (x0 + k, y1 - k), (x0, y1 - r))
    arc(None, (x0, y0 + r), (x0 + k, y0 + k), (x0 + r, y0))


def text(b, s, x, y, layer=pcbnew.F_SilkS, h=0.8, mirror=False):
    t = pcbnew.PCB_TEXT(b)
    t.SetText(s); t.SetPosition(pt(x, y)); t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(h), mm(h))); t.SetTextThickness(mm(h * 0.15))
    t.SetMirrored(mirror)
    b.Add(t)


def silk(b, points, dashed=False):
    if dashed:   # drawn as short segments: the stroke style is not reachable from Python here
        (ax, ay), (cx, cy) = points
        n = 12
        for i in range(0, n, 2):
            silk(b, [(ax + (cx - ax) * i / n, ay + (cy - ay) * i / n),
                     (ax + (cx - ax) * (i + 1) / n, ay + (cy - ay) * (i + 1) / n)])
        return
    for a, c in zip(points, points[1:]):
        g = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_SEGMENT)
        g.SetStart(pt(*a)); g.SetEnd(pt(*c)); g.SetLayer(pcbnew.F_SilkS); g.SetWidth(mm(0.15))
        b.Add(g)


def track(b, net, points, layer=pcbnew.F_Cu, w=0.4, r=1.0):
    """Track through `points`, every bend rounded with an arc of radius up to r (less where the
    segments are short: each bend may use at most half of the segment on either side)."""
    def seg(a, c):
        if math.dist(a, c) < 1e-6:
            return
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(pt(*a)); t.SetEnd(pt(*c)); t.SetWidth(mm(w)); t.SetLayer(layer); t.SetNet(net)
        b.Add(t)
    cur = points[0]
    for i in range(1, len(points) - 1):
        p0, p1, p2 = points[i - 1], points[i], points[i + 1]
        l1, l2 = math.dist(p0, p1), math.dist(p1, p2)
        u = ((p1[0] - p0[0]) / l1, (p1[1] - p0[1]) / l1)
        v = ((p2[0] - p1[0]) / l2, (p2[1] - p1[1]) / l2)
        turn = math.acos(max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1])))
        if turn < 1e-3:
            continue
        t = min(r * math.tan(turn / 2), l1 / 2, l2 / 2)
        rr = t / math.tan(turn / 2)
        a = (p1[0] - u[0] * t, p1[1] - u[1] * t)
        c = (p1[0] + v[0] * t, p1[1] + v[1] * t)
        side = 1 if u[0] * v[1] - u[1] * v[0] > 0 else -1          # which way it turns
        n = (-u[1] * side, u[0] * side)
        ctr = (a[0] + n[0] * rr, a[1] + n[1] * rr)
        bis = (p1[0] - ctr[0], p1[1] - ctr[1]); lb = math.hypot(*bis)
        mid = (ctr[0] + bis[0] / lb * rr, ctr[1] + bis[1] / lb * rr)
        seg(cur, a)
        arc = pcbnew.PCB_ARC(b)
        arc.SetStart(pt(*a)); arc.SetMid(pt(*mid)); arc.SetEnd(pt(*c))
        arc.SetWidth(mm(w)); arc.SetLayer(layer); arc.SetNet(net)
        b.Add(arc)
        cur = c
    seg(cur, points[-1])


def footprint(b, lib, name, ref, x, y, rot=0, back=False, value=None):
    f = pcbnew.FootprintLoad(os.path.join(FP, lib + ".pretty"), name)
    f.SetReference(ref)
    if value:
        f.SetValue(value)
    f.SetPosition(pt(x, y))
    if rot:
        f.SetOrientationDegrees(rot)
    b.Add(f)
    if back:
        f.Flip(f.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
    f.Reference().SetVisible(False)
    f.Value().SetVisible(False)
    return f


def pads(f, number):
    return sorted((p for p in f.Pads() if p.GetNumber() == number), key=lambda p: p.GetPosition().x)


BTN_PINS = {"1": "HOUR", "2": "GND", "3": "MIN"}   # GND in the middle: a cable turned round only
                                                   # swaps the two buttons


def header3(b, n, ref, x1, y, back=False, column=False):
    """1x3 2.54 mm button header with pin 1 at (x1, y): pins 2-3 towards +x, or with column=True
    downwards (+y)."""
    for rot in ((90, -90) if not column else (0, 180)):
        f = footprint(b, "Connector_PinHeader_2.54mm", "PinHeader_1x03_P2.54mm_Vertical", ref, 0, 0,
                      rot=rot, back=back, value="1 HOUR  2 GND  3 MIN")
        p1 = [p for p in f.Pads() if p.GetNumber() == "1"][0]
        p4 = [p for p in f.Pads() if p.GetNumber() == "3"][0]
        if (p4.GetPosition().y > p1.GetPosition().y) if column else (p4.GetPosition().x > p1.GetPosition().x):
            break
        b.Remove(f)
    f.SetPosition(pt(x1 - pcbnew.ToMM(p1.GetPosition().x), y - pcbnew.ToMM(p1.GetPosition().y)))
    for p in f.Pads():
        p.SetNet(n[BTN_PINS[p.GetNumber()]])
    # The housing sits tight against its neighbours (other headers, the switch peg slots); keep
    # the library outline and courtyard only as drawings, and mark pin 1 with its own text.
    for g in f.GraphicalItems():
        if g.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
            g.SetLayer(pcbnew.Dwgs_User)
        elif g.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            g.SetLayer(pcbnew.F_Fab if g.GetLayer() == pcbnew.F_SilkS else pcbnew.B_Fab)
    return f


def logo(b, x0, y0, d, layer=pcbnew.F_SilkS):
    """The bird logo as filled silkscreen polygons, outer diameter d, centred on (x0, y0)."""
    sign = -1 if layer == pcbnew.B_SilkS else 1
    for poly in logo_polygons(d):
        ps = pcbnew.SHAPE_POLY_SET(); ps.NewOutline()
        for x, y in poly:
            ps.Append(mm(x0 + sign * x), mm(y0 + y))
        sh = pcbnew.PCB_SHAPE(b)
        sh.SetShape(pcbnew.SHAPE_T_POLY); sh.SetPolyShape(ps)
        sh.SetFilled(True); sh.SetWidth(0); sh.SetLayer(layer)
        b.Add(sh)


def ground_plane(b, net, x0, y0, x1, y1):
    """GND pour on the top layer over the board, filled, 0.3 mm from other copper."""
    zones = []
    for layer in (pcbnew.F_Cu,):
        z = pcbnew.ZONE(b)
        z.SetLayer(layer); z.SetNet(net)
        z.SetLocalClearance(mm(0.3)); z.SetMinThickness(mm(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(mm(0.4)); z.SetThermalReliefSpokeWidth(mm(0.5))
        ol = z.Outline(); ol.NewOutline()
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            ol.Append(mm(x), mm(y))
        b.Add(z); zones.append(z)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())


def via(b, net, x, y):
    v = pcbnew.PCB_VIA(b)
    v.SetPosition(pt(x, y)); v.SetWidth(mm(0.6)); v.SetDrill(mm(0.3)); v.SetNet(net)
    b.Add(v)


def save(b, name):
    path = os.path.join(HERE, name + ".kicad_pcb")
    pcbnew.SaveBoard(path, b)
    # The rules live in the project file: JLCPCB's 0.3 mm copper-to-edge instead of KiCad's 0.5 mm.
    pro = {"board": {"design_settings": {"rules": {"min_copper_edge_clearance": 0.3}}},
           "meta": {"filename": name + ".kicad_pro", "version": 1}}
    with open(os.path.join(HERE, name + ".kicad_pro"), "w") as fh:
        json.dump(pro, fh, indent=2)
    print("wrote", path)


# ----------------------------------------------------------------------------------------------
BB_H = 16.5         # panel height: the breakout's width (without the overhang past the antenna end)
                    # and the button board's height, so the two share a V-cut
# E73 outline relative to the module centre (75, 74 on the clock board), and the end of the antenna.
MOD = (-9.05, -6.55, 9.05, 6.55)
ANT_X = 69.3 - 75.0
# Castellated pads the 1.27 mm headers land on: pins sit just outside the module edge.
ROW_Y = 6.85                                    # pads 1-10 along the bottom edge
ROW_X = 9.35                                    # outer pads 11, 13 ... 25 along the right edge
BOTTOM = {n: -5.03 + 1.27 * (n - 1) for n in range(1, 11)}
RIGHT = {11 + 2 * k: 4.44 - 1.27 * k for k in range(8)}
# Module pad -> net on this board. The rest get a hole (for the header strip) but no copper.
PAD_NET = {2: "HOUR", 5: "GND", 8: "MIN",
           1: "P1.11", 6: "P1.13", 9: "P0.31", 10: "P0.30",
           15: "P0.05", 17: "P1.09", 19: "+3V3", 21: "GND_R"}
# 2x4 header for the spare pins: pin -> net (pin 1 top left, odd pins on the left).
# J4 rows, top to bottom.
R0, R1, R2, R3 = (-5.92 + 2.54 * k for k in range(4))
SPARE = {1: "P1.11", 2: "GND_R", 3: "P1.13", 4: "+3V3", 5: "P0.30", 6: "P1.09", 7: "P0.31", 8: "P0.05"}


def cross(b, x, y, size=0.8):
    """An X in the silkscreen on both sides: no pin here."""
    r = size / 2
    for layer in (pcbnew.F_SilkS, pcbnew.B_SilkS):
        for (ax, ay), (cx, cy) in (((x - r, y - r), (x + r, y + r)), ((x - r, y + r), (x + r, y - r))):
            g = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_SEGMENT)
            g.SetStart(pt(ax, ay)); g.SetEnd(pt(cx, cy)); g.SetLayer(layer); g.SetWidth(mm(0.15))
            b.Add(g)


def row(b, ref, positions, nets_by_index):
    """A 1.27 mm header row soldered pointing down. Only the positions with a net get a hole; the
    others get an X in the silkscreen, and that pin must be pulled out of the strip before soldering
    (without a hole the strip will not go in with it)."""
    f = pcbnew.FOOTPRINT(b)
    f.SetReference(ref)
    f.SetValue("1.27 mm header, pins down")
    b.Add(f)
    for i, (x, y) in enumerate(positions):
        net = nets_by_index.get(i)
        if not net:
            cross(b, x, y)
            continue
        p = pcbnew.PAD(f)
        p.SetNumber(str(i + 1))
        p.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
        p.SetLayerSet(pcbnew.PAD.PTHMask())
        p.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
        p.SetSize(pcbnew.VECTOR2I(mm(1.0), mm(1.0)))
        p.SetDrillSize(pcbnew.VECTOR2I(mm(0.65), mm(0.65)))
        p.SetPosition(pt(x, y))
        f.Add(p)
        p.SetNet(net)
    f.Reference().SetVisible(False)
    f.Value().SetVisible(False)
    return f


def breakout():
    b = new_board()
    names = ["HOUR", "GND", "MIN", "P1.11", "P1.13", "P0.31", "P0.30", "P0.05", "P1.09", "+3V3", "GND_R"]
    n = nets(b, names)

    # 1.27 mm headers soldered pointing down onto the castellated pads.
    row(b, "J1", [(BOTTOM[k], ROW_Y) for k in range(1, 11)],
        {i: n.get(PAD_NET.get(i + 1)) for i in range(10)})
    row(b, "J2", [(ROW_X, RIGHT[11 + 2 * k]) for k in range(8)],
        {k: n.get(PAD_NET.get(11 + 2 * k)) for k in range(8)})

    # Buttons in the middle: 1 HOUR, 2 GND, 3 MIN (same as the button board). The pins sit
    # half-way between pads of J1 so the bottom-layer spares at pads 2, 6 and 8 pass between them;
    # GND lands right above pad 5.
    j3 = header3(b, n, "J3", BOTTOM[3], 4.8)
    # Its plastic clears J4's by 0.56 mm and the tips of the J1 pins by 0.5 mm; the library
    # courtyard (0.5 mm margin) would flag both, so it is kept only as a drawing.
    for g in j3.GraphicalItems():
        if g.GetLayer() == pcbnew.F_CrtYd:
            g.SetLayer(pcbnew.Dwgs_User)
    # The spare pins.
    sp = footprint(b, "Connector_PinHeader_2.54mm", "PinHeader_2x04_P2.54mm_Vertical", "J4", 3.96, R0,
                   value="spare GPIO")
    for p in sp.Pads():
        p.SetNet(n[SPARE[int(p.GetNumber())]])
    for g in sp.GraphicalItems():                   # its outline would cross the labels beside it
        if g.GetLayer() == pcbnew.F_SilkS:
            g.SetLayer(pcbnew.F_Fab)

    w = 0.25
    # Everything on the top layer: the bottom has no copper but the plated holes.
    track(b, n["HOUR"], [(BOTTOM[2], ROW_Y), (BOTTOM[2], 6.2), (BOTTOM[3], 4.8)], w=w)
    track(b, n["GND"], [(BOTTOM[5], ROW_Y), (BOTTOM[5], 4.8)], w=w)
    track(b, n["MIN"], [(BOTTOM[8], ROW_Y), (BOTTOM[8], 6.2), (BOTTOM[7], 4.8)], w=w)
    # Bottom-edge spares up past the button header: P1.11 round its left end, P1.13 between its
    # GND and MIN pins, P0.31 and P0.30 to its right.
    track(b, n["P0.31"], [(BOTTOM[9], ROW_Y), (BOTTOM[9], 6.2), (4.5, 5.57), (4.5, 2.8), (3.96, R3)], w=w)
    track(b, n["P0.30"], [(BOTTOM[10], ROW_Y), (BOTTOM[10], 5.5), (5.23, 4.33), (5.23, R2), (3.96, R2)], w=w)
    track(b, n["P1.13"], [(BOTTOM[6], ROW_Y), (BOTTOM[6], R1), (3.96, R1)], w=w)
    track(b, n["P1.11"], [(BOTTOM[1], ROW_Y), (BOTTOM[1], R0), (3.96, R0)], w=w)
    # Right-edge pads, on the top layer, into the right column of J4.
    track(b, n["P0.05"], [(ROW_X, RIGHT[15]), (6.5, R3)], w=w)
    track(b, n["P1.09"], [(ROW_X, RIGHT[17]), (7.9, RIGHT[17]), (6.5, R2)], w=w)
    track(b, n["+3V3"], [(ROW_X, RIGHT[19]), (7.75, RIGHT[19]), (7.75, R1), (6.5, R1)], w=w)
    track(b, n["GND_R"], [(ROW_X, RIGHT[21]), (8.35, RIGHT[21]), (8.35, R0), (6.5, R0)], w=w)

    x0, y0, x1, y1 = MOD
    left = ROW_X + 0.8 - BB_H                      # stops short of the antenna end of the module
    outline(b, left, y0 - 1.05, ROW_X + 0.8, ROW_Y + 0.8, r=0.8)
    # The module's outline in silkscreen, broken where the header rows cross it.
    silk(b, [(left + 0.4, y0), (2.3, y0)])
    silk(b, [(8.8, y0), (x1, y0), (x1, -5.24)])
    silk(b, [(7.2, y1), (x1, y1), (x1, 5.24)])
    # What the crosses mean, on the back up the antenna end.
    t = pcbnew.PCB_TEXT(b)
    t.SetText("X = pull pin"); t.SetPosition(pt(left + 0.9, 0)); t.SetLayer(pcbnew.B_SilkS)
    t.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8))); t.SetTextThickness(mm(0.12))
    t.SetTextAngleDegrees(90); t.SetMirrored(True)
    b.Add(t)
    for lab, k in (("H", 3), ("G", 5), ("M", 7)):
        text(b, lab, BOTTOM[k], 2.75, h=0.8)
    text(b, "11", 7.9, 5.0, h=0.8)
    # J4's pinout beside it: the odd pins to the left, the even pins upright to the right.
    for k, (left, right) in enumerate((("1.11", "G"), ("1.13", "3V3"), ("0.30", "1.09"), ("0.31", "0.05"))):
        y = R0 + 2.54 * k
        t = pcbnew.PCB_TEXT(b)
        t.SetText(left); t.SetPosition(pt(2.55, y)); t.SetLayer(pcbnew.F_SilkS)   # clear of the plastic
        t.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8))); t.SetTextThickness(mm(0.12))
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_RIGHT)
        b.Add(t)
        t = pcbnew.PCB_TEXT(b)
        t.SetText(right); t.SetPosition(pt(8.25, y)); t.SetLayer(pcbnew.F_SilkS)
        t.SetTextSize(pcbnew.VECTOR2I(mm(0.6), mm(0.8))); t.SetTextThickness(mm(0.12))   # narrow: 2.54 mm each
        t.SetTextAngleDegrees(90)
        b.Add(t)
    logo(b, -3.05, -1.4, 5.3)
    # Pin list for J4 on the back (seen from the back while assembling).
    text(b, "J4", -1.6, -6.6, layer=pcbnew.B_SilkS, h=0.8, mirror=True)
    for i in range(8):
        net = SPARE[i + 1].replace("GND_R", "GND").replace("+3V3", "3V3")
        text(b, f"{i + 1} {net}", -1.6, -5.5 + i * 1.0, layer=pcbnew.B_SilkS, h=0.8, mirror=True)
    save(b, "e73-breakout")


# ----------------------------------------------------------------------------------------------
HOLE_CC = 55.0      # M3 holes, one in each corner: 55 mm centre to centre left to right
BB_W = HOLE_CC + 7  # the holes 3.5 mm in from the ends
SPACING = 24.0      # centre to centre of the two switches
SLIDE = 1.0         # each switch may slide this much either way
DRILL = 1.2         # B3F-40xx terminal hole (KiCad footprint: 1.2 mm)


def button_board():
    b = new_board()
    n = nets(b, ["HOUR", "GND", "MIN"])

    # Omron B3F-40xx, 12 x 12 mm: terminals 12.5 x 5.0 mm apart. Turned 90 degrees so the 12.5 mm
    # pairs (joined inside the switch) run up and down and the switch slides along the board.
    sig_x, gnd_x = {}, {}
    for ref, cx, sig in (("SW1", -SPACING / 2, "HOUR"), ("SW2", SPACING / 2, "MIN")):
        f = footprint(b, "Button_Switch_THT", "SW_SPST_Omron_B3F-40xx", ref, 0, 0, rot=90,
                      value="Omron B3F-40xx")
        ps = [p for p in f.Pads()]
        mx = sum(p.GetPosition().x for p in ps if p.GetNumber()) / 4
        my = sum(p.GetPosition().y for p in ps if p.GetNumber()) / 4
        f.SetPosition(pcbnew.VECTOR2I(f.GetPosition().x - int(mx) + mm(cx), f.GetPosition().y - int(my)))
        cols = sorted({round(p.GetPosition().x / 1e6, 2) for p in f.Pads() if p.GetNumber()},
                      key=lambda x: abs(x))
        sig_x[sig], gnd_x[sig] = cols[0], cols[1]          # inner column carries the signal
        for p in f.Pads():
            if p.GetNumber():
                p.SetShape(pcbnew.PAD_SHAPE_OVAL)
                p.SetSize(pcbnew.VECTOR2I(mm(DRILL + 0.7), mm(DRILL + 2 * SLIDE + 0.5)))  # 0.3 mm to the next column
                p.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
                p.SetDrillSize(pcbnew.VECTOR2I(mm(DRILL), mm(DRILL + 2 * SLIDE)))
                x = round(p.GetPosition().x / 1e6, 2)
                p.SetNet(n[sig] if x == sig_x[sig] else n["GND"])
            else:                                            # locating-peg holes slide too
                d = p.GetDrillSize().x
                p.SetShape(pcbnew.PAD_SHAPE_OVAL)
                p.SetSize(pcbnew.VECTOR2I(d, d + mm(2 * SLIDE)))
                p.SetDrillShape(pcbnew.PAD_DRILL_SHAPE_OBLONG)
                p.SetDrillSize(pcbnew.VECTOR2I(d, d + mm(2 * SLIDE)))
        f.SetDuplicatePadNumbersAreJumpers(True)
        for g in f.GraphicalItems():
            if g.GetLayer() == pcbnew.F_SilkS:
                g.SetLayer(pcbnew.F_Fab)

    # The header stands in a column at the right end, between SW2 and the holes, pin 1 at the top.
    JX = 22.3
    HY = [-2.54, 0.0, 2.54]                          # pins 1-3: HOUR, GND, MIN
    header3(b, n, "J1", JX, HY[0], back=True, column=True)

    PY = 12.5 / 2
    track(b, n["HOUR"], [(sig_x["HOUR"], -PY), (sig_x["HOUR"] + (PY + HY[0]), HY[0]), (JX, HY[0])])
    # All on the top layer. MIN runs along the bottom edge and up into the header from below;
    # GND joins the two switches along the top edge and comes in to the middle pin from SW2.
    EY = 7.6
    track(b, n["MIN"], [(sig_x["MIN"], PY), (sig_x["MIN"] + (EY - PY), EY), (JX - 1.3, EY), (JX, EY - 1.3),
                        (JX, HY[2])], w=0.3)
    g1, g2 = gnd_x["HOUR"], gnd_x["MIN"]
    track(b, n["GND"], [(g1, -PY), (g1 + (EY - PY), -EY), (g2 - (EY - PY), -EY), (g2, -PY)], w=0.3)
    track(b, n["GND"], [(g2, PY), (g2 + (PY - 2.5), 2.5), (JX - 1.8, 0.0), (JX, HY[1])])

    HX, HYC = HOLE_CC / 2, BB_H / 2 - 3.5           # 3.5 mm in from the ends and the long edges
    for i, (x, y) in enumerate(((-HX, -HYC), (HX, -HYC), (-HX, HYC), (HX, HYC))):
        footprint(b, "MountingHole", "MountingHole_3.2mm_M3", f"H{i + 1}", x, y)

    outline(b, -BB_W / 2, -BB_H / 2, BB_W / 2, BB_H / 2, r=1.5)
    ground_plane(b, n["GND"], -BB_W / 2, -BB_H / 2, BB_W / 2, BB_H / 2)
    logo(b, 0, 0, 6.0)                              # between the switches
    text(b, "buttons", -23.2, -0.6, h=0.8)
    text(b, "v1.0", -23.2, 0.6, h=0.8)
    text(b, "< +-1 >", -SPACING / 2, -7.75, h=0.8)
    text(b, "< +-1 >", SPACING / 2, -7.75, h=0.8)
    # The button names just left of each switch (clear of it even when slid 1 mm towards them),
    # level with the lower holes.
    for lab, cx in (("HOUR", -SPACING / 2), ("MIN", SPACING / 2)):
        t = pcbnew.PCB_TEXT(b)
        t.SetText(lab); t.SetPosition(pt(cx - 6 - SLIDE - 0.3, HYC)); t.SetLayer(pcbnew.F_SilkS)
        t.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8))); t.SetTextThickness(mm(0.12))
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_RIGHT)
        b.Add(t)
    # The header's pin names on both sides: HOUR above it, MIN below, GND beside its pin.
    for lab, x, y, just in (("HOUR", JX, HY[0] - 1.65, pcbnew.GR_TEXT_H_ALIGN_CENTER),
                            ("GND", JX + 1.35, HY[1], None),
                            ("MIN", JX, HY[2] + 1.65, pcbnew.GR_TEXT_H_ALIGN_CENTER)):
        for layer in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            j = just or (pcbnew.GR_TEXT_H_ALIGN_LEFT if layer == pcbnew.F_SilkS else pcbnew.GR_TEXT_H_ALIGN_RIGHT)
            t = pcbnew.PCB_TEXT(b)
            t.SetText(lab); t.SetPosition(pt(x, y)); t.SetLayer(layer)
            t.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8))); t.SetTextThickness(mm(0.12))
            t.SetHorizJustify(j); t.SetMirrored(layer == pcbnew.B_SilkS)
            b.Add(t)
    save(b, "button-board")


def export(name, extra=""):
    """Gerber and drill files for JLCPCB, zipped, plus a 3D picture of each side."""
    pcb = os.path.join(HERE, name + ".kicad_pcb")
    out = os.path.join(HERE, "production", name)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    cli = ["kicad-cli", "pcb"]
    subprocess.run(cli + ["export", "gerbers", "--layers", "F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts" + extra,
                          "--subtract-soldermask", "--no-x2", "-o", out + "/", pcb], check=True, capture_output=True)
    subprocess.run(cli + ["export", "drill", "--format", "excellon", "--excellon-units", "mm",
                          "--excellon-zeros-format", "decimal", "--excellon-separate-th",
                          "-o", out + "/", pcb], check=True, capture_output=True)
    for f in os.listdir(out):                       # name the V-cut layer for what it is
        if f.endswith("User_Comments.gbr"):
            os.rename(os.path.join(out, f), os.path.join(out, f.replace("User_Comments", "V-CUT")))
    zpath = os.path.join(HERE, "production", name + "-gerber.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(out)):
            z.write(os.path.join(out, f), f)
    shutil.rmtree(out)
    print("wrote", zpath)
    os.makedirs(os.path.join(HERE, "images"), exist_ok=True)
    for side in ("top", "bottom"):
        png = os.path.join(HERE, "images", f"{name}-{side}.png")
        subprocess.run(cli + ["render", "--side", side, "--quality", "high", "--background", "opaque",
                              "--width", "1200", "--height", "700", "--zoom", "0.9", "-o", png, pcb],
                       check=True, capture_output=True)
        print("wrote", png)


def panel_outline(b, x0, xc, x1, y0, y1, rl, rn, rr):
    """Two rounded rectangles side by side, x0-xc and xc-x1: the corners at the cut are rounded
    too (radius rn), so the V-cut starts in a small notch at each end."""
    def seg(a, c):
        s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(pt(*a)); s.SetEnd(pt(*c)); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1)); b.Add(s)

    def arc(cx, cy, r, a0, a1):
        p = lambda a: (cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
        s = pcbnew.PCB_SHAPE(b, pcbnew.SHAPE_T_ARC)
        s.SetArcGeometry(pt(*p(a0)), pt(*p((a0 + a1) / 2)), pt(*p(a1)))
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1)); b.Add(s)
    seg((x0 + rl, y0), (xc - rn, y0))
    arc(xc - rn, y0 + rn, rn, -90, 0); arc(xc + rn, y0 + rn, rn, 180, 270)
    seg((xc + rn, y0), (x1 - rr, y0))
    arc(x1 - rr, y0 + rr, rr, -90, 0)
    seg((x1, y0 + rr), (x1, y1 - rr))
    arc(x1 - rr, y1 - rr, rr, 0, 90)
    seg((x1 - rr, y1), (xc + rn, y1))
    arc(xc + rn, y1 - rn, rn, 90, 180); arc(xc - rn, y1 - rn, rn, 0, 90)
    seg((xc - rn, y1), (x0 + rl, y1))
    arc(x0 + rl, y1 - rl, rl, 90, 180)
    seg((x0, y1 - rl), (x0, y0 + rl))
    arc(x0 + rl, y0 + rl, rl, 180, 270)


def panel():
    """Both boards side by side in one panel with a V-cut between them (for ordering as one unit).

    The breakout is turned 90 degrees so its 16.5 mm side meets the button board's 16.5 mm side;
    the edge it shares is the one away from J1, whose pads are too near the other edge for a cut.
    The V-cut line is on User.Comments (exported as its own Gerber, *-V-CUT.gbr).
    Courtyards are dropped in the panel: across the cut they belong to different boards.
    """
    pb = new_board()
    groups = []
    for name, prefix in (("button-board", "BB_"), ("e73-breakout", "EB_")):
        src = pcbnew.LoadBoard(os.path.join(HERE, name + ".kicad_pcb"))
        netmap = {}
        def net(item):
            nm = item.GetNetname()
            if not nm:
                return None
            if nm not in netmap:
                ni = pcbnew.NETINFO_ITEM(pb, prefix + nm); pb.Add(ni); netmap[nm] = ni
            return netmap[nm]
        items = []
        for f in src.GetFootprints():
            d = f.Duplicate(False).Cast(); pb.Add(d)
            for g in d.GraphicalItems():
                if g.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
                    g.SetLayer(pcbnew.Dwgs_User)
            for sp, dp in zip(f.Pads(), d.Pads()):
                n = net(sp)
                if n: dp.SetNet(n)
            items.append(d)
        for t in src.GetTracks():
            d = t.Duplicate().Cast(); pb.Add(d)
            n = net(t)
            if n: d.SetNet(n)
            items.append(d)
        for z in src.Zones():
            d = z.Duplicate(False).Cast(); pb.Add(d)
            n = net(z)
            if n: d.SetNet(n)
            items.append(d)
        for g in src.GetDrawings():
            if g.GetLayer() == pcbnew.Edge_Cuts:
                continue
            d = g.Duplicate().Cast(); pb.Add(d); items.append(d)
        bb = src.GetBoardEdgesBoundingBox()
        groups.append((items, bb))

    (bitems, bbb), (eitems, ebb) = groups
    o = pcbnew.VECTOR2I(0, 0)
    # Breakout: turn 90 degrees about its own centre; if J1 then ends up on the left, turn it
    # round, so the edge away from J1 meets the button board.
    c = ebb.GetCenter()
    for it in eitems:
        it.Rotate(c, pcbnew.EDA_ANGLE(90, pcbnew.DEGREES_T))
    j1 = [f for f in eitems if isinstance(f, pcbnew.FOOTPRINT) and f.GetReference() == "J1"][0]
    j1x = sum(p.GetPosition().x for p in j1.Pads()) / len(list(j1.Pads()))   # its origin is not on it
    if j1x < c.x:
        for it in eitems:
            it.Rotate(c, pcbnew.EDA_ANGLE(180, pcbnew.DEGREES_T))
    lw = mm(0.1)                                   # the edge boxes include the 0.1 mm line
    w = ebb.GetHeight() - lw                       # its width after the turn
    bx1 = bbb.GetRight() - lw // 2                 # button board's right edge = the V-cut
    move = pcbnew.VECTOR2I(bx1 + w // 2 - c.x, bbb.GetCenter().y - c.y)
    for it in eitems:
        it.Move(move)
    e = 0.05                                       # the edge boxes include half the 0.1 mm line
    x0, y0, y1 = pcbnew.ToMM(bbb.GetLeft()) + e, pcbnew.ToMM(bbb.GetTop()) + e, pcbnew.ToMM(bbb.GetBottom()) - e
    xc, x1 = pcbnew.ToMM(bx1), pcbnew.ToMM(bx1 + w)
    panel_outline(pb, x0, xc, x1, y0, y1, rl=1.5, rn=1.0, rr=0.8)
    cut = pcbnew.PCB_SHAPE(pb, pcbnew.SHAPE_T_SEGMENT)
    cut.SetStart(pt(xc, y0 - 3)); cut.SetEnd(pt(xc, y1 + 3)); cut.SetLayer(pcbnew.Cmts_User); cut.SetWidth(mm(0.15))
    pb.Add(cut)
    text(pb, "V-CUT", xc, y0 - 4, layer=pcbnew.Cmts_User, h=1.0)
    pcbnew.ZONE_FILLER(pb).Fill(pb.Zones())
    save(pb, "buttons-panel")
    print(f"panel {x1 - x0:.2f} x {y1 - y0:.2f} mm, V-cut at x = {xc:.2f}")


if __name__ == "__main__":
    breakout()
    button_board()
    panel()
    for name in ("e73-breakout", "button-board"):
        export(name)
    export("buttons-panel", extra=",User.Comments")
