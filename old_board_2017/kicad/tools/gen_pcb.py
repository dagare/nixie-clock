#!/usr/bin/env python3
"""Builds old_board_2017/kicad/nixie-2017.kicad_pcb from the reconstructed schematic.

    kicad-python old_board_2017/kicad/tools/gen_pcb.py place    # parts where they sit on the 2017 board, with nets
    kicad-python old_board_2017/kicad/tools/gen_pcb.py trace    # the 2017 copper, traced from the scans
    kicad-python old_board_2017/kicad/tools/gen_pcb.py finish   # GND pours, refill

The footprints sit where they were measured on the bare board (tools/parts.py). `trace` redraws the
original 2017 routing from the flatbed scans (tools/trace_scan.py; set SCAN_PYTHON to a Python with
numpy, scipy, opencv-python, scikit-image and Pillow). `route` instead routes the board anew with
fastroute (Freerouting-compatible); that was the first version and is kept for comparison.
"""
import json
import os
import subprocess
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(PROJ))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "hardware", "tools"))
import place as placer  # noqa: E402
from sexpr import find, find1, parse  # noqa: E402

NAME = "nixie-2017"
SCH = os.path.join(PROJ, NAME + ".kicad_sch")
PCB = os.path.join(PROJ, NAME + ".kicad_pcb")
PRO = os.path.join(PROJ, NAME + ".kicad_pro")
TMP = os.environ.get("TMPDIR", "/tmp")

POWER = ["+12V", "+5V", "Net-(U11-DC)"]         # ISENSE node: no label, KiCad names it
HV = ["+170V", "Net-(NX?-A)", "Net-(D1-A)"]   # anodes and the switch node


def mm(v):
    return pcbnew.FromMM(v)


def netlist():
    path = os.path.join(TMP, NAME + ".net")
    subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "-o", path, SCH],
                   check=True, capture_output=True)
    n = parse(open(path, encoding="utf-8").read())
    nets = {}
    for net in find(find1(n, "nets"), "net"):
        name = find1(net, "name")[1]
        for node in find(net, "node"):
            nets.setdefault(find1(node, "ref")[1], {})[find1(node, "pin")[1]] = name
    comps = {}
    for c in find(find1(n, "components"), "comp"):
        ds = find1(c, "datasheet")
        comps[find1(c, "ref")[1]] = (find1(c, "value")[1], ds[1] if ds and ds[1] != "~" else "")
    return nets, comps


def write_project():
    """Project file: net classes (fastroute takes widths and clearances from them)."""
    tpl = os.path.join(REPO, "hardware", "nixie-clock.kicad_pro")
    d = json.load(open(tpl))
    d["meta"]["filename"] = NAME + ".kicad_pro"
    base = dict(d["net_settings"]["classes"][0])
    base.update({"name": "Default", "clearance": 0.2, "track_width": 0.25, "via_diameter": 0.7,
                 "via_drill": 0.35, "priority": 2147483647})
    hv = dict(base, name="HV", clearance=0.6, track_width=0.4, priority=0)
    pw = dict(base, name="Power", track_width=0.6, priority=1)
    gnd = dict(base, name="GND", track_width=0.5, priority=2)
    d["net_settings"]["classes"] = [base, hv, pw, gnd]
    d["net_settings"]["netclass_patterns"] = ([{"netclass": "HV", "pattern": p} for p in HV] +
                                              [{"netclass": "Power", "pattern": p} for p in POWER] +
                                              [{"netclass": "GND", "pattern": "GND"}])
    d["net_settings"]["netclass_assignments"] = None
    rules = d["board"]["design_settings"]["rules"]
    rules.update({"min_copper_edge_clearance": 0.3, "min_clearance": 0.2, "min_track_width": 0.15,
                  "min_via_diameter": 0.6, "min_through_hole_diameter": 0.3, "min_hole_clearance": 0.25})
    d["sheets"] = [[d["sheets"][0][0], "Root"]] if d.get("sheets") else []
    d["boards"] = []
    json.dump(d, open(PRO, "w"), indent=2)


def place():
    write_project()
    placer.main()       # writes the board with outline, holes and footprints
    board = pcbnew.LoadBoard(PCB)
    nets, comps = netlist()
    missing = []
    for f in board.GetFootprints():
        ref = f.GetReference()
        if ref.startswith("H"):
            f.SetBoardOnly(True)
            continue
        if ref in comps:
            f.SetValue(comps[ref][0])
            f.SetField("Datasheet", comps[ref][1])
        pins = nets.get(ref)
        if pins is None:
            missing.append(ref)
            continue
        for p in f.Pads():
            name = pins.get(p.GetNumber())
            if not name:
                continue
            ni = board.FindNet(name)
            if ni is None:
                ni = pcbnew.NETINFO_ITEM(board, name)
                board.Add(ni)
            p.SetNet(ni)
    if missing:
        raise SystemExit(f"Not in the schematic: {missing}")
    unplaced = set(nets) - {f.GetReference() for f in board.GetFootprints()} - {"#FLG01"}
    unplaced = {r for r in unplaced if not r.startswith("#")}
    if unplaced:
        raise SystemExit(f"In the schematic but not placed: {sorted(unplaced)}")
    board.Save(PCB)
    print(f"Nets on {PCB}: {board.GetNetCount()}")


