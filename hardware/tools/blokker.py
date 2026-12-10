#!/usr/bin/env python3
"""Tegner bokser i silketrykket rundt funksjonsblokkene, med en kort etikett.

Boksen følger courtyard-ene til komponentene i blokka, med litt luft. Hver side flyttes utover til
den ikke krysser pads eller hull, og den holder seg minst 0,6 mm innenfor kortkanten. Etiketten
legges i øvre venstre hjørne; `silk.py` flytter den hvis den kolliderer. Kjør `silk.py` etterpå:

    kicad-python tools/blokker.py && kicad-python tools/silk.py

Gamle bokser (grupper som heter «blokk:…») fjernes før nye tegnes.
"""
import os
import sys

import pcbnew

PCB = os.path.join(os.path.dirname(__file__), "..", "nixie-clock.kicad_pcb")
W = 0.12          # strekbredde
CLR = 0.2         # luft fra strek til pad
EDGE = 0.6        # luft til kortkanten

# (etikett, komponenter) gir et rektangel rundt courtyard-ene; (etikett, [punkter]) gir en fast kontur (mm).
# Boosten tar med tilbakekoblingen og PWM-justeringen (R6–R11, R37, R38, R43, C18, C29), som i skjemaet.
BLOKKER = [
    ("USB-C PD", "U1 C1 C2 C3 C4 R1 D1 F1"),
    ("USB-C", "J1"),
    ("3,3 V", "U2 C5 C7 C8"),
    ("5 V", "U3 C9 C10"),
    ("BOOST 170 V", "U4 C11 C34 R2 R3 C12 R4 C13 C14 C15 L2 Q1 R5 D2 C16 C17 R6 R7 R8 R9 R10 R11 R37 R38 R43 C18 C29"),
    ("170V FEEDBACK", "R12 R13 R14 R15 C19"),
    ("nRF52840", "U6 C20 C21"),
    ("SWD", "J2"),
    ("RTC", "U8 C22 C23 R18 R19 R20"),
    ("NIVÅSKIFTER", "U9 C25 C26 R23 R24"),
]


BEGGE_SIDER = {"USB-C"}

# Små merker ved enkeltdeler: (tekst, ref). silk.py flytter dem hvis de kolliderer.
# «midt» legger teksten midt i komponenten.
MERKER = [("RESET", "SW1", "over")]
# Pinnenavn ved enkeltpinner: (ref, {pad: tekst}, dx i mm fra padsenteret). J3 er 1 × 5 2,54 mm for
# jumperledninger fra P20 på nRF52 DK. Mellom silkerammen til J3 og SW1 er det bare ca. 1,4 mm, så
# navnene står loddrett, sentrert dx til høyre for hver pinne. silk.py flytter dem ikke (FASTE).
PINNEMERKER = [("J3", {"1": "3V3", "2": "DIO", "3": "CLK", "4": "RST", "5": "GND"}, 2.7)]


def mm(v):
    return int(round(v * 1e6))


