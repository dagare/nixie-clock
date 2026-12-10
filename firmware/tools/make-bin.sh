#!/usr/bin/env bash
# Bygger firmware for embassy-boot og lager target/nixie-firmware.bin
# (for «Last opp» på nettsida eller dfu-util over USB-C).
# Krever: rustup component add llvm-tools
set -euo pipefail
cd "$(dirname "$0")/.."
cargo build --release
ELF=target/thumbv7em-none-eabihf/release/nixie-firmware
OBJCOPY="$(find "$(rustc --print sysroot)" -name llvm-objcopy -type f | head -1)"
[ -n "$OBJCOPY" ] || OBJCOPY="$(command -v arm-none-eabi-objcopy || true)"
[ -n "$OBJCOPY" ] || { echo "Mangler objcopy: rustup component add llvm-tools"; exit 1; }
"$OBJCOPY" -O binary "$ELF" target/nixie-firmware.bin
echo "target/nixie-firmware.bin ($(stat -c %s target/nixie-firmware.bin) byte)"
echo "  BLE: velg fila under «Firmware» på nettsida"
echo "  USB: dfu-util -d 1209:0001 -a 0 -D target/nixie-firmware.bin"
