"""Hvor KiCad-bibliotekene ligger (KiCad 10).

Rekkefølge: miljøvariablene KICAD10_SYMBOL_DIR / KICAD10_FOOTPRINT_DIR / KICAD10_3DMODEL_DIR,
så mappa ved siden av Python-tolken (AppImage: .../squashfs-root/bin/python3.11 →
.../squashfs-root/usr/share/kicad), og til slutt /usr/share/kicad.
"""
import os
import sys


def _share():
    cand = [os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(sys.executable))), "usr", "share", "kicad"),
            "/usr/share/kicad"]
    for c in cand:
        if os.path.isdir(os.path.join(c, "footprints")):
            return c
    return cand[-1]


SHARE = _share()
SYMDIR = os.environ.get("KICAD10_SYMBOL_DIR") or os.path.join(SHARE, "symbols")
FPDIR = os.environ.get("KICAD10_FOOTPRINT_DIR") or os.path.join(SHARE, "footprints")
MODELDIR = os.environ.get("KICAD10_3DMODEL_DIR") or os.path.join(SHARE, "3dmodels")


def symbol_lib_files(name):
    """Fila/filene til et symbolbibliotek: KiCad 10 har én mappe (.kicad_symdir) med én fil per
    symbol, eldre versjoner én .kicad_sym-fil."""
    d = os.path.join(SYMDIR, name + ".kicad_symdir")
    if os.path.isdir(d):
        return [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith(".kicad_sym")]
    return [os.path.join(SYMDIR, name + ".kicad_sym")]
