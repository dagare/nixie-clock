#!/usr/bin/env python3
"""Plasserer referansene i silketrykket så de ikke ligger over andre komponenter,
blottlagt kobber eller kortkanten.

For hver referanse prøves posisjoner rundt komponenten (over, under, til sidene, liggende
og stående). Den nærmeste posisjonen som er fri vinner. Hindringene er:
  * silketrykk fra fotavtrykk, tekster på kortet og referanser som allerede er plassert
  * puter som ikke er dekket av loddemaske, inkludert hull
  * andre komponenters courtyard (teksten ville blitt skjult under komponenten)
  * en stripe på 0,5 mm langs kortkanten

En referanse skal stå minst 0,3 mm nærmere sin egen komponent enn noen annen. Referanser som ikke får plass
i 1,0 mm, prøves i 0,8 mm. Får de fortsatt ikke plass, tillates først tvetydig plassering og så
overlapp med andre komponenters courtyard. Brukes slik:

    kicad-python tools/silk.py              # skriver nixie-clock.kicad_pcb
"""
import os
import sys

import pcbnew

PCB = os.path.join(os.path.dirname(__file__), "..", "nixie-clock.kicad_pcb")
CLR = 0.1          # mm luft til andre silkeelementer og kobber
EDGE = 0.5         # mm fra kortkant
SIZES = [(1.0, 0.15), (0.8, 0.15)]
STEP = 0.25


# Pinnenavn ved J3 (blokker.PINNEMERKER) står fast ved pinnene sine og flyttes ikke.
FASTE = {"3V3", "DIO", "CLK", "RST", "GND"}


def mm(v):
    return int(round(v * 1e6))


def box(ps):
    bb = ps.BBox()
    return (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())


class Obstacles:
    def __init__(self):
        self.items = []    # (bbox, polyset)

    def add(self, ps):
        if ps.OutlineCount():
            self.items.append((box(ps), ps))

    def hits(self, rect_ps, rb):
        for (l, t, r, b), ps in self.items:
            if r <= rb[0] or l >= rb[2] or b <= rb[1] or t >= rb[3]:
                continue
            tmp = pcbnew.SHAPE_POLY_SET(rect_ps)
            tmp.BooleanIntersection(ps)
            if tmp.OutlineCount():
                return True
        return False


def poly_of(item, layer, clr):
    ps = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(ps, layer, mm(clr), mm(0.005), pcbnew.ERROR_OUTSIDE)
    return ps


def rect_ps(l, t, r, b):
    ps = pcbnew.SHAPE_POLY_SET()
    ps.NewOutline()
    for x, y in ((l, t), (r, t), (r, b), (l, b)):
        ps.Append(int(x), int(y))
    return ps


