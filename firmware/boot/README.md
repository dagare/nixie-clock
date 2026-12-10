# Bootloader (embassy-boot + USB DFU)

`nixie-boot` is a small Rust bootloader (about 13 KB) built on
[embassy-boot](https://github.com/embassy-rs/embassy/tree/main/embassy-boot).

* **A/B with rollback:** New firmware is written to the DFU partition and swapped in at boot.
  The firmware must call `mark_booted()` (this happens once BLE has started). If it does not, for
  example because it hangs and the watchdog (5 s) fires, the previous version is restored at the
  next boot.
* **USB DFU** over USB-C (`dfu-util`). The bootloader enters DFU mode when
  * the app asks for it ("USB DFU mode" on the web page, command `0xB0`),
  * the reset button SW1 is pressed **twice** within 0.5 s, or
  * there is no valid app.
* **Over Bluetooth** the app does the work itself. The web page sends `nixie-firmware.bin` in
  chunks, and the app writes them to the DFU partition via MPSL and checks the CRC32 (see
  `docs/ble-protokoll.md`).

## Memory map (nRF52840, 1 MB)

| Region | Address | Size |
|---|---|---|
| Bootloader | 0x00000 | 48 KiB |
| Bootloader state | 0x0C000 | 4 KiB |
| Active app | 0x0D000 | 476 KiB |
| DFU (new app) | 0x84000 | 480 KiB |
| Free | 0xFC000 | 16 KiB |

`boot/memory.x` and `firmware/memory-boot.x` must match.

## First time: flash bootloader and app via SWD

```sh
cargo install probe-rs-tools
cd firmware/boot && cargo flash --release --chip nRF52840_xxAA
cd .. && cargo run --release        # the app is linked at 0x0D000 (feature "boot", default)
```

After this the debugger is no longer needed.

## Updating

```sh
firmware/tools/make-bin.sh          # → firmware/target/nixie-firmware.bin
```

* **Bluetooth:** open the web page, connect and press "Install" on a version in the list under
  "Firmware" (published with `firmware/tools/publish-fw.sh`), or pick your own file and press
  "Upload".
* **USB-C:** press "USB DFU mode" on the web page (or double-press SW1), and run
  `dfu-util -d 1209:0001 -a 0 -D firmware/target/nixie-firmware.bin`.

Without the bootloader (SWD only), build the app from 0x0 with `cargo run --release --no-default-features`.

## To verify on a real board

* That the reset pin P0.18 is enabled in UICR (PSELRESET), so SW1 works. It can be set with
  `probe-rs` or in the bootloader.
* USB DFU detection on Windows. It may need the WinUSB driver (Zadig), since the bootloader does
  not have MS OS descriptors yet.
* Signing is not enabled. embassy-boot supports ed25519 (the `verify` feature) if needed.
* The USB VID/PID is pid.codes' test pair (0x1209/0x0001), which is for private use only.
