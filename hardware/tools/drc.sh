#!/bin/bash
# Fyller flatene og kjører DRC med skjemaparitet, og skriver et sammendrag.
#   bash tools/drc.sh [kort.kicad_pcb]      (i hardware/; JSON-rapporten havner i $TMPDIR/nixie_drc.json)
# Sjekker også lagregelen: HV-, forsynings- og katodespor skal bare ligge på F.Cu/B.Cu.
set -e
cd "$(dirname "$0")/.."
F=${1:-nixie-clock.kicad_pcb}
J=${TMPDIR:-/tmp}/nixie_drc.json
kicad-python -c "
import pcbnew; b=pcbnew.LoadBoard('$F'); pcbnew.ZONE_FILLER(b).Fill(b.Zones()); b.Save('$F')" 2>/dev/null
kicad-cli pcb drc --schematic-parity --format json -o "$J" "$F" >/dev/null 2>&1 || true
kicad-python - "$J" "$F" <<'PY' 2>/dev/null
import collections, json, re, sys
import pcbnew
d = json.load(open(sys.argv[1]))
print("feil:", dict(collections.Counter(v["type"] for v in d["violations"])),
      "uforbundet:", len(d["unconnected_items"]), "paritet:", len(d["schematic_parity"]))
for v in d["violations"]:
    if v["type"] != "lib_footprint_mismatch":
        print(" ", v["type"], " | ".join(i["description"] for i in v["items"])[:170])
for u in d["unconnected_items"]:
    print("  U", " | ".join(i["description"] for i in u["items"])[:170])
b = pcbnew.LoadBoard(sys.argv[2])
inner = (pcbnew.In1_Cu, pcbnew.In2_Cu)
bad = collections.Counter()
for t in b.GetTracks():
    if t.GetClass() == "PCB_TRACK" and t.GetLayer() in inner:
        n = t.GetNetname()
        cls = t.GetNetClassName()
        if "HV" in cls or "Power" in cls or re.fullmatch(r"/T\d_(K\d|LDP|RDP)", n):
            bad[n] += 1
print("HV/forsyning/katode på indre lag:", dict(bad) if bad else "ingen")
PY
