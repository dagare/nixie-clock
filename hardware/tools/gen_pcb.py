#!/usr/bin/env python3
"""Lager hardware/nixie-clock.kicad_pcb fra skjemaets netteliste.

    kicad-python hardware/tools/gen_pcb.py place     # plasser komponenter, kortkontur, nettklasser
    kicad-python hardware/tools/gen_pcb.py route     # autorut med Freerouting (FREEROUTING_JAR=...)
    kicad-python hardware/tools/gen_pcb.py finish    # GND-flater, fyll soner, lagre
    kicad-python hardware/tools/gen_pcb.py snu       # speilvend hele kortet: deler på toppen, rør under

Etter `snu` står alle komponenter på toppen og rørene på undersiden. Plasseringen er et utgangspunkt: tunge/varme deler, antennen og 170 V-sonen er
plassert med vilje, småkomponenter pakkes automatisk rundt sin IC. Etterarbeid i
KiCad (særlig ruting rundt boosten og HV-avstander) er forventet.
"""
import json
import math
import re
import os
import subprocess
import sys

import pcbnew

sys.path.insert(0, os.path.dirname(__file__))
from sexpr import find, find1, parse  # noqa: E402

HW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCH = os.path.join(HW, "nixie-clock.kicad_sch")
# NIXIE_PCB lar shake_route.py lage varianter i egne mapper
PCB = os.environ.get("NIXIE_PCB", os.path.join(HW, "nixie-clock.kicad_pcb"))
PRO = os.path.splitext(PCB)[0] + ".kicad_pro"
# «Risting»: tilfeldig forskyvning (mm) av grupper og IC-er før ruting
JITTER = float(os.environ.get("NIXIE_JITTER", "0"))
SEED = int(os.environ.get("NIXIE_SEED", "0"))
from kicad_paths import FPDIR  # noqa: E402
TMP = os.environ.get("TMPDIR", "/tmp")

# Kortet: 210 × 48,5 mm (rør Ø18,5 + 2 × 15 mm), origo (50, 50)
X0, Y0, W, H = 50.0, 50.0, 210.0, 48.5

mm = pcbnew.FromMM

# Nettnavn slik de kommer fra skjemaets netteliste
GND = "GND"


def V(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


# ---------------------------------------------------------------------------
# Netteliste
# ---------------------------------------------------------------------------
def sync_with_schematic(board):
    """Symbolkoblinger, ubrukte nett og BOM-flagg likt skjemaet (DRC-paritet)."""
    comps, pinnets = netlist()
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref.startswith("MH"):  # eldre navn
            ref = "H" + ref[2:]
            fp.SetReference(ref)
        c = comps.get(ref)
        if not c:
            continue
        fp.SetPath(pcbnew.KIID_PATH("/" + c["tstamp"]))
        fp.SetExcludedFromBOM(c["exclude_bom"])
        fp.SetDNP(c["dnp"])
        fp.GetField(pcbnew.FIELD_T_DATASHEET).SetText(c["datasheet"])   # KiCad 10 sjekker feltet (paritet)
        for pad in fp.Pads():
            n = pinnets.get(ref, {}).get(pad.GetNumber())
            if n and pad.GetNetCode() == 0:
                ni = board.FindNet(n)
                if ni is None:
                    ni = pcbnew.NETINFO_ITEM(board, n)
                    board.Add(ni)
                pad.SetNet(ni)


def netlist():
    path = os.path.join(TMP, "nixie-clock.net")
    subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "-o", path, SCH],
                   check=True, capture_output=True)
    n = parse(open(path, encoding="utf-8").read())
    comps = {}
    for c in find(find1(n, "components"), "comp"):
        ref = find1(c, "ref")[1]
        fp = find1(c, "footprint")
        props = {find1(p, "name")[1] for p in find(c, "property") if find1(p, "name")}
        ds = find1(c, "datasheet")
        comps[ref] = {"value": find1(c, "value")[1], "footprint": fp[1] if fp else "",
                      "datasheet": ds[1] if ds and ds[1] != "~" else "",
                      "tstamp": find1(c, "tstamps")[1],
                      "exclude_bom": "exclude_from_bom" in props, "dnp": "dnp" in props}
    nets = {}
    for net in find(find1(n, "nets"), "net"):
        name = find1(net, "name")[1]
        for node in find(net, "node"):
            nets.setdefault(find1(node, "ref")[1], {})[find1(node, "pin")[1]] = name
    return comps, nets


# ---------------------------------------------------------------------------
# Plassering
# ---------------------------------------------------------------------------
# Faste plasseringer: ref → (x, y, rotasjon)
# Rør med 40 mm senteravstand, sentrert i begge retninger. Kortet er bare
# rørdiameteren + 2 × 15 mm bredt; endene er forlenget for elektronikken.
# Koordinatene her gjelder kortet før `snu` (sett fra rørsiden): da står bare rørene på toppen og
# alt annet på undersiden (se TOP). `snu` speilvender til slutt hele kortet, så alle delene havner
# på toppen og rørene på undersiden. Kortet monteres opp ned i klokka.
#   høyre ende:    nRF-modul (antenne mot kortenden) sammen med USB-C, STUSB4500,
#                  USB-programmering, SWD og reset – korte USB-, I2C- og SWD-spor
#   venstre ende:  3,3 V-buck, RTC og superkondensator
#   øvre bånd:     170 V-boost (nær anodemotstandene)
#   mellom rørene: nivåskifter og 5 V-LDO. Rørdriverne (6 × TPIC6B595) ble plassert for hånd
#                  på komponentsiden etter at place() sist ble brukt; de står ikke i FIXED.
TUBE_PITCH = 40.0
TUBE_D = 18.5
TUBE_Y = Y0 + H / 2
TUBE_X = [X0 + W / 2 + (i - 1.5) * TUBE_PITCH for i in range(4)]   # 85, 125, 165, 205
RIGHT = X0 + W
MID = X0 + W / 2
# Før `snu`: bare rørene står på toppen; alle andre deler, både SMD og hullmonterte (J1, SW1, J2,
# C16, C23), snus til undersiden. Festehullene snus ikke.
TOP = ("N1", "N2", "N3", "N4", "H1", "H2", "H3", "H4")

