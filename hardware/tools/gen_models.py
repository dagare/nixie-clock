#!/usr/bin/env python3
"""Lager enkle 3D-modeller (VRML) og IN-14-fotavtrykket.

* IN-14: glassrør Ø18,5 × 54 mm med anodenett og et oransje «glødende» siffer.
  Forenklet illustrasjon – ikke en nøyaktig mekanisk modell.
* RV-3028-C7: boks 3,2 × 1,5 × 0,8 mm (KiCad-biblioteket mangler modell).

VRML-enhet i KiCad = 0,1 tomme (2,54 mm).
"""
import math
import os

HW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
U = 1 / 2.54  # mm → VRML-enheter


def mat(diffuse, transparency=0.0, emissive=(0, 0, 0), shininess=0.3):
    d = " ".join(f"{c:.3f}" for c in diffuse)
    e = " ".join(f"{c:.3f}" for c in emissive)
    return (f"Material {{ diffuseColor {d} emissiveColor {e} specularColor 0.6 0.6 0.6 "
            f"shininess {shininess} transparency {transparency} }}")


def mesh(points, faces, m):
    """IndexedFaceSet – KiCads VRML-leser støtter ikke Cylinder/Sphere-primitiver."""
    pts = ", ".join(f"{x*U:.4f} {y*U:.4f} {z*U:.4f}" for x, y, z in points)
    idx = ", ".join(" ".join(str(i) for i in f) + " -1" for f in faces)
    return (f"Shape {{ appearance Appearance {{ material {m} }} geometry IndexedFaceSet {{ "
            f"solid FALSE creaseAngle 0.8 coord Coordinate {{ point [ {pts} ] }} coordIndex [ {idx} ] }} }}")


