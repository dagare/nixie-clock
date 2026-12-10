#!/usr/bin/env python3
"""Egne symboler og fotavtrykk som ikke finnes i KiCad-biblioteket.

* RV-3032-C7 (Micro Crystal RTC): samme hus (C7) og symbolgrafikk som RV-3028-C7 i KiCad, men
  annen pinnefordeling (Application Manual rev. 1.3, kap. 2.1):
  1 VBACKUP, 2 SDA, 3 INT, 4 EVI, 5 VSS, 6 VDD, 7 CLKOUT, 8 SCL.
* TPIC6B595 (TI): KiCad har bare TPIC6595, som har PGND på pinne 1 og 20. På TPIC6B595 er de NC.
* E73-2G4M08S1CX (Ebyte, nRF52840, IPEX-antenne): symbolgrafikken fra MDBT50Q-U1MV2 med
  E73-pinnenumrene (brukermanual, kap. 3). Pinner E73 ikke har (P0.11, P0.14, P0.16, P0.19,
  P0.21, P0.23, P0.25, P0.27, P1.01, P1.03, P1.05, P1.07, P1.08, P1.12, P1.14, P1.15) er tatt ut.
  Fotavtrykket lages fra måltegningen: 13 × 18 mm, 1,27 mm pitch, kantpads (halve hull) og
  en indre rad med bunnpads.

    kicad-python hardware/tools/gen_symbols.py     # skriver nixie.kicad_sym og nixie.pretty/
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.argv = sys.argv[:1]
import gen_schematic as g  # noqa: E402
from sexpr import Sym, dump, find, find1, parse  # noqa: E402

HW = g.HW
LIB = os.path.join(HW, "nixie.kicad_sym")
PRETTY = os.path.join(HW, "nixie.pretty")

RV3032 = {"VBACKUP": "1", "SDA": "2", "~{INT}": "3", "EVI": "4", "VSS": "5", "VDD": "6", "CLKOUT": "7", "SCL": "8"}

E73 = {"P1.11": "1", "P1.10": "2", "P0.03": "3", "P0.28": "4", "P1.13": "6", "P0.02": "7", "P0.29": "8",
       "P0.31": "9", "P0.30": "10", "P0.00": "11", "P0.26": "12", "P0.01": "13", "P0.06": "14", "P0.05": "15",
       "P0.08": "16", "P1.09": "17", "P0.04": "18", "VDD": "19", "P0.12": "20", "P0.07": "22", "VDDH": "23",
       "DCCH": "25", "P0.18": "26", "VBUS": "27", "P0.15": "28", "D-": "29", "P0.17": "30", "D+": "31",
       "P0.20": "32", "P0.13": "33", "P0.22": "34", "P0.24": "35", "P1.00": "36", "SWDIO": "37", "P1.02": "38",
       "SWDCLK": "39", "P1.04": "40", "P0.09": "41", "P1.06": "42", "P0.10": "43"}
E73_GND = ["5", "21", "24"]


def renumber(src_id, new_name, mapping, gnd=None, props=None):
    """Kopi av et (flatet) biblioteksymbol med nytt navn og nye pinnenumre; pinner som ikke
    finnes i `mapping` (eller som overskytende GND) tas ut."""
    s = copy.deepcopy(g.lib_symbol(src_id))
    old = src_id.split(":")[1]
    s[1] = new_name
    gnd = list(gnd or [])
    for sub in find(s, "symbol"):
        sub[1] = new_name + sub[1][len(old):]
        keep = []
        for e in sub:
            if isinstance(e, list) and e and e[0] == "pin":
                nm = find1(e, "name")[1]
                num = find1(e, "number")
                if nm == "GND" and gnd is not None and gnd:
                    num[1] = gnd.pop(0)
                elif nm in mapping:
                    num[1] = mapping[nm]
                else:
                    continue
            keep.append(e)
        sub[:] = keep
    for p in find(s, "property"):
        if props and p[1] in props:
            p[2] = props[p[1]]
    return s


def tpic6b595():
    """TPIC6B595 fra KiCads TPIC6595: samme hus og funksjon, men pinne 1 og 20 er NC (ikke PGND) og er tatt ut,
    og 10, 11 og 19 er GND (datablad SLIS032D, figur 4-1)."""
    s = copy.deepcopy(g.lib_symbol("Interface_Expansion:TPIC6595"))
    s[1] = "TPIC6B595"
    for sub in find(s, "symbol"):
        sub[1] = "TPIC6B595" + sub[1][len("Interface_Expansion:TPIC6595"):] if sub[1].startswith("Interface_Expansion:") \
            else "TPIC6B595" + sub[1][len("TPIC6595"):]
        keep = []
        for e in sub:
            if isinstance(e, list) and e and e[0] == "pin":
                nm, num = find1(e, "name"), find1(e, "number")
                if num[1] in ("1", "20"):
                    continue          # NC: tas ut (de lå stablet oppå GND-pinnene i TPIC6595)
                if nm[1] in ("PGND", "LGND"):
                    nm[1] = "GND"
            keep.append(e)
        sub[:] = keep
    for pr in find(s, "property"):
        pr[2] = {"Value": "TPIC6B595",
                 "Footprint": "Package_SO:SOIC-20W_7.5x12.8mm_P1.27mm",
                 "Datasheet": "https://www.ti.com/lit/ds/symlink/tpic6b595.pdf",
                 "Description": "8-bit skiftregister med åpen drain-utganger, 50 V / 150 mA, 5 V logikk (SOIC-20 bred)"
                 }.get(pr[1], pr[2])
    return s


def e73_footprint():
    """Ebyte E73-2G4M08S1CX sett ovenfra, origo i midten av modulen (13 × 18 mm)."""
    pads = []
    edge, inner = (1.5, 0.8), (0.8, 0.8)
    # Høyre kant (x = +6,5): pinne 1 nederst, 10 øverst
    for n in range(1, 11):
        pads.append((str(n), 6.5 - 0.25, -6.4 + (10 - n) * 1.27, edge[0], edge[1]))
    # Øvre kant (y = −9): 11, 13 … 25 fra høyre mot venstre, og en indre rad 12 … 24
    for k in range(8):
        pads.append((str(11 + 2 * k), 4.445 - k * 1.27, -9 + 0.25, edge[1], edge[0]))
    for k in range(7):
        pads.append((str(12 + 2 * k), 3.81 - k * 1.27, -6.9, *inner))
    # Venstre kant (x = −6,5): 26, 27, 29 … 43 ovenfra, og en indre rad 28 … 42
    for j, n in enumerate([26] + list(range(27, 44, 2))):
        pads.append((str(n), -6.5 + 0.25, -6.4 + j * 1.27, edge[0], edge[1]))
    for m in range(8):
        pads.append((str(28 + 2 * m), -4.4, -4.495 + m * 1.27, *inner))
    assert len(pads) == 43 and len({p[0] for p in pads}) == 43
    L = ['(footprint "Ebyte_E73-2G4M08S1CX"', '\t(version 20241229)', '\t(generator "nixie-clock")',
         '\t(layer "F.Cu")',
         '\t(descr "Ebyte E73-2G4M08S1CX (nRF52840, IPEX), 13 x 18 mm, 43 pads, 1,27 mm pitch. Fra brukermanualen, kap. 3.")',
         '\t(tags "nRF52840 Ebyte E73 module")',
         '\t(property "Reference" "REF**" (at 0 -10.5 0) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))',
         '\t(property "Value" "E73-2G4M08S1CX" (at 0 10.5 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))',
         '\t(attr smd)']
    for x0, y0, x1, y1, lay, w in ((-6.5, -9, 6.5, 9, "F.Fab", 0.1), (-7.3, -9.8, 7.3, 9.8, "F.CrtYd", 0.05)):
        L.append(f'\t(fp_rect (start {x0} {y0}) (end {x1} {y1}) (stroke (width {w}) (type solid)) (fill no) (layer "{lay}"))')
    # silketrykk: konturen nedenfor padene (IPX-enden) og en pinne 1-markør ved høyre kant
    for a, b in (((-6.6, 5.9), (-6.6, 9.1)), ((-6.6, 9.1), (6.6, 9.1)), ((6.6, 9.1), (6.6, 5.9))):
        L.append(f'\t(fp_line (start {a[0]} {a[1]}) (end {b[0]} {b[1]}) (stroke (width 0.12) (type solid)) (layer "F.SilkS"))')
    L.append('\t(fp_poly (pts (xy 7.55 5.03) (xy 8.15 4.68) (xy 8.15 5.38)) (stroke (width 0.1) (type solid)) (fill yes) (layer "F.SilkS"))')
    L.append('\t(fp_text user "IPEX" (at 0 6.5 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))')
    for num, x, y, w, h in pads:
        L.append(f'\t(pad "{num}" smd roundrect (at {x:.4f} {y:.4f}) (size {w} {h}) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.15))')
    L.append('\t(model "${KIPRJMOD}/3dmodels/Ebyte_E73-2G4M08S1CX.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))')
    L.append('\t(embedded_fonts no)')
    L.append(')')
    with open(os.path.join(PRETTY, "Ebyte_E73-2G4M08S1CX.kicad_mod"), "w") as f:
        f.write("\n".join(L) + "\n")


def main():
    lib = parse(open(LIB, encoding="utf-8").read())
    lib[:] = [e for e in lib if not (isinstance(e, list) and e and e[0] == "symbol" and e[1] in ("RV-3032-C7", "E73-2G4M08S1CX", "TPIC6B595"))]
    lib.append(renumber("Timer_RTC:RV-3028-C7", "RV-3032-C7", RV3032, props={
        "Value": "RV-3032-C7",
        "Footprint": "Package_SON:MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm",
        "Datasheet": "https://www.microcrystal.com/fileadmin/Media/Products/RTC/App.Manual/RV-3032-C7_App-Manual.pdf",
        "Description": "Temperaturkompensert RTC, I2C 0x51, backup-bytte og trickle-lading med ladepumpe (C7-hus)"}))
    lib.append(renumber("RF_Module:MDBT50Q-U1MV2", "E73-2G4M08S1CX", E73, gnd=E73_GND, props={
        "Value": "E73-2G4M08S1CX",
        "Footprint": "nixie:Ebyte_E73-2G4M08S1CX",
        "Datasheet": "https://www.cdebyte.com/products/E73-2G4M08S1CX",
        "Description": "Ebyte nRF52840-modul med IPEX-kontakt for ekstern antenne, 13 × 18 mm (uten 32 kHz-krystall)"}))
    lib.append(tpic6b595())
    with open(LIB, "w", encoding="utf-8") as f:
        f.write(dump(lib) + "\n")
    e73_footprint()
    print("Skrev RV-3032-C7, E73-2G4M08S1CX og TPIC6B595 i nixie.kicad_sym, og nixie.pretty/Ebyte_E73-2G4M08S1CX.kicad_mod")


if __name__ == "__main__":
    main()