FIXED = {
    **{f"N{i + 1}": (x, TUBE_Y, 0) for i, x in enumerate(TUBE_X)},
    # Anodemotstand rett over hvert rør (utenfor pinnesirkelen)
    **{f"R{25 + 3 * i}": (x, TUBE_Y - 11.8, 0) for i, x in enumerate(TUBE_X)},
    # Katodemotstander for desimalpunktene over røret, på hver side av anodemotstanden og rett over
    # punktpinnene (2 = venstre, 13 = høyre). Pad 2 (mot røret) peker ned.
    **{f"R{23 + 3 * t}": (TUBE_X[t - 1] - 4.3, TUBE_Y - 11.2, 270) for t in range(1, 5)},
    **{f"R{24 + 3 * t}": (TUBE_X[t - 1] + 4.3, TUBE_Y - 11.2, 270) for t in range(1, 5)},
    # Midtgapet (overstyres av MANUELL: nivåskifter og forsyningene ligger under rørene)
    "U9": (MID, TUBE_Y - 3.5, 0),
    # Venstre ende: 3,3 V-buck, RTC, superkondensator
    "U2": (X0 + 12, Y0 + 7, 0), "L1": (X0 + 22, Y0 + 8, 0),
    "U8": (X0 + 14, TUBE_Y + 6, 0),
    "C23": (X0 + 27, TUBE_Y, 0),      # superkondensator (THT, toppsiden)
    # Øvre bånd: boost 170 V
    "U4": (MID, Y0 + 5, 0),
    "Q1": (MID + 10, Y0 + 5.5, 0),
    "R5": (MID + 10, Y0 + 12.5, 0),         # strømmåling rett under Q1
    "C16": (TUBE_X[2] + 7, Y0 + 5.6, 0),     # 1 µF 250 V film (ECQ-E2105KF, 15 mm pinneavstand)
    "L2": (TUBE_X[2] + 19.5, Y0 + 7.5, 90),
    "D2": (TUBE_X[2] + 31, Y0 + 4, 0),
    "C17": (TUBE_X[2] + 31, Y0 + 9.5, 0),
    # Høyre ende: nRF-modul (antenne mot kortenden), USB-C, STUSB4500, USB-programmering, SWD, reset
    "U6": (RIGHT - 9.0, TUBE_Y, 270),
    "J1": (RIGHT - 30, TUBE_Y, 0),
    "U1": (RIGHT - 30, Y0 + 12, 0),
    "SW1": (229.25, 91.25, 0),               # reset, TS-1187A SMD 5,1 × 5,1 mm (fra 2026-11-16)
    "J2": (235.77, 90.69, 0),                # SWD 2 × 5 1,27 mm (undersiden); origo = pinne 1
    # Festehullene trukket inn; H2/H4 må stå utenfor antennestripa (ANT_KEEPOUT_X)
    "H1": (X0 + 9, Y0 + 4, 0), "H2": (RIGHT - 9, Y0 + 4, 0),
    "H3": (X0 + 9, Y0 + H - 4, 0), "H4": (RIGHT - 9, Y0 + H - 4, 0),
}

# Plassering flyttet for hånd i KiCad (2026-11-07), og avkobling/boost/buck ryddet 2026-11-09.
# Overstyrer FIXED og GROUPS.
# Alle deler unntatt TOP står med rotasjonen før Flip (de snus til undersiden etterpå).
MANUELL = {
    "C5": (61.9, 69.0, 180),
    "C17": (178.9, 53.0, 90),
    "C25": (201.5, 91.5, 270),
    "C26": (213.3, 91.5, 270),
    "C27": (117.9, 82.35, 0),
    "C28": (197.9, 82.35, 0),
    "C1": (231.525, 58.5, 180),
    "C2": (231.55, 56.0, 180),
    "C6": (58.5, 73.225, 90),
    "C7": (67.0, 74.975, 270),
    "C8": (54.3, 62.6, 180),
    "C12": (157.655, 54.47, 180),
    "C14": (160.155, 51.97, 180),
    "C13": (167.205, 51.97, 0),
    "C15": (174.05, 57.5, 0),
    "C11": (173.525, 52.5, 0),
    "C16": (161.87, 62.56, 270),           # film, pinne 1 på +170V-sporet (In1) mellom N2 og N3
    "C20": (240.5, 74.55, 90),
    "C21": (240.5, 77.775, 270),
    "C24": (249.0, 65.775, 90),
    "C22": (58.5, 84.275, 270),
    "C23": (76.0, 73.5, 180),
    "C3": (241.5, 53.225, 90),
    "C4": (239.0, 53.225, 90),
    "C9": (194, 91.45, 270),
    "C10": (183, 91.55, 270),
    "D1": (231.5, 61.5, 0),
    "F1": (232.0, 65.8, 0),                  # polyfuse mellom J1 og TVS
    "D2": (184.0, 53.0, 0),
    "D3": (253.5, 86.062, 90),
    "J1": (232.24, 73.09, 90),
    "L1": (54.3, 67.5, 90),
    "Q1": (181.5, 59.5, 0),
    "R1": (237.088, 61.5, 0),
    "R17": (244.5, 53.413, 270),
    "R2": (173.912, 55.5, 0),
    "R3": (161.343, 54.47, 0),             # RT rett ut fra U4 (byttet med R10 for undersiden)
    "R4": (163.843, 51.97, 180),
    "R5": (171.963, 60.5, 180),
    "R6": (142.93, 59.432, 270),
    "R7": (145.53, 59.432, 90),
    "R8": (148.13, 59.508, 270),
    "R9": (150.73, 59.508, 90),
    "R10": (161.088, 56.95, 0),
    "R21": (251.0, 65.588, 270),
    "R22": (253.5, 65.588, 90),
    "R18": (58.5, 80.912, 90),
    "R19": (58.087, 78.0, 0),
    "R20": (58.087, 76.0, 0),
    "R16": (253.5, 82.412, 270),
    "R28": (135.463, 62.5, 180),
    "R31": (168.463, 64.0, 0),
    "R30": (139.912, 63.5, 0),
    "R32": (168.6, 67.4, 0),               # ved siden av C16 (begge på undersiden)
    "R33": (183.412, 65.5, 180),
    "U1": (243.0, 60.5, 0),
    "U2": (61.862, 72.55, 180),
    "U4": (166.85, 55.0, 0),
    "U8": (61.85, 78.55, 0),
    "U7": (232.363, 82.95, 0),
    "U3": (188.5, 92.59, 0),
    # 170 V-justering: PWM gjennom to RC-ledd (R37/C18, R43/C29) og R11 inn i FBX, R38 ∥ R10 (2026-11-16)
    "R38": (154.0, 59.9, 0), "R11": (150.0, 59.9, 0), "C29": (148.0, 62.7, 90), "R43": (146.0, 59.9, 0),
    "C18": (144.0, 62.7, 90), "R37": (142.0, 59.9, 0),
    "U9": (207.5, 91.5, 0), "R23": (216.2, 91.5, 90), "R24": (218.9, 91.5, 90),
}

# Antennesone (fra MDBT50Q-tiden; E73 har ekstern antenne, sonen er beholdt).  Keepout begynner her. Fra denne x-koordinaten og ut til kortkanten
# skal det ikke være kobber på noe lag, over hele kortets høyde (ikke bare ved siden av modulen).
ANT_KEEPOUT_X = 256.0   # 54 mm etter speilingen (R22 står rett innenfor)


def add_edge_keepout(board):
    z = pcbnew.ZONE(board)
    z.SetIsRuleArea(True)
    z.SetZoneName("KEEPOUT_ANTENNE")
    ls = pcbnew.LSET()
    for layer in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
        ls.AddLayer(layer)
    z.SetLayerSet(ls)
    z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(True); z.SetDoNotAllowPads(True)
    z.SetDoNotAllowZoneFills(True); z.SetDoNotAllowFootprints(False)
    o = z.Outline(); o.NewOutline()
    for x, y in ((ANT_KEEPOUT_X, Y0 - 1), (RIGHT + 1, Y0 - 1), (RIGHT + 1, Y0 + H + 1), (ANT_KEEPOUT_X, Y0 + H + 1)):
        o.Append(V(x, y))
    board.Add(z)
    return z


