#!/usr/bin/env python3
"""Tårnseiler-logoen (hardware/logo/tarnseiler.svg) som polygoner, for silketrykket og skjemaet.

SVG-en har en ring (sirkel med strek) der seilformen er maskert bort med 22,22 enheters strek, og
selve seilformen fylt. Alt er speilet om x (transform translate(516.2 0) scale(-1 1)). Her blir det:
  * seilet: én polygon (kubiske Bézier-kurver samplet),
  * ringen: en ring minus seilet utvidet med halve maskestreken. Åpningen gjør ringen til én enkel
    polygon uten hull.
Resultatet skaleres til ønsket ytre diameter og sentreres i (0, 0), i mm med y nedover.

    kicad-python tools/logo.py      # legger logoen i silketrykket (LOGO), kjør silk.py etterpå
"""
import math
import os
import re

import pcbnew

SVG = os.path.join(os.path.dirname(__file__), "..", "logo", "tarnseiler.svg")
CX, CY, R, RING_W = 258.1, 201.26, 246.93, 20.99      # sirkelen i SVG-en
GAP_W = 22.22                                          # maskestreken rundt seilet
MIRROR_X = 516.2                                       # translate(516.2 0) scale(-1 1)
N_BEZ = 10                                             # punkter per Bézier-segment
N_ARC = 180                                            # punkter rundt ringen


def _sail_points():
    d = re.search(r'<path fill="[^"]*" fill-rule="evenodd" d="([^"]+)"', open(SVG).read()).group(1)
    tok = re.findall(r"[MCZ]|-?\d+(?:\.\d+)?", d)
    pts, i, cur = [], 0, None
    while i < len(tok):
        t = tok[i]
        if t == "M":
            cur = (float(tok[i + 1]), float(tok[i + 2])); pts.append(cur); i += 3
        elif t == "C":
            i += 1
            while i < len(tok) and tok[i] not in "MCZ":
                c1 = (float(tok[i]), float(tok[i + 1])); c2 = (float(tok[i + 2]), float(tok[i + 3]))
                p = (float(tok[i + 4]), float(tok[i + 5])); i += 6
                for k in range(1, N_BEZ + 1):
                    u = k / N_BEZ; v = 1 - u
                    pts.append((v**3 * cur[0] + 3 * v * v * u * c1[0] + 3 * v * u * u * c2[0] + u**3 * p[0],
                                v**3 * cur[1] + 3 * v * v * u * c1[1] + 3 * v * u * u * c2[1] + u**3 * p[1]))
                cur = p
        else:
            i += 1
    return pts


def _poly(points, scale=1000):
    """SVG-enheter → SHAPE_POLY_SET (heltall: 1 enhet = `scale`)."""
    s = pcbnew.SHAPE_POLY_SET(); s.NewOutline()
    for x, y in points:
        s.Append(int(x * scale), int(y * scale))
    return s


def logo_polygons(diameter_mm):
    """Liste med polygoner (lister av (x, y) i mm), sentrert i (0, 0), ytre diameter `diameter_mm`."""
    sk = 1000
    sail = _poly(_sail_points(), sk)
    sail.Simplify()
    def circle(r):
        return _poly([(CX + r * math.cos(2 * math.pi * k / N_ARC), CY + r * math.sin(2 * math.pi * k / N_ARC))
                      for k in range(N_ARC)], sk)
    ring = circle(R + RING_W / 2)
    ring.BooleanSubtract(circle(R - RING_W / 2))
    gap = pcbnew.SHAPE_POLY_SET(sail)
    gap.Inflate(int(GAP_W / 2 * sk), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, int(0.5 * sk))
    ring.BooleanSubtract(gap)
    ring.BooleanAdd(sail)          # seilet og ringen henger ikke sammen, men samles i ett sett
    ring.Fracture()                # eventuelle hull blir til enkle polygoner
    outer = R + RING_W / 2
    f = diameter_mm / (2 * outer)
    polys = []
    for i in range(ring.OutlineCount()):
        o = ring.Outline(i)
        pts = []
        for j in range(o.PointCount()):
            p = o.CPoint(j)
            x, y = p.x / sk, p.y / sk
            x = MIRROR_X - x                      # speilingen i SVG-en
            pts.append(((x - (MIRROR_X - CX)) * f, (y - CY) * f))
        polys.append(pts)
    return polys


PCB = os.path.join(os.path.dirname(__file__), "..", "nixie-clock.kicad_pcb")

# Logoen i silketrykket: (side, x, y, ytre diameter i mm). Rørsiden (B) står opp i klokka; logoen
# speiles der så den leses riktig fra den siden. Kjør før silk.py, som flytter referansene unna.
LOGO = [("F", 155.0, 89.5, 8.0),     # komponentsiden, over tittelen
        ("B", 155.0, 57.5, 9.0)]     # rørsiden, mellom rør 2 og 3 ved toppkanten


def plasser():
    """Fjerner gamle logoer (grupper «logo:…») og legger inn LOGO som fylte polygoner."""
    b = pcbnew.LoadBoard(PCB)
    gs = [g for g in b.Groups() if g.GetName().startswith("logo:")]
    for g in gs:
        items = list(g.GetItems())
        g.RemoveAll()
        for it in items:
            b.Remove(it)
        b.Remove(g)
    for side, x0, y0, d in LOGO:
        layer = pcbnew.F_SilkS if side == "F" else pcbnew.B_SilkS
        speil = -1 if side == "B" else 1
        grp = pcbnew.PCB_GROUP(b)
        grp.SetName(f"logo:{side}")
        b.Add(grp)
        for poly in logo_polygons(d):
            ps = pcbnew.SHAPE_POLY_SET(); ps.NewOutline()
            for x, y in poly:
                ps.Append(pcbnew.FromMM(x0 + speil * x), pcbnew.FromMM(y0 + y))
            sh = pcbnew.PCB_SHAPE(b)
            sh.SetShape(pcbnew.SHAPE_T_POLY)
            sh.SetPolyShape(ps)
            sh.SetFilled(True)
            sh.SetWidth(0)
            sh.SetLayer(layer)
            b.Add(sh)
            grp.AddItem(sh)
        print(f"logo på {side}.SilkS i ({x0}, {y0}), Ø{d} mm")
    b.Save(PCB)


if __name__ == "__main__":
    plasser()