def cyl(r, h, z0, m, x=0.0, y=0.0, n=28):
    pts = []
    for z in (z0, z0 + h):
        for i in range(n):
            a = 2 * math.pi * i / n
            pts.append((x + r * math.cos(a), y + r * math.sin(a), z))
    faces = [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
    faces.append(list(range(n - 1, -1, -1)))          # bunn
    faces.append([n + i for i in range(n)])            # topp
    return mesh(pts, faces, m)


def box(sx, sy, sz, x, y, z0, m):
    return (f"Transform {{ translation {x*U:.4f} {y*U:.4f} {(z0 + sz / 2)*U:.4f} "
            f"children Shape {{ appearance Appearance {{ material {m} }} geometry Box {{ size {sx*U:.4f} {sy*U:.4f} {sz*U:.4f} }} }} }}")


def sphere_cap(r, z, m, height=4.0, n=28, rings=6):
    """Avrundet topp (halv ellipsoide) over z."""
    pts, faces = [], []
    for k in range(rings):
        t = (math.pi / 2) * k / rings
        rr, zz = r * math.cos(t), z + height * math.sin(t)
        for i in range(n):
            a = 2 * math.pi * i / n
            pts.append((rr * math.cos(a), rr * math.sin(a), zz))
    pts.append((0, 0, z + height))
    top = len(pts) - 1
    for k in range(rings - 1):
        for i in range(n):
            a, b = k * n + i, k * n + (i + 1) % n
            faces.append([a, b, b + n, a + n])
    for i in range(n):
        faces.append([(rings - 1) * n + i, (rings - 1) * n + (i + 1) % n, top])
    return mesh(pts, faces, m)


def write(path, nodes):
    with open(path, "w") as f:
        f.write("#VRML V2.0 utf8\n# Generert av hardware/tools/gen_models.py\n")
        for n in nodes:
            f.write(n + "\n")


PIN_R = 5.5      # pinnesirkel (mm)
N_PINS = 13


# Sjusegment-tilnærming av glødetrådene (IN-14 har formede trådsifre).
SEGMENTS = {
    "a": (0, 6.2, 6.0, 0.6), "d": (0, -6.2, 6.0, 0.6), "g": (0, 0, 6.0, 0.6),
    "b": (3.0, 3.1, 0.6, 6.2), "c": (3.0, -3.1, 0.6, 6.2),
    "f": (-3.0, 3.1, 0.6, 6.2), "e": (-3.0, -3.1, 0.6, 6.2),
}
DIGITS = {0: "abcdef", 1: "bc", 2: "abged", 3: "abgcd", 4: "fgbc", 5: "afgcd",
          6: "afgedc", 7: "abc", 8: "abcdefg", 9: "abcdfg"}


def in14_model(digit=None, name="IN-14"):
    glass = mat((0.85, 0.9, 0.95), transparency=0.85, shininess=0.9)
    mesh_m = mat((0.35, 0.35, 0.37), transparency=0.75)
    metal = mat((0.7, 0.7, 0.7), shininess=0.8)
    base = mat((0.12, 0.1, 0.09))
    glow = mat((1.0, 0.5, 0.1), emissive=(1.0, 0.42, 0.06))
    unlit = mat((0.45, 0.4, 0.35), transparency=0.5)
    nodes = [
        cyl(9.25, 3.0, 0.0, base),                 # glassfot / getter-sone
        cyl(9.25, 46.0, 3.0, glass),               # glassrør
        sphere_cap(9.25, 49.0, glass),             # avrundet topp
        cyl(7.0, 30.0, 12.0, mesh_m),              # anodenett
    ]
    zc = 27.0  # midt på sifferet
    for seg, (sx, sz, w, h) in SEGMENTS.items():
        lit = digit is not None and seg in DIGITS[digit]
        nodes.append(box(w, 0.5 if lit else 0.2, h, sx, 0.0, zc + sz - h / 2, glow if lit else unlit))
    for i in range(N_PINS):
        a = 2 * math.pi * i / N_PINS - math.pi / 2
        nodes.append(cyl(0.3, 5.5, -3.5, metal, PIN_R * math.cos(a), -PIN_R * math.sin(a), n=8))
    write(os.path.join(HW, "3dmodels", f"{name}.wrl"), nodes)


def prism(poly, z0, h, m):
    """Loddrett prisme over en lukket polygon (liste av (x, y))."""
    n = len(poly)
    pts = [(x, y, z0) for x, y in poly] + [(x, y, z0 + h) for x, y in poly]
    faces = [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
    faces.append(list(range(n - 1, -1, -1)))
    faces.append([n + i for i in range(n)])
    return mesh(pts, faces, m)


def stadium(w, h, n=10):
    """Avrundet rektangel (USB-C-form) med bredde w og høyde h."""
    r = h / 2
    pts = []
    for cx, a0 in ((w / 2 - r, -math.pi / 2), (-(w / 2 - r), math.pi / 2)):
        for i in range(n + 1):
            a = a0 + math.pi * i / n
            pts.append((cx + r * math.cos(a), r * math.sin(a)))
    return pts


def usb_c_vertical_model():
    """G-Switch GT-USB-7051A, vertikal USB-C. Omtrentlige mål (8,94 × 3,26 mm, ca. 6,5 mm høy)."""
    shell = mat((0.78, 0.78, 0.8), shininess=0.9)
    dark = mat((0.08, 0.08, 0.08))
    gold = mat((0.85, 0.7, 0.3), shininess=0.8)
    nodes = [
        prism(stadium(8.94, 3.26), 0.0, 6.5, shell),
        prism(stadium(8.34, 2.66), 6.45, 0.08, dark),        # åpningen
        box(6.6, 0.7, 4.5, 0, 0, 1.9, dark),                 # tungen
    ]
    for i in range(12):
        nodes.append(box(0.25, 0.72, 0.05, -2.75 + i * 0.5, 0, 6.42, gold))
    for sx in (-2.4, 2.4):
        for sy in (-2.15, 2.15):
            nodes.append(box(0.6, 0.6, 1.6, sx, sy, -1.6, shell))   # festeører
    write(os.path.join(HW, "3dmodels", "USB_C_Vertical_GT-USB-7051A.wrl"), nodes)


def rv3028_model():
    body = mat((0.12, 0.12, 0.12))
    pad = mat((0.75, 0.75, 0.75), shininess=0.8)
    nodes = [box(3.2, 1.5, 0.8, 0, 0, 0, body)]
    for i in range(4):
        for s in (-1, 1):
            nodes.append(box(0.45, 0.3, 0.05, -1.35 + i * 0.9, s * 0.55, 0, pad))
    write(os.path.join(HW, "3dmodels", "RV-3028-C7.wrl"), nodes)


def e73_model():
    """Ebyte E73-2G4M08S1CX: blått kort 13 × 18 × 0,8 mm med metallskjerm og IPEX-kontakt.
    Origo i midten, IPEX-enden mot +y (som i fotavtrykket)."""
    pcb = mat((0.10, 0.25, 0.55))
    shield = mat((0.75, 0.76, 0.78), shininess=0.8)
    gold = mat((0.85, 0.70, 0.30), shininess=0.8)
    nodes = [box(13.0, 18.0, 0.8, 0, 0, 0, pcb),
             box(10.5, 12.5, 2.2, 0, 1.5, 0.8, shield),   # VRML: y opp = −y i KiCad
             box(2.0, 2.0, 1.2, 0, -6.5, 0.8, gold)]       # IPEX nær +y-enden i KiCad
    write(os.path.join(HW, "3dmodels", "Ebyte_E73-2G4M08S1CX.wrl"), nodes)


def supercap_model():
    """C23: superkondensator 0,22 F / 5,5 V av knappetypen som ligger flatt på kortet (to celler
    i serie, typisk Ø13,5 × 5,5 mm, 5 mm pinneavstand). Origo = pinne 1, sentrum midt mellom pinnene."""
    can = mat((0.72, 0.73, 0.75), shininess=0.7)
    seal = mat((0.10, 0.10, 0.10))
    pin = mat((0.80, 0.80, 0.80), shininess=0.8)
    cx, z0 = 2.5, 0.6
    nodes = [cyl(6.75, 2.6, z0, can, x=cx), cyl(6.6, 0.3, z0 + 2.6, seal, x=cx),
             cyl(6.4, 2.6, z0 + 2.9, can, x=cx)]
    for x in (0.0, 5.0):
        nodes.append(box(0.8, 0.3, z0 + 0.4, x, 0, -0.1, pin))   # loddeben ned i hullet
    write(os.path.join(HW, "3dmodels", "Supercap_Coin_D13.5mm_P5.00mm.wrl"), nodes)


def in14_footprint():
    # Pinnefølge fra tube-tester.com (sett nedenfra: 1 = anode øverst, så med klokka PL, 1–9, 0, PR;
    # 7 og 8 mot fronten). Sett ovenfra (fotavtrykket) går nummereringen mot klokka.
    lines = ['(footprint "IN-14"', '\t(version 20241229)', '\t(generator "nixie-clock")',
             '\t(layer "F.Cu")',
             '\t(descr "Nixie-rør IN-14, 13 ledninger Ø0,5 mm på sirkel Ø11 mm, sett ovenfra. Pinnefølge etter tube-tester.com.")',
             '\t(tags "nixie IN-14")',
             '\t(property "Reference" "REF**" (at 0 -11.5 0) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))',
             '\t(property "Value" "IN-14" (at 0 11.5 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))',
             '\t(attr through_hole)',
             '\t(fp_circle (center 0 0) (end 9.25 0) (stroke (width 0.12) (type solid)) (fill no) (layer "F.SilkS"))',
             '\t(fp_circle (center 0 0) (end 9.75 0) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd"))',
             '\t(fp_circle (center 0 0) (end 9.25 0) (stroke (width 0.1) (type solid)) (fill no) (layer "F.Fab"))',
             '\t(fp_text user "A" (at 0 -3.6 0) (layer "F.SilkS") (effects (font (size 0.8 0.8) (thickness 0.12))))']
    for i in range(N_PINS):
        a = 2 * math.pi * i / N_PINS - math.pi / 2
        x, y = -PIN_R * math.cos(a), PIN_R * math.sin(a)   # speilet: tegningen er sett nedenfra
        shape = "rect" if i == 0 else "circle"
        lines.append(f'\t(pad "{i + 1}" thru_hole {shape} (at {x:.4f} {y:.4f}) (size 1.6 1.6) (drill 0.9) '
                     f'(layers "*.Cu" "*.Mask"))')
    lines.append('\t(model "${KIPRJMOD}/3dmodels/IN-14.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))')
    lines.append('\t(embedded_fonts no)')
    lines.append(')')
    with open(os.path.join(HW, "nixie.pretty", "IN-14.kicad_mod"), "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    in14_model()
    for d in range(10):
        in14_model(d, f"IN-14_{d}")   # lysende siffer for illustrasjoner
    rv3028_model()
    supercap_model()
    e73_model()
    usb_c_vertical_model()
    in14_footprint()
    print("Skrev 3dmodels/IN-14.wrl, 3dmodels/RV-3028-C7.wrl, superkondensatoren og nixie.pretty/IN-14.kicad_mod")