# Grupper av småkomponenter som pakkes i et område: (refs, x0, y0, bredde)
GROUPS = [
    (["C27"], TUBE_X[0] + 29, TUBE_Y + 10, 4),
    (["C28"], TUBE_X[2] + 29, TUBE_Y + 10, 4),
    (["R23", "R24", "C25", "C26"], MID - 12, TUBE_Y + 10, 8),
    # Venstre ende
    (["C5", "C6", "C7", "C8"], X0 + 8, Y0 + 13, 18),
    (["C22", "R18", "R19", "R20"], X0 + 8, TUBE_Y + 11, 16),
    # Øvre bånd: boost
    (["R6", "R7", "R8", "R9", "R10"], MID - 13, Y0 + 9.5, 17),
    (["C11", "R2", "R3", "C12", "R4", "C14", "C13", "C15"], MID - 18, Y0 + 1.2, 15),
    # Høyre ende
    (["D1", "C1", "C2", "C3", "C4", "R1", "R17"], RIGHT - 41, Y0 + 1.5, 20),
    (["U3", "C9", "C10", "U7"], RIGHT - 38, TUBE_Y + 8.5, 20),
    (["C20", "C21"], RIGHT - 16, Y0 + 2, 10),
    (["R21", "R22", "C24", "R16", "D3"], RIGHT - 17, TUBE_Y + 7.5, 14),
]


def bbox_mm(fp):
    try:
        bb = fp.GetBoundingBox(False)
    except TypeError:
        bb = fp.GetBoundingBox()
    return pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())


def load_fp(fpid):
    lib, name = fpid.split(":")
    libdir = os.path.join(HW, "nixie.pretty") if lib == "nixie" else os.path.join(FPDIR, lib + ".pretty")
    fp = pcbnew.FootprintLoad(libdir, name)
    if fp is None:
        raise SystemExit(f"Fant ikke fotavtrykk {fpid}")
    fp.SetFPID(pcbnew.LIB_ID(lib, name))
    return fp


def place():
    comps, pinnets = netlist()
    board = pcbnew.NewBoard(PCB)
    # 4 lag, alle signallag. Freerouting får billigere spor på In1/In2 enn på F/B
    # (se route()), og GND fylles på alle fire lag til slutt (finish()).
    board.SetCopperLayerCount(4)
    netobj = {}

    def net(name):
        if name not in netobj:
            ni = pcbnew.NETINFO_ITEM(board, name)
            board.Add(ni)
            netobj[name] = ni
        return netobj[name]

    fps = {}
    for ref, c in sorted(comps.items()):
        if not c["footprint"] or ref.startswith("#"):
            continue
        fp = load_fp(c["footprint"])
        fp.SetReference(ref)
        fp.SetValue(c["value"])
        for pad in fp.Pads():
            n = pinnets.get(ref, {}).get(pad.GetNumber())
            if n and not n.startswith("unconnected-"):
                pad.SetNet(net(n))
        board.Add(fp)
        fps[ref] = fp

    import random
    rng = random.Random(SEED)
    # Står fast: rør, hull, antenne-modul, USB-C og anodemotstander (geometri gitt av rørene)
    locked = {"N1", "N2", "N3", "N4", "H1", "H2", "H3", "H4", "U6", "J1", "R25", "R28", "R31", "R34"}

    def jit(ref):
        if JITTER <= 0 or ref in locked:
            return 0.0, 0.0
        return rng.uniform(-JITTER, JITTER), rng.uniform(-JITTER, JITTER)

    placed = set()
    for ref, (x, y, rot) in FIXED.items():
        dx, dy = jit(ref)
        x, y = x + dx, y + dy
        if ref in fps:
            fps[ref].SetOrientationDegrees(rot)
            fps[ref].SetPosition(V(x, y))
            placed.add(ref)

    for refs, gx, gy, gw in GROUPS:
        dx, dy = jit(refs[0])
        gx, gy = gx + dx, gy + dy
        cx, cy, row_h = gx, gy, 0.0
        for ref in refs:
            if ref not in fps:
                continue
            fp = fps[ref]
            w, h = bbox_mm(fp)
            if w > h * 1.6 and h < 3:  # legg små 2-pinners deler loddrett for tettere pakking
                fp.SetOrientationDegrees(90)
                w, h = h, w
            if cx + w > gx + gw and cx > gx:
                cx, cy, row_h = gx, cy + row_h + 0.8, 0.0
            fp.SetPosition(V(cx + w / 2, cy + h / 2))
            cx += w + 0.8
            row_h = max(row_h, h)
            placed.add(ref)

    for ref, (x, y, rot) in MANUELL.items():
        if ref in fps:
            fps[ref].SetOrientationDegrees(rot)
            fps[ref].SetPosition(V(x, y))
            placed.add(ref)

    # Alt unntatt rørene og festehullene på undersiden
    # U6 og U4 snus om x-aksen: antennen peker fortsatt mot høyre kortende, og GATE/INTVCC på U4
    # vender fortsatt mot Q1 og C15
    for ref in fps:
        if ref not in TOP:
            fps[ref].Flip(fps[ref].GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM if ref in ("U6", "U4")
                          else pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    # THT-delene på undersiden har pads gjennom kortet; toppen rundt dem må være fri (DRC sjekker)

    missing = sorted(set(fps) - placed)
    if missing:
        print("ADVARSEL: ikke plassert:", ", ".join(missing))

    # Kortkontur med avrundede hjørner
    r = 3.0
    edge = pcbnew.Edge_Cuts
    def seg(a, b):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(V(*a)); s.SetEnd(V(*b)); s.SetLayer(edge); s.SetWidth(mm(0.1))
        board.Add(s)
    def arc(c, start, mid, end):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_ARC)
        s.SetArcGeometry(V(*start), V(*mid), V(*end)); s.SetLayer(edge); s.SetWidth(mm(0.1))
        board.Add(s)
    x1, y1, x2, y2 = X0, Y0, X0 + W, Y0 + H
    k = r * (1 - 0.70710678)
    seg((x1 + r, y1), (x2 - r, y1)); seg((x2, y1 + r), (x2, y2 - r))
    seg((x2 - r, y2), (x1 + r, y2)); seg((x1, y2 - r), (x1, y1 + r))
    arc(None, (x2 - r, y1), (x2 - k, y1 + k), (x2, y1 + r))
    arc(None, (x2, y2 - r), (x2 - k, y2 - k), (x2 - r, y2))
    arc(None, (x1 + r, y2), (x1 + k, y2 - k), (x1, y2 - r))
    arc(None, (x1, y1 + r), (x1 + k, y1 + k), (x1 + r, y1))

    # Silketrykk: tittel og HV-advarsel
    def silk(t, x, y, size=1.5, layer=pcbnew.F_SilkS):
        tx = pcbnew.PCB_TEXT(board)
        tx.SetText(t); tx.SetPosition(V(x, y)); tx.SetLayer(layer)
        if layer == pcbnew.B_SilkS:
            tx.SetMirrored(True)
        tx.SetTextSize(V(size, size)); tx.SetTextThickness(mm(size * 0.15))
        board.Add(tx)
    silk("NIXIE-KLOKKE v1.0", MID, Y0 + 3, 1.5)
    silk("github.com/dagare/nixie-clock", MID, Y0 + H - 2.5, 1.0)
    silk("! 170 V !", TUBE_X[2] + 17, Y0 + 15, 1.0, pcbnew.B_SilkS)
    silk("NIXIE-KLOKKE v1.0", MID, Y0 + H - 2.5, 1.0, pcbnew.B_SilkS)

    add_edge_keepout(board)
    board.Save(PCB)
    set_black_mask()
    set_models()
    write_netclasses()
    print(f"Plasserte {len(fps)} fotavtrykk, {len(netobj)} nett → {PCB}")


