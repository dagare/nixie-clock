#!/usr/bin/env bash
# Legger firmware ut på nettsida, så den kan installeres fra lista under «Firmware».
#
#   firmware/tools/publish-fw.sh "Hva er nytt"
#
# Bygger med make-bin.sh, kopierer til web/fw/nixie-firmware-<versjon>.bin og legger versjonen
# øverst i web/fw/index.json (samme versjon erstattes). Versjonen hentes fra FW_VERSION i
# core/src/protocol.rs, som klokka også rapporterer i status. Commit og push etterpå, så
# publiserer GitHub Pages den. Publiser bare firmware som er testet på kortet.
set -euo pipefail
cd "$(dirname "$0")/../.."
NOTES="${1:?Bruk: publish-fw.sh \"Hva er nytt\"}"

firmware/tools/make-bin.sh >/dev/null
VER=$(sed -nE 's/^pub const FW_VERSION: \(u8, u8\) = \(([0-9]+), ([0-9]+)\);/\1.\2/p' core/src/protocol.rs)
[ -n "$VER" ] || { echo "Fant ikke FW_VERSION"; exit 1; }

mkdir -p web/fw
BIN="nixie-firmware-$VER.bin"
cp firmware/target/nixie-firmware.bin "web/fw/$BIN" && chmod 644 "web/fw/$BIN"

python3 - "$VER" "$BIN" "$NOTES" <<'EOF'
import json, sys, zlib, os, datetime
ver, binf, notes = sys.argv[1:4]
path = "web/fw/index.json"
data = json.load(open(path)) if os.path.exists(path) else []
blob = open(f"web/fw/{binf}", "rb").read()
entry = {
    "version": ver,
    "file": binf,
    "size": len(blob),
    "crc32": f"{zlib.crc32(blob):08x}",
    "date": datetime.date.today().isoformat(),
    "notes": notes,
}
data = [e for e in data if e["version"] != ver]
data.insert(0, entry)
data.sort(key=lambda e: [int(x) for x in e["version"].split(".")], reverse=True)
json.dump(data, open(path, "w"), indent=2, ensure_ascii=False)
open(path, "a").write("\n")
print(f"web/fw/{binf}: {len(blob)} byte, CRC32 {entry['crc32']}")
EOF
echo "Commit og push web/fw/ for å publisere."
