#!/usr/bin/env python3
"""Places the 2017 board's footprints from parts.py and writes their pad positions.

    kicad-python old_board_2017/kicad/tools/place.py [pads.json]

Writes old_board_2017/kicad/nixie-2017.kicad_pcb (outline, holes, footprints, no nets yet) and,
if a path is given, the pad positions in the photo frame (mm, seen from the front).
"""
import json
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from parts import PARTS, HOLES, W, H, LIB  # noqa: E402

KICAD_FP = os.environ.get("KICAD10_FOOTPRINT_DIR",
                          os.path.expanduser("~/.local/share/kicad10/squashfs-root/usr/share/kicad/footprints"))
OX, OY = 100.0, 100.0
PCB = os.path.join(PROJ, "nixie-2017.kicad_pcb")


def mm(v):
    return pcbnew.FromMM(v)


def pt(x, y):
    return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))


def load_fp(name):
    lib, fp = name.split(":")
    path = os.path.join(PROJ, f"{LIB}.pretty") if lib == LIB else os.path.join(KICAD_FP, f"{lib}.pretty")
    f = pcbnew.FootprintLoad(path, fp)
    if f is None:
        raise SystemExit(f"footprint not found: {name}")
    f.SetFPID(pcbnew.LIB_ID(lib, fp))
    return f


def place(board, ref, spec):
    fpname, value, x, y, rot, side = spec
    f = load_fp(fpname)
    f.SetReference(ref)
    f.SetValue(value)
    board.Add(f)
    f.SetPosition(pt(x, y))
    f.SetOrientationDegrees(rot)
    if side == "B":
        f.Flip(f.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    return f


def outline(board):
    corners = [(0, 0), (W, 0), (W, H), (0, H)]
    for (x0, y0), (x1, y1) in zip(corners, corners[1:] + corners[:1]):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(pt(x0, y0))
        s.SetEnd(pt(x1, y1))
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(mm(0.1))
        board.Add(s)
    for i, (x, y) in enumerate(HOLES):
        h = load_fp("MountingHole:MountingHole_3.2mm_M3")
        h.SetReference(f"H{i + 1}")
        board.Add(h)
        h.SetPosition(pt(x, y))


def main(pads_out=None):
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    outline(board)
    for ref, spec in PARTS.items():
        place(board, ref, spec)
    board.Save(PCB)
    print(f"Wrote {PCB}: {len(PARTS)} parts")
    if pads_out:
        pads = []
        for f in board.GetFootprints():
            for p in f.Pads():
                pos = p.GetPosition()
                pads.append({"ref": f.GetReference(), "pad": p.GetNumber(),
                             "x": round(pcbnew.ToMM(pos.x) - OX, 3), "y": round(pcbnew.ToMM(pos.y) - OY, 3),
                             "smd": p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD,
                             "side": "B" if f.IsFlipped() else "F"})
        json.dump(pads, open(pads_out, "w"), indent=0)
        print(f"Wrote {len(pads)} pads to {pads_out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