STACKUP = """(stackup
\t\t\t(layer "F.SilkS" (type "Top Silk Screen") (color "White"))
\t\t\t(layer "F.Paste" (type "Top Solder Paste"))
\t\t\t(layer "F.Mask" (type "Top Solder Mask") (color "Black") (thickness 0.01))
\t\t\t(layer "F.Cu" (type "copper") (thickness 0.035))
\t\t\t(layer "dielectric 1" (type "prepreg") (thickness 0.2104) (material "FR4") (epsilon_r 4.4) (loss_tangent 0.02))
\t\t\t(layer "In1.Cu" (type "copper") (thickness 0.0152))
\t\t\t(layer "dielectric 2" (type "core") (thickness 1.065) (material "FR4") (epsilon_r 4.6) (loss_tangent 0.02))
\t\t\t(layer "In2.Cu" (type "copper") (thickness 0.0152))
\t\t\t(layer "dielectric 3" (type "prepreg") (thickness 0.2104) (material "FR4") (epsilon_r 4.4) (loss_tangent 0.02))
\t\t\t(layer "B.Cu" (type "copper") (thickness 0.035))
\t\t\t(layer "B.Mask" (type "Bottom Solder Mask") (color "Black") (thickness 0.01))
\t\t\t(layer "B.Paste" (type "Bottom Solder Paste"))
\t\t\t(layer "B.SilkS" (type "Bottom Silk Screen") (color "White"))
\t\t\t(copper_finish "ENIG")
\t\t\t(dielectric_constraints no)
\t\t)"""


def set_black_mask():
    """4-lags stackup (1,6 mm), sort loddemaske, hvitt silketrykk, ENIG (skrives rett i fila)."""
    t = open(PCB, encoding="utf-8").read()
    if "(stackup" in t:
        a = t.index("(stackup")
        depth, i = 0, a
        while True:
            if t[i] == "(":
                depth += 1
            elif t[i] == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        t = t[:a] + STACKUP + t[i + 1:]
    else:
        t = t.replace("(setup", "(setup\n\t\t" + STACKUP, 1)
    open(PCB, "w", encoding="utf-8").write(t)


MODEL_OVERRIDE = {
    # Rørene viser «12:34» i 3D-bildene
    **{f"N{i}": "${KIPRJMOD}/3dmodels/IN-14_%d.wrl" % i for i in range(1, 5)},
    # RV-3032 (samme C7-hus som RV-3028) og GT-USB-7051A: KiCad-biblioteket har ingen 3D-modell
    "U8": "${KIPRJMOD}/3dmodels/RV-3028-C7.wrl",
    "J1": "${KIPRJMOD}/3dmodels/USB_C_Vertical_GT-USB-7051A.wrl",
    # Superkondensatoren er en flat knappecelle, ikke en høy elektrolytt som fotavtrykket viser
    "C23": "${KIPRJMOD}/3dmodels/Supercap_Coin_D13.5mm_P5.00mm.wrl",
}


def set_models():
    """Bytter 3D-modell for enkelte fotavtrykk (Python-API-et gir bare kopier av modellene)."""
    t = open(PCB, encoding="utf-8").read()
    out, pos = [], 0
    for m in re.finditer(r'\n\t\(footprint "', t):
        out.append(t[pos:m.start()])
        pos = m.start()
    out.append(t[pos:])
    for i, block in enumerate(out):
        r = re.search(r'\(property "Reference" "([^"]+)"', block)
        if r and r.group(1) in MODEL_OVERRIDE:
            out[i] = re.sub(r'\(model "[^"]*"', '(model "%s"' % MODEL_OVERRIDE[r.group(1)], block, count=1)
    open(PCB, "w", encoding="utf-8").write("".join(out))


HV_PATTERNS = ("+170V", "/ANODE*", "/HV_SW", "/HV_FB1", "/HV_FB2", "/HV_FB3", "/HV_MAAL1", "/HV_MAAL2")
POWER_PATTERNS = ("VBUS", "/VBUS_IN", "+3V3", "+5V", "/SW_3V3", "/HV_ISENSE")
# Høyspenning og forsyninger ligger bare på de ytre lagene; signalene på de indre.
HV_POWER_LAYERS = ("F.Cu", "B.Cu")


def write_netclasses():
    pro = json.load(open(PRO))
    base = {"bus_width": 12, "clearance": 0.2, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
            "diff_pair_width": 0.2, "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1,
            "pcb_color": "rgba(0, 0, 0, 0.000)", "priority": 2147483647,
            "schematic_color": "rgba(0, 0, 0, 0.000)", "track_width": 0.25, "via_diameter": 0.6,
            "via_drill": 0.3, "wire_width": 6}
    classes = [dict(base, name="Default"),
               dict(base, name="Power", track_width=0.4, clearance=0.2, via_diameter=0.6, via_drill=0.3, priority=1),
               dict(base, name="GND", track_width=0.5, clearance=0.2, via_diameter=0.8, via_drill=0.4, priority=1),
               dict(base, name="HV", track_width=0.4, clearance=0.8, via_diameter=0.8, via_drill=0.4, priority=0)]
    # Forsyningene er strømsymboler i skjemaet (globale nett uten skråstrek: +170V, VBUS …); andre
    # nett har skråstrek foran (/ANODE1 osv.). Nodene i delerne har egne labels (HV_FB1–3,
    # HV_MAAL1–2). NB: `kicad-cli sch upgrade` migrerer mønstrene (setter «/» foran alle), så
    # gen_schematic.py kaller denne funksjonen etter oppgraderingen.
    # HV og Power rutes bare på F.Cu og B.Cu (se HV_POWER_LAYERS og route()).
    patterns = [{"netclass": "HV", "pattern": p} for p in HV_PATTERNS]
    patterns += [{"netclass": "Power", "pattern": p} for p in POWER_PATTERNS]
    patterns.append({"netclass": "GND", "pattern": GND})
    ns = pro.setdefault("net_settings", {})
    ns["classes"] = classes
    ns["netclass_patterns"] = patterns
    ns.setdefault("meta", {"version": 4})
    json.dump(pro, open(PRO, "w"), indent=2)


# ---------------------------------------------------------------------------
# Ruting
# ---------------------------------------------------------------------------
# Sporkostnad per lag for Freerouting: indre lag er tre ganger billigere enn ytre,
# så signalene havner på In1/In2 og F/B mest brukes til å nå padene.
LAYER_COSTS = (("F.Cu", True, 3.0, 4.5), ("In1.Cu", True, 1.0, 1.3),
               ("In2.Cu", False, 1.0, 1.3), ("B.Cu", False, 3.0, 4.5))