def route():
    board = pcbnew.LoadBoard(PCB)
    dsn, ses = os.path.join(TMP, NAME + ".dsn"), os.path.join(TMP, NAME + ".ses")
    if not pcbnew.ExportSpecctraDSN(board, dsn):
        raise SystemExit("DSN export failed")
    subprocess.run([os.environ.get("FASTROUTE", "fastroute"), "-de", dsn, "-do", ses,
                    "-mp", os.environ.get("FR_PASSES", "80"), "--max-time=" + os.environ.get("FR_TIME", "900"),
                    "--report=" + os.path.join(TMP, NAME + "-route.json")], check=True)
    if not pcbnew.ImportSpecctraSES(board, ses):
        raise SystemExit("SES import failed")
    board.Save(PCB)
    print("Routed:", len(board.GetTracks()), "tracks/vias")


def trace():
    """Place the parts again and add the 2017 routing traced from the scans."""
    place()                         # a fresh board: parts and nets, no copper yet
    board = pcbnew.LoadBoard(PCB)
    pads = []
    for f in board.GetFootprints():
        for p in f.Pads():
            pads.append({"ref": f.GetReference(), "num": p.GetNumber(), "x": p.GetPosition().x / 1e6,
                         "y": p.GetPosition().y / 1e6, "w": p.GetSize().x / 1e6, "h": p.GetSize().y / 1e6,
                         "tht": p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH, "net": p.GetNetname(),
                         "side": "B" if f.IsFlipped() else "F"})
    pj, tj = os.path.join(TMP, NAME + "-pads.json"), os.path.join(TMP, NAME + "-trace.json")
    json.dump(pads, open(pj, "w"))
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}   # not KiCad's Python paths
    subprocess.run([os.environ.get("SCAN_PYTHON", "python3"), os.path.join(HERE, "trace_scan.py"), pj, tj],
                   check=True, env=env)
    d = json.load(open(tj))

    def netof(name):
        if not name:
            return None
        ni = board.FindNet(name)
        return ni

    def vec(x, y):
        return pcbnew.VECTOR2I(mm(x), mm(y))
    layer = {"F": pcbnew.F_Cu, "B": pcbnew.B_Cu}
    n = 0
    for t in d["tracks"]:
        ni = netof(t["net"])
        for (ax, ay), (bx, by) in zip(t["pts"], t["pts"][1:]):
            if abs(ax - bx) < 1e-3 and abs(ay - by) < 1e-3:
                continue
            s = pcbnew.PCB_TRACK(board)
            s.SetStart(vec(ax, ay)); s.SetEnd(vec(bx, by))
            s.SetWidth(mm(t["w"])); s.SetLayer(layer[t["side"]])
            if ni:
                s.SetNet(ni)
            board.Add(s)
            n += 1
    for v in d["vias"]:
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(vec(v["x"], v["y"]))
        via.SetWidth(mm(0.7)); via.SetDrill(mm(0.35))
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        ni = netof(v["net"])
        if ni:
            via.SetNet(ni)
        board.Add(via)
    for i, a in enumerate(d["areas"]):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer[a["side"]])
        ni = netof(a["net"])
        if ni:
            z.SetNet(ni)
        z.SetZoneName(f"COPPER_{a['side']}{i}")
        z.SetAssignedPriority(10)
        o = z.Outline()
        o.NewOutline()
        for x, y in a["pts"]:
            o.Append(mm(x), mm(y))
        z.SetLocalClearance(mm(0.2))
        z.SetMinThickness(mm(0.2))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        board.Add(z)
    board.Save(PCB)
    print(f"Traced copper: {n} segments, {len(d['vias'])} vias, {len(d['areas'])} copper areas")


def add_zone(board, net, layer, name, m=0.4):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(net)
    z.SetZoneName(name)
    o = z.Outline()
    o.NewOutline()
    for x, y in ((m, m), (placer.W - m, m), (placer.W - m, placer.H - m), (m, placer.H - m)):
        o.Append(mm(placer.OX + x), mm(placer.OY + y))
    z.SetLocalClearance(mm(0.4))
    z.SetMinThickness(mm(0.25))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetThermalReliefGap(mm(0.4))
    z.SetThermalReliefSpokeWidth(mm(0.5))
    board.Add(z)


def finish():
    board = pcbnew.LoadBoard(PCB)
    gnd = board.FindNet("GND")
    # The router necks down to 0.125 mm at some pads: bring those stubs up to the 0.15 mm minimum.
    for t in board.GetTracks():
        if t.GetClass() == "PCB_TRACK" and t.GetWidth() < pcbnew.FromMM(0.15):
            t.SetWidth(pcbnew.FromMM(0.15))
    have = {z.GetZoneName() for z in board.Zones()}
    for layer, name in ((pcbnew.F_Cu, "GND_F"), (pcbnew.B_Cu, "GND_B")):
        if name not in have:
            add_zone(board, gnd, layer, name)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(PCB)
    print("Zones filled")


if __name__ == "__main__":
    {"place": place, "route": route, "trace": trace, "finish": finish}[sys.argv[1]]()
