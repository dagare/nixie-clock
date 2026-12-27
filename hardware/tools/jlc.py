#!/usr/bin/env python3
"""Produksjonsfiler for JLCPCB (kretskort + SMD-montering på begge sider) i hardware/production/.

    python3 hardware/tools/jlc.py

* gerber/ og nixie-clock-gerber.zip: alle kobberlag, maske, pasta, silketrykk, kontur og
  borefiler (Excellon, PTH og NPTH hver for seg). Protel-endelser, uten X2, silketrykk trukket
  fra masken, sonene sjekket og fylt.
* nixie-clock-bom-jlc.csv: Comment, Designator, Footprint, LCSC. Deler med feltet «LCSC» i
  skjemaet får nummeret med; resten velges i JLCPCB sitt BOM-verktøy.
* nixie-clock-cpl-jlc.csv: Designator, Mid X, Mid Y, Layer, Rotation. Alle SMD-delene står på toppen;
  skulle noen havne på undersiden, får de Layer «Bottom».

Utelatt fra BOM og CPL: deler som loddes for hånd (HANDLODD), rør, festehull, ikke monterte
deler (DNP) og deler som ikke er i BOM-en.
"""
import csv
import os
import shutil
import subprocess
import zipfile

HW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PCB = os.path.join(HW, "nixie-clock.kicad_pcb")
SCH = os.path.join(HW, "nixie-clock.kicad_sch")
OUT = os.path.join(HW, "production")
GERBER = os.path.join(OUT, "gerber")

# Hullmonterte deler som loddes for hånd (J1 monteres av JLCPCB; skjermpinnene loddes evt. etterpå)
HANDLODD = {"J2", "J3", "J4", "J5", "C16", "C23"}   # SWD (1,27 og 2,54 mm), knapper og utvidelse (v1.1),
                                                  # filmkondensator, superkondensator
# LCSC-numre (kontrollert mot JLCPCB-lager 2026-11-13) der automatisk matching bommer eller delen
# mangler på lager. Gjelder alle referanser på samme BOM-linje.
LCSC = {
    # Basisdeler (ingen ekstra gebyr hos JLCPCB)
    "C1": "C13585",      # 10 µF 50 V X5R 1206 (C1, C5, C11, C34)
    "C2": "C28323",      # 1 µF 50 V X7R 0805 (C2, C3, C4, C9, C18, C29)
    "C12": "C14663",     # 100 nF 50 V X7R 0603
    "C7": "C12891",      # 22 µF 25 V X5R 1206 (C7, C8 på 3,3 V)
    "U2": "C14289",      # HT7533-1, 3,3 V LDO, 30 V inn, SOT-89
    "U3": "C71136",      # 78L05G-AB3-R, 5 V, 30 V inn, SOT-89
    "C10": "C377773",    # 2,2 µF 50 V X5R 0805
    "C13": "C14858",     # 100 pF 50 V C0G 0603
    "C14": "C57112",     # 10 nF 50 V X7R 0603
    "C15": "C1779",      # 4,7 µF 25 V X5R 0805
    "C20": "C15850",     # 10 µF 25 V X5R 0805 (3,3 V)
    "D3": "C84256",      # rød LED 0805
    "R1": "C17513",      # 1 kΩ 1 % 0805 (R1, R16)
    "R2": "C149504",     # 100 kΩ 1 % 0805 (R2, R23, R24)
    "R21": "C149504",    # 100 kΩ 1 % 0805
    "R3": "C17470",      # 150 kΩ 1 % 0805
    "R4": "C17414",      # 10 kΩ 1 % 0805 (R4, R17, R20, R37, R43)
    "R22": "C17414",     # 10 kΩ 1 % 0805
    "R10": "C17444",     # 12 kΩ 1 % 0805 (under FBX)
    "R11": "C23206",     # 56 kΩ 1 % 0603 (PWM inn i FBX; 0805 er ikke basisdel)
    "R38": "C149504",    # 100 kΩ 1 % 0805 (parallelt med R10)
    "R18": "C17673",     # 4,7 kΩ 1 % 0805 (R18, R19)
    "R26": "C23254",     # 82 kΩ 1 % 0603 (punktmotstandene)
    "R5": "C25334",      # 0,1 Ω 1 % 1206, 250 mW (strømmåling, ca. 15 mW)
    "R6": "C17709",      # 470 kΩ 1 % 0805, 150 V (R6, R7: ca. 72 V hver)
    "R8": "C17900",      # 100 kΩ 1 % 1206
    "R9": "C17801",      # 68 kΩ 1 % 0805
    "R12": "C17927",     # 1 MΩ 1 % 1206, 200 V (R12–R14)
    "R15": "C17593",     # 27 kΩ 1 % 0805
    "R25": "C17902",     # 10 kΩ 1 % 1206 (anode: R25, R28, R31, R34, i serie med 4k7)
    "R39": "C17936",     # 4,7 kΩ 1 % 1206 (anode: R39–R42)
    "SW1": "C318884",    # TS-1187A-B-A-B, SMD-bryter 5,1 × 5,1 mm (reset, og SW2/SW3 for MIN/HOUR)
    "SW2": "C318884",    # samme bryter, MIN (v1.1)
    "SW3": "C318884",    # samme bryter, HOUR (v1.1)
    "D2": "C412437",     # US1M 1000 V, 75 ns (hurtigdiode for boosten)
    # Utvidede deler
    "C17": "C282822",    # 100 nF 250 V X7R 1206 (170 V)
    "D1": "C113963",     # SMAJ24CA, toveis TVS
    "F1": "C12559",      # SMD1812P050TF/30, 0,5 A hold, 30 V
    "J1": "C2843970",    # GT-USB-7051A
    "L2": "C10150",      # SMDRI127-101MT, 100 µH skjermet ferritt, MSS1278-fotavtrykket
    "Q1": "C536805",     # IPD60R1K0CE (CoolMOS CE, DPAK, Vgs(th) maks 3,5 V)
    "U1": "C2678061",    # STUSB4500QTR
    "U4": "C671481",     # LT3757IMSE#TRPBF (I-versjonen, samme kapsel; EMSE har nesten ikke lager)
    "U6": "C2764963",    # Ebyte E73-2G4M08S1CX (nRF52840, IPEX)
    "U7": "C2827654",    # USBLC6-2SC6
    "U8": "C5366550",    # RV-3032-C7
    "U9": "C131950",     # CD40109BPWR (CD40109BPW er tom)
    "U10": "C7094",      # TPIC6B595DWR (U10–U15)
}
LAYERS = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"