def patch_dsn(path, board):
    """GND-sonene skal ikke inn som plan (de ville sperret lagene), og GND/Power rutes
    0,3 mm brede i Freerouting: 0,4/0,5 mm får ikke plass mellom 0,5 mm-pitch-pads.
    Freerouting holder bare vanlig klaring til NPTH-hull, så hvert NPTH-hull får en
    keepout-sirkel på alle lag (kobber–kant 0,5 mm minus de 0,2 mm Freerouting selv holder)."""
    s = open(path).read()
    ko = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                c = pad.GetPosition()
                d = round((max(pcbnew.ToMM(pad.GetDrillSize().x), pcbnew.ToMM(pad.GetDrillSize().y)) + 2 * 0.3) * 1000)
                for lay in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
                    ko.append(f'    (keepout "" (circle {lay} {d} {round(pcbnew.ToMM(c.x) * 1000)} {round(-pcbnew.ToMM(c.y) * 1000)}))\n')
    # Striper langs kortkanten: Freerouting holder bare 0,2 mm til kanten (KiCad krever 0,4).
    bb = board.GetBoardEdgesBoundingBox()
    x0, y0, x1, y1 = (round(pcbnew.ToMM(v) * 1000) for v in (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom()))
    e = 350  # µm inn fra kanten, + 0,2 mm klaring i Freerouting
    for lay in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
        for ax, ay, bx, by in ((x0 - 1000, y0 - 1000, x1 + 1000, y0 + e), (x0 - 1000, y1 - e, x1 + 1000, y1 + 1000),
                               (x0 - 1000, y0 - 1000, x0 + e, y1 + 1000), (x1 - e, y0 - 1000, x1 + 1000, y1 + 1000)):
            ko.append(f'    (keepout "" (rect {lay} {ax} {-by} {bx} {-ay}))\n')
    # Sonene uten GND-flate i rørene (add_tube_keepouts) forbyr bare kobberflate, men KiCad
    # eksporterer dem som vanlige keepout-er og sperrer da rørpinnene for alle spor: fjern dem.
    for z in board.Zones():
        if z.GetIsRuleArea() and z.GetZoneName().startswith("INGEN_GND"):
            p0 = z.Outline().COutline(0).CPoint(0)
            x, y = round(pcbnew.ToMM(p0.x) * 1000), round(-pcbnew.ToMM(p0.y) * 1000)
            s = re.sub(r'    \(keepout "" \(polygon \S+ 0\s+%d %d\s.*?\)\)\n' % (x, y), "", s, flags=re.S)
    s = s.replace('    (via "Via[0-3]_', "".join(ko) + '    (via "Via[0-3]_', 1)
    s = re.sub(r"\n    \(plane /GND \(polygon [^)]*\)\)", "", s)
    s = re.sub(r"(\(class (?:GND|Power) .*?\(width )\d+", r"\g<1>300", s, flags=re.S)
    # Høyspenning (HV) og forsyninger (Power) bare på de ytre lagene; signalene får de indre.
    for k in ("HV", "Power"):
        m = re.search(r'\(class %s .*?\(use_via "[^"]+"\)' % k, s, re.S)
        if m:
            s = s[:m.end()] + " (use_layer %s)" % " ".join(HV_POWER_LAYERS) + s[m.end():]
    open(path, "w").write(s)


def freerouting_home():
    """Egen «hjemmemappe» for Freerouting med lagkostnadene, så brukerens egen
    ~/.config/freerouting/freerouting.json ikke røres. (Freerouting 2.x forkaster hele
    DSN-en hvis den inneholder autoroute_settings, så kostnadene må gis slik.)"""
    home = os.path.join(TMP, "nixie-freerouting-home")
    os.makedirs(os.path.join(home, ".config", "freerouting"), exist_ok=True)
    cfg = {"gui": {"enabled": False},
           "profile": {"allow_telemetry": False},
           "usage_and_diagnostic_data": {"disable_analytics": True},
           "router": {"scoring": {"via_costs": 10},
                      "layers": [{"name": n, "routable": True, "preferred_direction_horizontal": h,
                                  "preferred_direction_trace_cost": c, "undesired_direction_trace_cost": u}
                                 for n, h, c, u in LAYER_COSTS]}}
    json.dump(cfg, open(os.path.join(home, ".config", "freerouting", "freerouting.json"), "w"), indent=2)
    return home


def usb_prerute(board):
    """Alle utganger fra J1 (GT-USB-7051), lagt for hånd og låst før Freerouting.

    Padene står i to rader med 0,79 mm pitch. Rett utenfor radene sitter skjermpadene (S1)
    og fotavtrykkets keepout på B.Cu (y 72,3-73,9), så det er bare fire smale «vinduer» ut:
    over og under keepout-en på hver side. Ingen via-in-pad, 0,2 mm spor og klaring:
      * D- (A7-B7) går diagonalt mellom radene og ut fra A7 i vinduet oppe til høyre.
      * D+ går ut fra A6 (nede til høyre) og fra B6 (oppe til venstre); Freerouting kobler dem.
      * VBUS: A9-B4 og A4-B9 er koblet over mellom radene. A9 går ut oppe til høyre,
        B9 til en via nede til venstre.
      * CC1 går ut nede til høyre, CC2 oppe til venstre.
      * Hver GND-pad går rett til nærmeste skjermpad (gjennomgående, alle lag)."""
    f = board.FindFootprintByReference("J1")
    if f is None:
        return
    pads = {p.GetNumber(): (pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)) for p in f.Pads()}
    if abs(pads["A6"][0] - 233.0) > 0.01 or abs(pads["A6"][1] - 73.5) > 0.01:
        raise SystemExit("J1 er flyttet: oppdater koordinatene i usb_prerute()")
    net = {n: board.FindNet(n) for n in ("/USB_DP", "/USB_DM", "/VBUS_IN", "/CC1", "/CC2", GND)}

    def seg(n, pts, layer=pcbnew.B_Cu, w=0.2):
        for a, b in zip(pts, pts[1:]):
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(V(*a)); t.SetEnd(V(*b)); t.SetWidth(mm(w))
            t.SetLayer(layer); t.SetNet(net[n]); t.SetLocked(True)
            board.Add(t)

    def via(n, x, y):
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(V(x, y)); v.SetWidth(mm(0.5)); v.SetDrill(mm(0.3))
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(net[n]); v.SetLocked(True)
        board.Add(v)

    # D-: diagonalt A7 -> B7, og ut fra A7 oppe til høyre
    seg("/USB_DM", [(233.0, 72.71), (232.55, 72.71), (231.76, 73.5), (231.48, 73.5)])
    seg("/USB_DM", [(233.0, 72.71), (233.8, 72.71), (233.8, 72.17), (235.1, 72.17)])
    via("/USB_DM", 235.1, 72.17)
    # D+: A6 ut nede til høyre, B6 ut oppe til venstre
    seg("/USB_DP", [(233.0, 73.5), (233.8, 73.5), (233.8, 74.02), (235.2, 74.02)])
    via("/USB_DP", 235.2, 74.02)
    seg("/USB_DP", [(231.48, 72.71), (230.68, 72.71), (230.68, 72.17), (229.2, 72.17)])
    via("/USB_DP", 229.2, 72.17)
    # VBUS: koblet over mellom radene, ut oppe til høyre (A9) og nede til venstre (B9)
    seg("/VBUS_IN", [(231.48, 71.13), (233.0, 71.13)], w=0.25)
    seg("/VBUS_IN", [(231.48, 75.08), (233.0, 75.08)], w=0.25)
    seg("/VBUS_IN", [(233.0, 71.13), (233.5, 71.13), (233.85, 71.55), (235.1, 71.55), (235.3, 71.4)])
    via("/VBUS_IN", 235.3, 71.4)
    seg("/VBUS_IN", [(231.48, 75.08), (230.98, 75.08), (230.48, 74.36)], w=0.25)
    via("/VBUS_IN", 230.48, 74.36)
    # CC1 nede til høyre, CC2 oppe til venstre
    seg("/CC1", [(233.0, 74.29), (233.5, 74.29), (233.81, 74.6), (236.0, 74.6)])
    via("/CC1", 236.0, 74.6)
    seg("/CC2", [(231.48, 71.92), (231.2, 71.92), (230.84, 71.56), (228.6, 71.56)])
    via("/CC2", 228.6, 71.56)
    # GND-padene rett til skjermpadene
    seg(GND, [(233.0, 70.34), (233.5, 70.34), (234.39, 70.69)], w=0.25)
    seg(GND, [(231.48, 70.34), (230.98, 70.34), (230.09, 70.69)], w=0.25)
    seg(GND, [(233.0, 75.87), (233.5, 75.87), (234.39, 75.49)], w=0.25)
    seg(GND, [(231.48, 75.87), (230.98, 75.87), (230.09, 75.49)], w=0.25)