def main():
    b = pcbnew.LoadBoard(PCB)
    # Fjern gamle bokser: løs opp gruppene først, så strekene/etikettene, så gruppene
    # (andre rekkefølger krasjer pcbnew).
    gs = [g for g in b.Groups() if g.GetName().startswith("blokk:")]
    navn = {n for n, _ in BLOKKER} | {"170 V TRIM", "170V FEEDBACK", "KUTT"} | {m[0] for m in MERKER} | {t for _, d, _ in PINNEMERKER for t in d.values()}   # + navn som er tatt ut av lista
    for g in gs:
        g.RemoveAll()
    for d in [d for d in b.GetDrawings() if d.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS) and (
            (d.GetClass() == "PCB_SHAPE" and d.GetWidth() == mm(W)) or
            (d.GetClass() == "PCB_TEXT" and d.GetText() in navn))]:
        b.Remove(d)
    for g in gs:
        b.Remove(g)
    if gs:
        # pcbnew-objektene er ustabile etter at grupper er fjernet: lagre og start skriptet på nytt
        b.Save(PCB)
        sys.stdout.flush()
        os.execv(sys.executable, [sys.executable] + sys.argv)
    eb = b.GetBoardEdgesBoundingBox()
    X0, Y0, X1, Y1 = (eb.GetLeft() / 1e6 + EDGE, eb.GetTop() / 1e6 + EDGE,
                      eb.GetRight() / 1e6 - EDGE, eb.GetBottom() / 1e6 - EDGE)
    OBS = {}
    for side, (mask, silk) in {False: (pcbnew.F_Mask, pcbnew.F_SilkS), True: (pcbnew.B_Mask, pcbnew.B_SilkS)}.items():
        OBS[side] = hindringer(b, mask, silk)

    for navn, refs in BLOKKER:
        # Boksen tegnes på siden komponentene står (faste konturer: samme side som Q1). USB-C
        # tegnes på begge sider, så kontakten synes fra rørsiden også.
        bak = b.FindFootprintByReference("Q1" if isinstance(refs, list) else refs.split()[0]).IsFlipped()
        sider = (True, False) if navn in BEGGE_SIDER else (bak,)
        for side in sider:
            obs, rings = OBS[side]
            silk = pcbnew.B_SilkS if side else pcbnew.F_SilkS
            crt = pcbnew.B_CrtYd if bak else pcbnew.F_CrtYd
            if isinstance(refs, list):
                tegn_blokk(b, navn, refs, obs, rings, crt, silk, X0, Y0, X1, Y1)
            else:
                tegn_kontur(b, navn, refs, crt, silk, X0, Y0, X1, Y1)
    for tekst, ref, hvor in MERKER:
        f = b.FindFootprintByReference(ref)
        if hvor == "midt" and f.GetValue() == tekst:
            # verdifeltet («RESET») vises i silketrykket, midt i komponenten
            f.BuildCourtyardCaches()
            v = f.Value()
            v.SetLayer(pcbnew.B_SilkS if f.IsFlipped() else pcbnew.F_SilkS)
            v.SetVisible(True)
            v.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
            v.SetTextThickness(mm(0.15))
            v.SetTextAngleDegrees(0)
            v.SetPosition(f.GetCourtyard(pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd).BBox().GetCenter())
            continue
        tx = pcbnew.PCB_TEXT(b)
        tx.SetText(tekst)
        tx.SetLayer(pcbnew.B_SilkS if f.IsFlipped() else pcbnew.F_SilkS)
        tx.SetMirrored(f.IsFlipped())
        tx.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
        tx.SetTextThickness(mm(0.15))
        if hvor == "midt":
            f.BuildCourtyardCaches()
            tx.SetPosition(f.GetCourtyard(pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd).BBox().GetCenter())
        else:
            tx.SetPosition(f.GetPosition() + pcbnew.VECTOR2I(0, mm(-2.2)))
        b.Add(tx)
    for ref, navn_, dx in PINNEMERKER:
        f = b.FindFootprintByReference(ref)
        for p in f.Pads():
            if p.GetNumber() not in navn_:
                continue
            tx = pcbnew.PCB_TEXT(b)
            tx.SetText(navn_[p.GetNumber()])
            tx.SetLayer(pcbnew.B_SilkS if f.IsFlipped() else pcbnew.F_SilkS)
            tx.SetMirrored(f.IsFlipped())
            tx.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
            tx.SetTextThickness(mm(0.15))
            tx.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
            tx.SetTextAngleDegrees(90)
            tx.SetPosition(p.GetPosition() + pcbnew.VECTOR2I(mm(dx), 0))
            b.Add(tx)
    b.Save(PCB)


def hindringer(b, mask, silk):
    """Pads og hull (rektangler, mm) og ringer (sirkler i silketrykket på rørene) på én side."""
    obs = []
    for f in b.GetFootprints():
        for p in f.Pads():
            if p.IsOnLayer(mask) or p.GetDrillSizeX() > 0:
                bb = p.GetBoundingBox()
                obs.append((bb.GetLeft() / 1e6 - CLR, bb.GetTop() / 1e6 - CLR,
                            bb.GetRight() / 1e6 + CLR, bb.GetBottom() / 1e6 + CLR))

    # silketrykk på komponentene: sirkler (rørene) som ringer, resten som rektangler
    rings = []
    for f in b.GetFootprints():
        for g in f.GraphicalItems():
            if g.GetLayer() != silk or g.GetClass() == "PCB_FIELD":
                continue
            if g.GetClass() == "PCB_SHAPE" and g.GetShape() == pcbnew.SHAPE_T_CIRCLE:
                c = g.GetCenter()
                rings.append((c.x / 1e6, c.y / 1e6, g.GetRadius() / 1e6))
            else:
                bb = g.GetBoundingBox()
                obs.append((bb.GetLeft() / 1e6 - 0.1, bb.GetTop() / 1e6 - 0.1,
                            bb.GetRight() / 1e6 + 0.1, bb.GetBottom() / 1e6 + 0.1))
    return obs, rings


