#!/usr/bin/env bash
# Lager bilder av kretskortet i hardware/images/.
#
#   hardware/tools/render.sh [sti-til-KiCad-3D-modeller]
#
# 3D-modellene følger med KiCad 10 (KICAD10_3DMODEL_DIR). IN-14, RV-3028, J1 og C23 bruker egne
# modeller i hardware/3dmodels.
set -euo pipefail
HW="$(cd "$(dirname "$0")/.." && pwd)"
PCB="$HW/nixie-clock.kicad_pcb"
OUT="$HW/images"
MODELS="${1:-${KICAD10_3DMODEL_DIR:-/usr/share/kicad/3dmodels}}"
mkdir -p "$OUT"

render() { # navn, ekstra argumenter …
  local name=$1; shift
  kicad-cli pcb render --define-var KICAD10_3DMODEL_DIR="$MODELS" --quality high --background opaque --use-board-stackup-colors \
    --width 1600 --height 1000 -o "$OUT/$name.png" "$@" "$PCB" >/dev/null
  echo "  $OUT/$name.png"
}

echo "3D-bilder:"
render 3d-perspektiv --side bottom --perspective --rotate "-62,0,-12" --zoom 1.0 --pan "0,-0.1,0"
render 3d-front      --side front --perspective --zoom 1.1 --rotate "0,180,0"
render 3d-topp       --side top --zoom 1.0
render 3d-bunn       --side bottom --zoom 1.0

echo "Kobberlag (SVG):"
for side in F B; do
  kicad-cli pcb export svg --mode-single --page-size-mode 2 --exclude-drawing-sheet \
    --layers "$side.Cu,$side.SilkS,Edge.Cuts" -o "$OUT/kobber-$side.svg" "$PCB" >/dev/null
  echo "  $OUT/kobber-$side.svg"
done