def route():
    jar = os.environ.get("FREEROUTING_JAR")
    if not jar:
        raise SystemExit("Sett FREEROUTING_JAR=/sti/til/freerouting.jar")
    board = pcbnew.LoadBoard(PCB)
    if not board.GetTracks():
        usb_prerute(board)
        print("GND-fanout:", gnd_fanout(board, board.FindNet(GND)), "vias")
    dsn, ses = os.path.join(TMP, "nixie.dsn"), os.path.join(TMP, "nixie.ses")
    if not pcbnew.ExportSpecctraDSN(board, dsn):
        raise SystemExit("DSN-eksport feilet")
    patch_dsn(dsn, board)
    passes = os.environ.get("FR_PASSES", "100")
    java = os.environ.get("JAVA", "java")  # Freerouting 2.5 krever Java 25
    extra = os.environ.get("FR_ARGS", "").split()
    subprocess.run([java, "-Xmx" + os.environ.get("FR_XMX", "6g"), "-Duser.home=" + freerouting_home(),
                    "-jar", jar, "-de", dsn, "-do", ses, "--router.autorouter.max_passes=" + passes,
                    "--gui.enabled=false",
                    # GND rutes ikke: padene har fanout-vias, og flatene på alle lag kobler dem i finish()
                    "--router.autorouter.ignore_net_classes=GND", *extra], check=True)
    if not pcbnew.ImportSpecctraSES(board, ses):
        raise SystemExit("SES-import feilet")
    board.Save(PCB)
    print("Rutet:", len(board.GetTracks()), "spor/vias")


def add_gnd_zone(board, gnd, layer, name, m=0.6):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(gnd)
    z.SetZoneName(name)
    z.SetLocalClearance(mm(0.3))
    z.SetMinThickness(mm(0.25))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)   # se set_pad_connections()
    o = z.Outline()
    o.NewOutline()
    for x, y in ((X0 + m, Y0 + m), (X0 + W - m, Y0 + m), (X0 + W - m, Y0 + H - m), (X0 + m, Y0 + H - m)):
        o.Append(mm(x), mm(y))
    board.Add(z)


def finish():
    board = pcbnew.LoadBoard(PCB)
    sync_with_schematic(board)
    gnd = board.FindNet(GND)
    have = {z.GetZoneName() for z in board.Zones()}
    for layer, name in ((pcbnew.F_Cu, "GND_F"), (pcbnew.B_Cu, "GND_B"), (pcbnew.In1_Cu, "GND_IN1"),
                        (pcbnew.In2_Cu, "GND_IN2")):
        if name not in have:  # gjenbruk (å fjerne soner via Python-API-et krasjer KiCad 9)
            add_gnd_zone(board, gnd, layer, name)
    e = drop_edge_violations(board)
    KEEPOUTS.clear()
    for fp in board.GetFootprints():
        for z in fp.Zones():
            if z.GetIsRuleArea():
                KEEPOUTS.append(z.Outline())
    bad = [t for t in board.GetTracks() if t.IsLocked() and
           (in_keepout(pcbnew.ToMM(t.GetStart().x), pcbnew.ToMM(t.GetStart().y)) or
            in_keepout(pcbnew.ToMM(t.GetEnd().x), pcbnew.ToMM(t.GetEnd().y)))]
    for t in bad:
        board.Delete(t)
    set_pad_connections(board, gnd)
    add_tube_keepouts(board, gnd)
    add_pin_ring_keepouts(board)
    # GND er rutet av Freerouting som et vanlig nett; flatene på alle fire lag kommer i tillegg.
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    n = stitch_vias(board, gnd)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(PCB)
    set_models()
    print(f"GND: {n} sømme-vias; {e} spor for nær kanten fjernet; lagret")


def set_pad_connections(board, gnd):
    """Termiske eiker på alle pads mot GND-flatene, både SMD og hullmonterte: padene varmes jevnt
    ved lodding og blir enklere å lodde om for hånd. Unntak: de eksponerte padene under U1 og U4
    (QFN/MSE), som skal ha hel forbindelse for å lede varme ut i flatene, og GND-pinnene på U1
    (QFN med 0,5 mm pinneavstand: det er ikke plass til eiker mellom pinnene)."""
    for z in board.Zones():
        if z.GetZoneName().startswith("GND"):
            z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    for ref, num in EXPOSED_PADS:
        for pad in board.FindFootprintByReference(ref).Pads():
            if pad.GetNumber() == num or (ref == "U1" and pad.GetNetCode() == gnd.GetNetCode()):
                pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)


EXPOSED_PADS = [("U1", "25"), ("U4", "11")]


def add_tube_keepouts(board, gnd):
    """Ingen GND-flate innenfor rørene, på noen lag: pinnene går opp mot 170 V (anoden, og katoder
    som er av flyter høyt), så det blir lengre krypeavstand og mindre kapasitans på katodene.
    Spor og vias er fortsatt lov. Løse GND-vias (sømming) innenfor sirkelen fjernes."""
    have = {z.GetZoneName() for z in board.Zones()}
    r = TUBE_D / 2
    for i in range(1, 5):
        c = board.FindFootprintByReference(f"N{i}").GetPosition()
        cx, cy = pcbnew.ToMM(c.x), pcbnew.ToMM(c.y)
        name = f"INGEN_GND_N{i}"
        if name not in have:
            z = pcbnew.ZONE(board)
            z.SetIsRuleArea(True)
            z.SetZoneName(name)
            ls = pcbnew.LSET()
            for layer in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
                ls.AddLayer(layer)
            z.SetLayerSet(ls)
            z.SetDoNotAllowZoneFills(True)
            z.SetDoNotAllowTracks(False); z.SetDoNotAllowVias(False)
            z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
            o = z.Outline(); o.NewOutline()
            for k in range(48):
                a = 2 * math.pi * k / 48
                o.Append(V(cx + r * math.cos(a), cy + r * math.sin(a)))
            board.Add(z)
        ends = set()
        for t in board.GetTracks():
            if t.GetClass() == "PCB_TRACK" and t.GetNetCode() == gnd.GetNetCode():
                ends |= {(t.GetStart().x, t.GetStart().y), (t.GetEnd().x, t.GetEnd().y)}
        for v in [t for t in board.GetTracks() if t.GetClass() == "PCB_VIA" and t.GetNetCode() == gnd.GetNetCode()
                  and math.hypot(pcbnew.ToMM(t.GetPosition().x) - cx, pcbnew.ToMM(t.GetPosition().y) - cy) < r + 0.5
                  and (t.GetPosition().x, t.GetPosition().y) not in ends]:
            board.Delete(v)