def tegn_blokk(b, navn, refs, obs, rings, crt, silk, X0, Y0, X1, Y1):

    def hits(x0, y0, x1, y1):
        for cx, cy, rr in rings:      # aksefølgende strek mot sirkel: nærmeste og fjerneste punkt
            nx, ny = min(max(cx, min(x0, x1)), max(x0, x1)), min(max(cy, min(y0, y1)), max(y0, y1))
            near = ((nx - cx) ** 2 + (ny - cy) ** 2) ** 0.5
            far = max(((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 for x, y in ((x0, y0), (x1, y1)))
            if near <= rr + 0.25 and far >= rr - 0.25:
                return True
        x0, x1 = min(x0, x1) - W / 2, max(x0, x1) + W / 2
        y0, y1 = min(y0, y1) - W / 2, max(y0, y1) + W / 2
        return any(not (x1 < l or x0 > r or y1 < t or y0 > bt) for l, t, r, bt in obs)

    if isinstance(refs, list):
        pts = refs
        for a, z in zip(pts, pts[1:] + pts[:1]):
            if hits(*a, *z):
                print(f"{navn}: streken {a}–{z} krysser noe")
        tegn(b, navn, pts, silk)
        return
    l = t = 1e9
    r = bt = -1e9
    for ref in refs.split():
        f = b.FindFootprintByReference(ref)
        f.BuildCourtyardCaches()
        c = f.GetCourtyard(crt).BBox()
        l, t = min(l, c.GetLeft() / 1e6), min(t, c.GetTop() / 1e6)
        r, bt = max(r, c.GetRight() / 1e6), max(bt, c.GetBottom() / 1e6)
    # hver side for seg: flytt utover til streken er fri (men ikke utenfor kortet)
    m = [0.25] * 4      # venstre, topp, høyre, bunn
    for _ in range(40):
        L, T, R, B = max(X0, l - m[0]), max(Y0, t - m[1]), min(X1, r + m[2]), min(Y1, bt + m[3])
        sides = [(L, T, L, B), (L, T, R, T), (R, T, R, B), (L, B, R, B)]
        bad = [i for i, s in enumerate(sides) if hits(*s)]
        if not bad:
            break
        for i in bad:
            m[i] += 0.1
    else:
        print(f"{navn}: fant ikke fri strek på alle sider")
    L, T, R, B = max(X0, l - m[0]), max(Y0, t - m[1]), min(X1, r + m[2]), min(Y1, bt + m[3])
    egne = set(refs.split())
    inne = sorted(f.GetReference() for f in b.GetFootprints() if f.GetReference() not in egne
                  and L < f.GetPosition().x / 1e6 < R and T < f.GetPosition().y / 1e6 < B)
    if inne:
        print(f"{navn}: andre deler inne i boksen: {' '.join(inne)}")
    tegn(b, navn, [(L, T), (R, T), (R, B), (L, B)], silk)


def tegn(b, navn, pts, silk=pcbnew.F_SilkS):
    """Lukket kontur gjennom pts med etikett i øvre venstre hjørne, samlet i en gruppe."""
    if True:
        L, T = min(x for x, _ in pts), min(y for _, y in pts)
        R, B = max(x for x, _ in pts), max(y for _, y in pts)
        grp = pcbnew.PCB_GROUP(b)
        grp.SetName("blokk:" + navn)
        b.Add(grp)
        for (xa, ya), (xb, yb) in zip(pts, pts[1:] + pts[:1]):
            s = pcbnew.PCB_SHAPE(b)
            s.SetShape(pcbnew.SHAPE_T_SEGMENT)
            s.SetStart(pcbnew.VECTOR2I(mm(xa), mm(ya)))
            s.SetEnd(pcbnew.VECTOR2I(mm(xb), mm(yb)))
            s.SetLayer(silk)
            s.SetWidth(mm(W))
            b.Add(s)
            grp.AddItem(s)
        tx = pcbnew.PCB_TEXT(b)
        tx.SetText(navn)
        tx.SetLayer(silk)
        if silk == pcbnew.B_SilkS:
            tx.SetMirrored(True)
        tx.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
        tx.SetTextThickness(mm(0.15))
        tx.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
        tx.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_TOP)
        # speilvendt tekst på undersiden går mot venstre fra ankeret
        tx.SetPosition(pcbnew.VECTOR2I(mm(R - 0.3 if silk == pcbnew.B_SilkS else L + 0.3), mm(T + 0.3)))
        b.Add(tx)
        grp.AddItem(tx)
        print(f"{navn:12s} {L:6.1f}–{R:6.1f} × {T:5.1f}–{B:5.1f}")


G = 0.25          # rutenett for konturene (mm)
MARG = 0.3        # luft fra egne courtyards til streken
LUKK_STD = 2.0    # mellomrom under 2 × LUKK mellom delene i en blokk fylles igjen
ANDRE = 0.25      # luft til andre deler sine courtyards
LUKK_BLOKK = {"BOOST 170 V": 5.0}   # boosten er spredt rundt rør 2: lukk større mellomrom


def tegn_kontur(b, navn, refs, crt, silk, X0, Y0, X1, Y1):
    """Kontur som følger delene i blokka: courtyard-ene (+ MARG) slås sammen, mellomrom lukkes
    (dilatasjon og erosjon med LUKK), og andre deler sine courtyards (+ ANDRE) skjæres bort.
    Streken går langs kantene til rutenettet, så den blir rettvinklet."""
    egne = [b.FindFootprintByReference(r) for r in refs.split()]
    LUKK = LUKK_BLOKK.get(navn, LUKK_STD)
    for f in b.GetFootprints():
        f.BuildCourtyardCaches()
    silkl = pcbnew.F_SilkS if crt == pcbnew.F_CrtYd else pcbnew.B_SilkS

    def rammer(f):
        """Courtyard, pads og silketrykket til en del (rektangler i nm)."""
        bb = [f.GetCourtyard(crt).BBox()] if f.GetCourtyard(crt).OutlineCount() else []
        # Pads utenfor courtyard (f.eks. reservehullet for C16 med 27,5 mm pinneavstand) trekker ikke
        # rammen ut.
        bb += [p.GetBoundingBox() for p in f.Pads() if not bb or bb[0].Contains(p.GetPosition())]
        for g in f.GraphicalItems():
            if g.GetLayer() != silkl or g.GetClass() == "PCB_FIELD":
                continue
            if g.GetClass() == "PCB_SHAPE" and g.GetShape() == pcbnew.SHAPE_T_RECT:
                # bare de fire kantene, ikke hele flaten
                r = g.GetBoundingBox()
                x0, y0, x1, y1 = r.GetLeft(), r.GetTop(), r.GetRight(), r.GetBottom()
                for a in ((x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)):
                    bb.append(pcbnew.BOX2I(pcbnew.VECTOR2I(a[0], a[1]), pcbnew.VECTOR2L(a[2] - a[0] + 1, a[3] - a[1] + 1)))
            else:
                bb.append(g.GetBoundingBox())
        return bb

    bbs = [x for f in egne for x in rammer(f)]
    l = min(c.GetLeft() for c in bbs) / 1e6 - MARG - LUKK - 1
    t = min(c.GetTop() for c in bbs) / 1e6 - MARG - LUKK - 1
    r = max(c.GetRight() for c in bbs) / 1e6 + MARG + LUKK + 1
    bt = max(c.GetBottom() for c in bbs) / 1e6 + MARG + LUKK + 1
    nx, ny = int((r - l) / G) + 1, int((bt - t) / G) + 1
    grid = [[False] * nx for _ in range(ny)]
    for c in bbs:
        i0, i1 = int((c.GetLeft() / 1e6 - MARG - l) / G), int((c.GetRight() / 1e6 + MARG - l) / G + 0.999)
        j0, j1 = int((c.GetTop() / 1e6 - MARG - t) / G), int((c.GetBottom() / 1e6 + MARG - t) / G + 0.999)
        for j in range(max(0, j0), min(ny, j1)):
            for i in range(max(0, i0), min(nx, i1)):
                grid[j][i] = True
    egen = [row[:] for row in grid]
    k = int(LUKK / G)

    def dil(g, val):
        # kvadratisk strukturelement: rad- og kolonnevis glidende vindu
        h = [[False] * nx for _ in range(ny)]
        for j in range(ny):
            row, acc = g[j], 0
            pre = [0]
            for v in row:
                pre.append(pre[-1] + (v == val))
            for i in range(nx):
                h[j][i] = (pre[min(nx, i + k + 1)] - pre[max(0, i - k)]) > 0
        out = [[False] * nx for _ in range(ny)]
        for i in range(nx):
            pre = [0]
            for j in range(ny):
                pre.append(pre[-1] + h[j][i])
            for j in range(ny):
                out[j][i] = (pre[min(ny, j + k + 1)] - pre[max(0, j - k)]) > 0
        return out if val else [[not v for v in row] for row in out]

    grid = dil(dil(grid, True), False)      # lukking
    # andre deler skjæres bort, kortkanten klipper
    egne_id = {f.GetReference() for f in egne}
    bak = crt == pcbnew.B_CrtYd
    for f in b.GetFootprints():
        if f.GetReference() in egne_id:
            continue
        if f.IsFlipped() != bak:
            # deler på den andre siden: bare hullmonterte pads stikker gjennom
            for bb in [p.GetBoundingBox() for p in f.Pads() if p.GetDrillSizeX() > 0]:
                i0, i1 = int((bb.GetLeft() / 1e6 - ANDRE - l) / G) - 1, int((bb.GetRight() / 1e6 + ANDRE - l) / G) + 2
                j0, j1 = int((bb.GetTop() / 1e6 - ANDRE - t) / G) - 1, int((bb.GetBottom() / 1e6 + ANDRE - t) / G) + 2
                for j in range(max(0, j0), min(ny, j1)):
                    for i in range(max(0, i0), min(nx, i1)):
                        grid[j][i] = False
            continue
        cy = f.GetCourtyard(crt)
        if cy.OutlineCount():
            bb = cy.BBox()
            i0, i1 = int((bb.GetLeft() / 1e6 - ANDRE - l) / G) - 1, int((bb.GetRight() / 1e6 + ANDRE - l) / G) + 2
            j0, j1 = int((bb.GetTop() / 1e6 - ANDRE - t) / G) - 1, int((bb.GetBottom() / 1e6 + ANDRE - t) / G) + 2
            for j in range(max(0, j0), min(ny, j1)):
                for i in range(max(0, i0), min(nx, i1)):
                    if grid[j][i] and not egen[j][i]:
                        pt = pcbnew.VECTOR2I(mm(l + (i + 0.5) * G), mm(t + (j + 0.5) * G))
                        if cy.Contains(pt, -1, mm(ANDRE + G)):
                            grid[j][i] = False
        # pads og silketrykk utenfor courtyard (pin 1-markører o.l.)
        for bb in rammer(f)[1:]:
            i0, i1 = int((bb.GetLeft() / 1e6 - ANDRE - l) / G) - 1, int((bb.GetRight() / 1e6 + ANDRE - l) / G) + 2
            j0, j1 = int((bb.GetTop() / 1e6 - ANDRE - t) / G) - 1, int((bb.GetBottom() / 1e6 + ANDRE - t) / G) + 2
            for j in range(max(0, j0), min(ny, j1)):
                for i in range(max(0, i0), min(nx, i1)):
                    grid[j][i] = False
    for j in range(ny):
        for i in range(nx):
            x, y = l + i * G, t + j * G
            if x < X0 or x + G > X1 or y < Y0 or y + G > Y1:
                grid[j][i] = False
    # kanter mellom fylt og tomt, slått sammen til lange streker
    segs = []
    for j in range(ny + 1):
        run = None
        for i in range(nx + 1):
            a = j > 0 and i < nx and grid[j - 1][i]
            c = j < ny and i < nx and grid[j][i]
            if a != c and run is None:
                run = (i, a)
            elif run is not None and (a == c or a != run[1]):
                segs.append(((l + run[0] * G, t + j * G), (l + i * G, t + j * G)))
                run = (i, a) if a != c else None
    for i in range(nx + 1):
        run = None
        for j in range(ny + 1):
            a = i > 0 and j < ny and grid[j][i - 1]
            c = i < nx and j < ny and grid[j][i]
            if a != c and run is None:
                run = (j, a)
            elif run is not None and (a == c or a != run[1]):
                segs.append(((l + i * G, t + run[0] * G), (l + i * G, t + j * G)))
                run = (j, a) if a != c else None
    # etiketten i øverste venstre hjørne av det fylte området
    top = min((j, i) for j in range(ny) for i in range(nx) if grid[j][i])
    lx, ly = l + top[1] * G, t + top[0] * G
    grp = pcbnew.PCB_GROUP(b)
    grp.SetName("blokk:" + navn)
    b.Add(grp)
    for (xa, ya), (xb, yb) in segs:
        sh = pcbnew.PCB_SHAPE(b)
        sh.SetShape(pcbnew.SHAPE_T_SEGMENT)
        sh.SetStart(pcbnew.VECTOR2I(mm(xa), mm(ya)))
        sh.SetEnd(pcbnew.VECTOR2I(mm(xb), mm(yb)))
        sh.SetLayer(silk)
        sh.SetWidth(mm(W))
        b.Add(sh)
        grp.AddItem(sh)
    tx = pcbnew.PCB_TEXT(b)
    tx.SetText(navn)
    tx.SetLayer(silk)
    if silk == pcbnew.B_SilkS:
        tx.SetMirrored(True)
    tx.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
    tx.SetTextThickness(mm(0.15))
    tx.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
    tx.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_TOP)
    tx.SetPosition(pcbnew.VECTOR2I(mm(lx + 0.3), mm(ly + 0.3)))
    b.Add(tx)
    grp.AddItem(tx)
    print(f"{navn:12s} {len(segs)} streker")


if __name__ == "__main__":
    main()