def cli(*args):
    subprocess.run(["kicad-cli", *args], check=True, stdout=subprocess.DEVNULL)


def utelatt(ref):
    return ref in HANDLODD or ref[0] in "NH" and ref[1:].isdigit()


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(GERBER)
    cli("pcb", "export", "gerbers", "--layers", LAYERS, "--subtract-soldermask", "--no-x2",
        "--check-zones", "-o", GERBER + "/", PCB)
    cli("pcb", "export", "drill", "--format", "excellon", "--excellon-units", "mm",
        "--drill-origin", "absolute", "--excellon-zeros-format", "decimal", "--excellon-separate-th",
        "--generate-map", "--map-format", "gerberx2", "-o", GERBER + "/", PCB)
    zpath = os.path.join(OUT, "nixie-clock-gerber.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(GERBER)):
            z.write(os.path.join(GERBER, f), f)

    # BOM: gruppert på verdi og fotavtrykk, uten DNP og uten deler merket «ikke i BOM»
    tmp = os.path.join(OUT, "bom-raw.csv")
    cli("sch", "export", "bom", "--fields", "Reference,Value,Footprint,LCSC",
        "--labels", "Reference,Value,Footprint,LCSC", "--group-by", "Value,Footprint,LCSC",
        "--ref-delimiter", ",", "--ref-range-delimiter", "", "--exclude-dnp", "-o", tmp, SCH)
    rows = []
    for r in csv.DictReader(open(tmp, encoding="utf-8")):
        refs = [x for x in r["Reference"].split(",") if x and not utelatt(x)]
        if refs:
            lcsc = r.get("LCSC", "") or next((LCSC[x] for x in refs if x in LCSC), "")
            rows.append({"Comment": r["Value"], "Designator": ",".join(refs),
                         "Footprint": r["Footprint"].split(":")[-1], "LCSC": lcsc})
    os.remove(tmp)
    with open(os.path.join(OUT, "nixie-clock-bom-jlc.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["Comment", "Designator", "Footprint", "LCSC"])
        w.writeheader()
        w.writerows(rows)

    # CPL: begge sider, uten DNP
    tmp = os.path.join(OUT, "pos-raw.csv")
    cli("pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both", "--exclude-dnp",
        "-o", tmp, PCB)
    bom_refs = {d for r in rows for d in r["Designator"].split(",")}
    cpl = []
    for r in csv.DictReader(open(tmp, encoding="utf-8")):
        if r["Ref"] in bom_refs:
            cpl.append({"Designator": r["Ref"], "Mid X": r["PosX"] + "mm", "Mid Y": r["PosY"] + "mm",
                        "Layer": "Bottom" if r["Side"] == "bottom" else "Top", "Rotation": r["Rot"]})
    os.remove(tmp)
    with open(os.path.join(OUT, "nixie-clock-cpl-jlc.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        w.writeheader()
        w.writerows(cpl)

    mangler = bom_refs - {c["Designator"] for c in cpl}
    print(f"{len(os.listdir(GERBER))} gerber-/borefiler → {zpath}")
    nb = sum(c["Layer"] == "Bottom" for c in cpl)
    print(f"BOM: {len(rows)} linjer, {len(bom_refs)} deler; CPL: {len(cpl)} deler ({nb} på undersiden)")
    if mangler:
        print("ADVARSEL: i BOM men ikke i CPL:", sorted(mangler))


if __name__ == "__main__":
    main()