def add_pin_ring_keepouts(board, r=4.5):
    """Ingen spor eller via-er mellom rørbena, på noen lag: en sperresone innenfor pinnesirkelen
    (pinnene står på r = 5,5 mm, padradius 0,8 mm). Katodene går rett ut fra pinnene og ned til driverne."""
    have = {z.GetZoneName() for z in board.Zones()}
    for i in range(1, 5):
        name = f"INGEN_SPOR_N{i}"
        if name in have:
            continue
        c = board.FindFootprintByReference(f"N{i}").GetPosition()
        cx, cy = pcbnew.ToMM(c.x), pcbnew.ToMM(c.y)
        z = pcbnew.ZONE(board)
        z.SetIsRuleArea(True)
        z.SetZoneName(name)
        ls = pcbnew.LSET()
        for layer in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
            ls.AddLayer(layer)
        z.SetLayerSet(ls)
        z.SetDoNotAllowZoneFills(True)
        z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(True)
        z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
        o = z.Outline(); o.NewOutline()
        for k in range(48):
            a = 2 * math.pi * k / 48
            o.Append(V(cx + r * math.cos(a), cy + r * math.sin(a)))
        board.Add(z)


HV_NETS = re.compile(r"^(\+170V|/ANODE\d(_R)?|/HV_SW|/HV_FB[123]|/HV_MAAL[12])$")


def obstacles_of(board, gnd):
    """Alle spor, vias og pads som ikke er GND: (x1, y1, x2, y2, halv bredde) i mm.
    HV-nett får 0,6 mm ekstra (0,8 mm klaring i stedet for 0,2), og hull i GND-pads er med
    som små hindringer så nye vias holder hull-til-hull-avstand."""
    obs = []
    for t in board.GetTracks():
        if t.GetNetCode() == gnd.GetNetCode():
            continue
        w = pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu) if t.GetClass() == "PCB_VIA" else t.GetWidth())
        a, b = t.GetStart(), t.GetEnd()
        extra = 0.6 if HV_NETS.match(t.GetNetname()) else 0.0
        obs.append((pcbnew.ToMM(a.x), pcbnew.ToMM(a.y), pcbnew.ToMM(b.x), pcbnew.ToMM(b.y), w / 2 + extra))
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            c = pad.GetPosition()
            if pad.GetNetCode() == gnd.GetNetCode():
                if pad.HasHole():
                    r = max(pcbnew.ToMM(pad.GetDrillSize().x), pcbnew.ToMM(pad.GetDrillSize().y)) / 2
                    obs.append((pcbnew.ToMM(c.x), pcbnew.ToMM(c.y), pcbnew.ToMM(c.x), pcbnew.ToMM(c.y), r))
                continue
            bb = pad.GetBoundingBox()
            c = bb.GetCenter()
            rr = max(pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())) / 2
            if HV_NETS.match(pad.GetNetname()):
                rr += 0.6
            obs.append((pcbnew.ToMM(c.x), pcbnew.ToMM(c.y), pcbnew.ToMM(c.x), pcbnew.ToMM(c.y), rr))
    return obs


def seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


KEEPOUTS = []  # forbudte soner (f.eks. antennen på nRF-modulen), fylles av gnd_fanout


def in_keepout(x, y, r=0.0):
    for poly in KEEPOUTS:
        for dx, dy in ((0, 0), (r, 0), (-r, 0), (0, r), (0, -r)):
            if poly.Contains(V(x + dx, y + dy)):
                return True
    return False


def is_free(obs, x, y, r):
    inside = X0 + 1.0 < x < X0 + W - 1.0 and Y0 + 1.0 < y < Y0 + H - 1.0
    return inside and not in_keepout(x, y, r) and \
        all(seg_dist(x, y, x1, y1, x2, y2) > r + r_ for x1, y1, x2, y2, r_ in obs)


def gnd_fanout(board, gnd, via_d=0.6, drill=0.3, track_w=0.3):
    """Kort stubb + via fra hver GND-SMD-pad (topp eller bunn) til GND-flatene på de andre lagene.
    Pads som allerede har en fanout (låst spor som starter i padden) hoppes over."""
    obs = obstacles_of(board, gnd)
    KEEPOUTS.clear()
    for z in list(board.Zones()) + [z for fp in board.GetFootprints() for z in fp.Zones()]:
        if z.GetIsRuleArea():
            KEEPOUTS.append(z.Outline())
    done_at = {(t.GetStart().x, t.GetStart().y) for t in board.GetTracks()
               if t.IsLocked() and t.GetClass() == "PCB_TRACK" and t.GetNetCode() == gnd.GetNetCode()}
    n = 0
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetCode() != gnd.GetNetCode() or pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                continue
            layer = pcbnew.F_Cu if pad.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu
            c = pad.GetPosition()
            if (c.x, c.y) in done_at:
                continue
            cx, cy = pcbnew.ToMM(c.x), pcbnew.ToMM(c.y)
            bb = pad.GetBoundingBox()
            half = max(pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())) / 2
            for dist in (half + 0.7, half + 1.2, half + 1.8):
                done = False
                for k in range(16):
                    a = 2 * math.pi * k / 16
                    vx, vy = cx + dist * math.cos(a), cy + dist * math.sin(a)
                    mx, my = (cx + vx) / 2, (cy + vy) / 2
                    if is_free(obs, vx, vy, via_d / 2 + 0.25) and is_free(obs, mx, my, track_w / 2 + 0.25):
                        v = pcbnew.PCB_VIA(board)
                        v.SetPosition(V(vx, vy)); v.SetWidth(mm(via_d)); v.SetDrill(mm(drill))
                        v.SetNet(gnd); v.SetLocked(True)
                        board.Add(v)
                        t = pcbnew.PCB_TRACK(board)
                        t.SetStart(c); t.SetEnd(V(vx, vy)); t.SetWidth(mm(track_w))
                        t.SetLayer(layer); t.SetNet(gnd); t.SetLocked(True)
                        board.Add(t)
                        obs.append((vx, vy, vx, vy, via_d / 2))
                        n += 1
                        done = True
                        break
                if done:
                    break
    return n


def drop_edge_violations(board, margin=0.5):
    """Fjerner spor som ligger nærmere kortkanten enn `margin` (blir ukoblede i stedet for DRC-feil)."""
    bad = []
    for t in board.GetTracks():
        if t.GetClass() != "PCB_TRACK" or t.IsLocked():
            continue
        hw = pcbnew.ToMM(t.GetWidth()) / 2
        for p in (t.GetStart(), t.GetEnd()):
            x, y = pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)
            if min(x - X0, X0 + W - x, y - Y0, Y0 + H - y) < margin + hw:
                bad.append(t)
                break
    for t in bad:
        board.Delete(t)
    return len(bad)