def main():
    board = pcbnew.LoadBoard(PCB)
    fps = list(board.GetFootprints())
    sides = {pcbnew.F_SilkS: (pcbnew.F_Mask, pcbnew.F_CrtYd, pcbnew.F_Cu),
             pcbnew.B_SilkS: (pcbnew.B_Mask, pcbnew.B_CrtYd, pcbnew.B_Cu)}

    # Kortkant: kortet krympet med EDGE
    outline = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(outline, False)
    inner = pcbnew.SHAPE_POLY_SET(outline)
    inner.Deflate(mm(EDGE), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, mm(0.01))

    static = {}     # silkelag -> Obstacles (silke + kobber)
    court = {}      # silkelag -> [(ref, Obstacles)]
    for silk, (mask, crt, _) in sides.items():
        ob = Obstacles()
        for f in fps:
            for g in f.GraphicalItems():
                if g.GetLayer() == silk:
                    ob.add(poly_of(g, silk, CLR))
            for p in f.Pads():
                if p.IsOnLayer(mask):
                    ob.add(poly_of(p, mask, CLR))
                if p.GetDrillSizeX() > 0:
                    ps = pcbnew.SHAPE_POLY_SET()
                    p.TransformHoleToPolygon(ps, mm(CLR), mm(0.005), pcbnew.ERROR_OUTSIDE)
                    ob.add(ps)
        for d in board.GetDrawings():   # blokk-bokser og andre streker (tekster plasseres for seg)
            if d.GetLayer() == silk and d.GetClass() != "PCB_TEXT":
                ob.add(poly_of(d, silk, CLR))
        static[silk] = ob
        cl = []
        for f in fps:
            f.BuildCourtyardCaches()
            c = f.GetCourtyard(crt)
            if c.OutlineCount():
                o = Obstacles()
                o.add(pcbnew.SHAPE_POLY_SET(c))
                cl.append((f.GetReference(), o))
        court[silk] = cl

    def body_box(f):
        f.BuildCourtyardCaches()
        silk = f.Reference().GetLayer()
        c = f.GetCourtyard(sides[silk][1])
        if c.OutlineCount():
            return box(c)
        bb = f.GetBoundingBox(False)
        return (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())

    def candidates(f, field):
        """(kostnad, x, y, vinkel) rundt komponentens courtyard."""
        l, t, r, b = body_box(f)
        cx, cy = (l + r) / 2, (t + b) / 2
        out = []
        for ang in (0, 90):
            field.SetTextAngleDegrees(ang)
            field.SetPosition(pcbnew.VECTOR2I(0, 0))
            bb = field.GetBoundingBox()
            hw, hh = bb.GetWidth() / 2, bb.GetHeight() / 2
            ox, oy = bb.GetCenter().x, bb.GetCenter().y     # sentrum relativt til posisjon
            for gi in range(0, 17):
                gap = mm(gi * STEP)
                for si in range(-12, 13):
                    s = mm(si * STEP)
                    cost = gi * STEP + abs(si) * STEP * 0.6 + (0.4 if ang == 90 else 0)
                    pts = [(cx + s, t - gap - hh), (cx + s, b + gap + hh),
                           (l - gap - hw, cy + s), (r + gap + hw, cy + s)]
                    for x, y in pts:
                        out.append((cost, x - ox, y - oy, ang, hw, hh))
        out.sort(key=lambda c: c[0])
        return out

    def fits(silk, x, y, hw, hh, ox, oy, placed, own, allow_court):
        cx, cy = x + ox, y + oy
        rb = (cx - hw, cy - hh, cx + hw, cy + hh)
        for px, py in ((rb[0], rb[1]), (rb[2], rb[1]), (rb[2], rb[3]), (rb[0], rb[3])):
            if not inner.Contains(pcbnew.VECTOR2I(int(px), int(py))):
                return False
        rp = rect_ps(*rb)
        if static[silk].hits(rp, rb) or placed[silk].hits(rp, rb):
            return False
        if not allow_court:
            for ref, o in court[silk]:
                if ref != own and o.hits(rp, rb):
                    return False
        return True

    placed = {s: Obstacles() for s in sides}
    bodies = {}     # silkelag -> [(ref, boks)] for entydighetssjekken
    for f in fps:
        bodies.setdefault(f.Reference().GetLayer(), []).append((f.GetReference(), body_box(f)))

    def dist(px, py, bx):
        l, t, r, b = bx
        return ((max(l - px, 0, px - r)) ** 2 + (max(t - py, 0, py - b)) ** 2) ** 0.5

    def entydig(f, silk, cx, cy):
        """Referansen skal stå nærmere sin egen komponent enn noen annen (ellers er den tvetydig)."""
        own = dist(cx, cy, body_box(f))
        return all(dist(cx, cy, bx) >= own + mm(0.3) for ref, bx in bodies.get(silk, [])
                   if ref != f.GetReference())

    # Tekster på kortet (tittel, adresse, HV-advarsel) først: flyttes bare hvis de kolliderer,
    # og da til nærmeste ledige plass.
    ebb = outline.BBox()
    for d in board.GetDrawings():
        silk = d.GetLayer()
        if silk not in sides or d.GetClass() != "PCB_TEXT":
            continue
        if d.GetText() in FASTE:
            placed[silk].add(poly_of(d, silk, CLR))
            continue
        x0, y0 = d.GetPosition().x, d.GetPosition().y
        bb = d.GetBoundingBox()
        hw, hh = bb.GetWidth() / 2, bb.GetHeight() / 2
        ox, oy = bb.GetCenter().x - x0, bb.GetCenter().y - y0
        cands = []
        for ix in range(-400, 401):
            for iy in range(-100, 101):
                x, y = x0 + mm(ix * 0.5), y0 + mm(iy * 0.5)
                if ebb.GetLeft() < x < ebb.GetRight() and ebb.GetTop() < y < ebb.GetBottom():
                    cands.append((abs(ix) + 3 * abs(iy), x, y))
        cands.sort()
        for _, x, y in cands:
            if fits(silk, x, y, hw, hh, ox, oy, placed, None, False):
                if (x, y) != (x0, y0):
                    print(f"Flyttet «{d.GetText()}» {(x - x0) / 1e6:+.1f}, {(y - y0) / 1e6:+.1f} mm")
                d.SetPosition(pcbnew.VECTOR2I(int(x), int(y)))
                break
        else:
            print(f"Fant ikke plass til «{d.GetText()}»")
        placed[silk].add(poly_of(d, silk, CLR))
    todo = [f for f in fps if f.Reference().IsVisible()]
    # Trangeste først: komponenter med mange naboer tett på
    todo.sort(key=lambda f: -(f.GetReference()[:2] == "JP") * 2 - (f.GetReference()[0] in "RC"))
    failed = []
    for f in todo:
        fld = f.Reference()
        silk = fld.GetLayer()
        fld.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
        fld.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
        done = False
        for allow_court, tvetydig in ((False, False), (False, True), (True, True)):
            for h, th in SIZES:
                fld.SetTextSize(pcbnew.VECTOR2I(mm(h), mm(h)))
                fld.SetTextThickness(mm(th))
                for cost, x, y, ang, hw, hh in candidates(f, fld):
                    fld.SetTextAngleDegrees(ang)
                    fld.SetPosition(pcbnew.VECTOR2I(0, 0))
                    c0 = fld.GetBoundingBox().GetCenter()
                    if fits(silk, x, y, hw, hh, c0.x, c0.y, placed, f.GetReference(), allow_court) and (
                            tvetydig or entydig(f, silk, x + c0.x, y + c0.y)):
                        fld.SetPosition(pcbnew.VECTOR2I(int(x), int(y)))
                        placed[silk].add(poly_of(fld, silk, CLR))
                        done = True
                        break
                if done:
                    break
            if done:
                if tvetydig and not allow_court:
                    print(f"{f.GetReference()}: står like nær en annen komponent", file=sys.stderr)
                if allow_court:
                    print(f"{f.GetReference()}: overlapper courtyard", file=sys.stderr)
                break
        if not done:
            # Ingen plass: referansen skjules i silketrykket (den står fortsatt på F/B.Fab).
            # Skjulte referanser hoppes over neste gang; slå dem på i KiCad for å prøve igjen.
            failed.append(f.GetReference())
            fld.SetTextSize(pcbnew.VECTOR2I(mm(1.0), mm(1.0)))
            fld.SetVisible(False)
    print("Ikke plassert (skjult):", failed or "ingen")
    board.Save(PCB)


if __name__ == "__main__":
    main()