def stitch_vias(board, gnd, pitch=5.0, via_d=0.6, drill=0.3):
    """Vias mellom GND-flatene der begge lag har fylt GND med god margin."""
    polys = {z.GetLayer(): z.GetFilledPolysList(z.GetLayer()) for z in board.Zones()
             if z.GetZoneName().startswith("GND")}
    if len(polys) < 2:
        return 0
    # Hindringer: alle spor, vias og pads som ikke er GND (på alle lag)
    obstacles = []
    for t in board.GetTracks():
        if t.GetNetCode() == gnd.GetNetCode():
            continue
        w = pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu) if t.GetClass() == "PCB_VIA" else t.GetWidth())
        a, b = t.GetStart(), t.GetEnd()
        obstacles.append((pcbnew.ToMM(a.x), pcbnew.ToMM(a.y), pcbnew.ToMM(b.x), pcbnew.ToMM(b.y), w / 2))
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetCode() == gnd.GetNetCode():
                continue
            bb = pad.GetBoundingBox()
            c = bb.GetCenter()
            rr = max(pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())) / 2
            obstacles.append((pcbnew.ToMM(c.x), pcbnew.ToMM(c.y), pcbnew.ToMM(c.x), pcbnew.ToMM(c.y), rr))

    def seg_dist(px, py, x1, y1, x2, y2):
        dx, dy = x2 - x1, y2 - y1
        L = dx * dx + dy * dy
        t = 0.0 if L == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L))
        return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

    # Alle hull (vias og pads, også GND) med radius: nye vias må holde hull-til-hull-avstand
    holes = [(pcbnew.ToMM(t.GetPosition().x), pcbnew.ToMM(t.GetPosition().y), pcbnew.ToMM(t.GetDrill()) / 2)
             for t in board.GetTracks() if t.GetClass() == "PCB_VIA"]
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.HasHole():
                c = pad.GetPosition()
                holes.append((pcbnew.ToMM(c.x), pcbnew.ToMM(c.y),
                              max(pcbnew.ToMM(pad.GetDrillSize().x), pcbnew.ToMM(pad.GetDrillSize().y)) / 2))

    def free(x, y):
        need = via_d / 2 + 0.8  # romslig: også nok for HV-klassen
        return (all(seg_dist(x, y, x1, y1, x2, y2) > need + r_ for x1, y1, x2, y2, r_ in obstacles)
                and all(math.hypot(x - hx, y - hy) > drill / 2 + hr + 0.5 for hx, hy, hr in holes))

    r = via_d / 2 + 0.35
    ring = [(0, 0)] + [(r * dx, r * dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1),
                                                        (0.7, 0.7), (-0.7, 0.7), (0.7, -0.7), (-0.7, -0.7))]
    n = 0
    y = Y0 + 2.5
    while y < Y0 + H - 2.5:
        x = X0 + 2.5
        while x < X0 + W - 2.5:
            # Fylt GND rundt viaen på minst tre av de fire lagene (signaler går også på de indre lagene)
            ok = free(x, y) and sum(all(p.Contains(V(x + dx, y + dy)) for dx, dy in ring)
                                    for p in polys.values()) >= 3
            if ok:
                v = pcbnew.PCB_VIA(board)
                v.SetPosition(V(x, y))
                v.SetWidth(mm(via_d))
                v.SetDrill(mm(drill))
                v.SetNet(gnd)
                v.SetLocked(True)  # kjennetegn for sømme-vias (fjernes ved ny kjøring)
                board.Add(v)
                n += 1
            x += pitch
        y += pitch
    return n


def snu():
    """Speilvender hele det ferdige kortet om midtlinjen (x = MID): alle deler havner på toppen og
    rørene på undersiden. Kortet monteres opp ned i klokka, så sett fra rørsiden er alt som før.
    Koordinatene ellers i denne fila (FIXED, MANUELL, usb_prerute osv.) gjelder kortet *før* snu:
    kjør place → route → finish → snu. F.Cu og B.Cu bytter plass; In1 og In2 blir der de er."""
    board = pcbnew.LoadBoard(PCB)
    if board.FindFootprintByReference("N1").IsFlipped():
        raise SystemExit("Kortet er allerede snudd")
    c = V(MID, TUBE_Y)
    items = list(board.GetFootprints()) + list(board.GetTracks()) + list(board.Zones()) + list(board.GetDrawings())
    for it in items:
        it.Flip(c, pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    # sonenavnene følger laget
    bytt = {"GND_F": "GND_B", "GND_B": "GND_F"}
    for z in board.Zones():
        if z.GetZoneName() in bytt:
            z.SetZoneName(bytt[z.GetZoneName()])
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(PCB)
    print(f"Snudd: {len(items)} objekter speilet om x = {MID}")


# Padnavn som er endret i KiCad-biblioteket (gammelt → nytt). KiCad 10: skjermpadene på USB-C heter SH.
PAD_RENAME = {"S1": "SH"}


def fotavtrykk():
    """Bytter fotavtrykk som avviker fra biblioteket (DRC: lib_footprint_mismatch) med bibliotekets
    versjon. Plassering, side, nett, padinnstillinger, referanse-/verditekst og 3D-modell beholdes."""
    board = pcbnew.LoadBoard(PCB)
    libs = {}
    n = 0
    for old in list(board.GetFootprints()):
        fpid = old.GetFPID()
        lib, name = fpid.GetLibNickname().wx_str(), fpid.GetLibItemName().wx_str()
        if lib == "nixie":
            continue
        new = load_fp(f"{lib}:{name}")
        if not old.FootprintNeedsUpdate(new):
            continue
        ref = old.GetReference()
        board.Add(new)   # Flip krasjer i KiCad 10 hvis fotavtrykket ikke ligger på et kort
        if old.IsFlipped():
            new.Flip(new.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        new.SetOrientation(old.GetOrientation())
        new.SetPosition(old.GetPosition())
        if new.IsFlipped() != old.IsFlipped():
            raise SystemExit(f"{ref}: feil side")
        new.SetReference(ref)
        new.SetValue(old.GetValue())
        new.SetPath(old.GetPath())
        new.SetLocked(old.IsLocked())
        new.SetExcludedFromBOM(old.IsExcludedFromBOM())
        new.SetAttributes(old.GetAttributes())
        for f in ("Reference", "Value"):
            a, b = getattr(old, f)(), getattr(new, f)()
            b.SetLayer(a.GetLayer()); b.SetPosition(a.GetPosition()); b.SetTextAngle(a.GetTextAngle())
            b.SetVisible(a.IsVisible()); b.SetMirrored(a.IsMirrored())
            b.SetTextSize(a.GetTextSize()); b.SetTextThickness(a.GetTextThickness())
            b.SetHorizJustify(a.GetHorizJustify()); b.SetVertJustify(a.GetVertJustify())
        # padene: samme nummer (etter PAD_RENAME) og nærmeste posisjon
        olds = list(old.Pads())
        for p in new.Pads():
            cand = [q for q in olds if PAD_RENAME.get(q.GetNumber(), q.GetNumber()) == p.GetNumber()]
            if not cand:
                continue
            q = min(cand, key=lambda q: (q.GetPosition() - p.GetPosition()).EuclideanNorm())
            d = pcbnew.ToMM((q.GetPosition() - p.GetPosition()).EuclideanNorm())
            if d > 0.1:
                raise SystemExit(f"{ref} pad {p.GetNumber()}: flyttet {d:.2f} mm i biblioteket")
            if d > 0.001:
                print(f"  {ref} pad {p.GetNumber()}: flyttet {d:.3f} mm (sjekk DRC)")
            olds.remove(q)
            p.SetNet(q.GetNet())
            p.SetLocalZoneConnection(q.GetLocalZoneConnection())
        if olds:
            raise SystemExit(f"{ref}: pads uten motstykke: {[q.GetNumber() for q in olds]}")
        board.Delete(old)
        n += 1
        print(f"  {ref}: {lib}:{name} oppdatert")
    board.Save(PCB)
    set_models()
    print(f"{n} fotavtrykk oppdatert fra biblioteket")


if __name__ == "__main__":
    {"place": place, "route": route, "finish": finish, "snu": snu, "fotavtrykk": fotavtrykk}[sys.argv[1] if len(sys.argv) > 1 else "place"]()
