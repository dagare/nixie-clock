# BLE protocol

The clock advertises as **`Nixie-XXXX`**, where XXXX is the last two bytes of the BLE address (older
firmware: `Nixie`), or as **`Nixie <name>`** once it has been given a name (firmware 1.10+, see Name
below), and is a GATT server. All multi-byte fields are little-endian.
The format is defined in `core/src/protocol.rs` and `core/src/time.rs` and is used the same way in
`web/index.html`.

## Current Time Service (standard, `0x1805`)

| Characteristic | UUID | Properties |
|---|---|---|
| Current Time | `0x2A2B` | read, write, notify |

10 bytes:

| Byte | Field | Notes |
|---|---|---|
| 0–1 | year | u16, 2000–2099 |
| 2 | month | 1–12 |
| 3 | day | 1–31 |
| 4 | hour | 0–23 |
| 5 | minute | 0–59 |
| 6 | second | 0–59 |
| 7 | weekday | 1 = Monday … 7 = Sunday (0 = unknown) |
| 8 | Fractions256 | ignored on write |
| 9 | Adjust Reason | bit0 manual, bit1 external reference, bit2 time zone, bit3 DST |

The time is **local wall-clock time**, both when reading and writing. The clock converts it to UTC
using the time zone and DST flag in the settings and stores UTC in the RV-3032. The display is
converted back to local time, so daylight saving time (EU rules) switches by itself. Invalid values
are rejected with ATT error `0x13` (Value Not Allowed).

How the time is set on each platform:

| Platform | How the time is set |
|---|---|
| **macOS** (Chrome/Edge) | The web page writes local time to `0x2A2B` automatically on connect |
| **Android** (Chrome) | Same as macOS |
| Windows/Linux | The "Sync time now" button on the web page |
| **iPhone** | Connect to "Nixie" with an ordinary BLE app (nRF Connect, LightBlue). After about 3 s the clock reads the iPhone's own CTS as a GATT client. The iPhone asks to pair (Just Works, without bonding): tap "Pair" |

The CTS client runs on every connection where the client has not written the time itself within
3 s. If the peer has no Current Time Service (Android), nothing happens.

## Nixie service (custom)

Service: `8f1e0001-5a2b-4c3d-9e4f-6a7b8c9d0e1f`

### Status: `8f1e0002-5a2b-4c3d-9e4f-6a7b8c9d0e1f` (read, notify), 14 bytes

| Byte | Field | Type | Notes |
|---|---|---|---|
| 0–1 | `vbus_mv` | u16 | Measured input voltage (ADC, 100k/10k voltage divider) |
| 2–3 | `pd_mv` | u16 | Negotiated PD voltage, 0 = no PD |
| 4–5 | `pd_max_ma` | u16 | Maximum current the charger offers at the selected voltage |
| 6 | `pdo_mask` | u8 | Voltages the charger offers: bit0 5 V, 1 9 V, 2 12 V, 3 15 V, 4 20 V, 5 28 V, 6 PPS |
| 7 | `flags` | u8 | bit0 HV on, bit1 input OK (≥ 12 V), bit2 PD active, bit3 RTC valid, bit4 night mode active, bit5 charger too weak, bit6 ACP cycle running, bit7 the old 2017 board (ESP32-C6 firmware; never set by the nRF52840 clock) |
| 8 | `protocol` | u8 | bit0 USB-C attached, bit1 charger profiles read, bit3 PD contract |
| 9 | `brightness` | u8 | Current brightness 0–100 % |
| 10–11 | fw version | u8, u8 | major, minor |
| 12–13 | `hv_dv` | u16 | Measured 170 V rail in 0.1 V (170V FEEDBACK, AIN1). 0 = not measured. Missing from older firmware |

The clock sends a notify when a flag, the PD data or the brightness changes, or when VBUS changes by
more than 150 mV or the 170 V rail by more than 0.5 V.

### Settings: `8f1e0003-5a2b-4c3d-9e4f-6a7b8c9d0e1f` (read, write), 14 bytes

| Byte | Field | Notes |
|---|---|---|
| 0 | brightness | 0–100 % |
| 1 | flags | bit0 24 h, bit1 night mode, bit2 short ACP cycle at intervals (off by default), bit3 leading zero, bit4 blinking point, bit5 long ACP cycle at night (03:00, 5 min, normal brightness, on by default), bit6 DST by EU rules (on by default) |
| 2–3 | night start | hour, minute |
| 4–5 | night end | hour, minute (a window across midnight is allowed) |
| 6 | night brightness | 0–100 % (0 = the tubes and the high voltage are switched off) |
| 7 | ACP interval | minutes, 0 = every hour |
| 8–9 | 170 V rail | target voltage in 0.1 V, u16 LE, 1450–1850 (145–185 V) |
| 10 | time zone | standard time in quarter hours from UTC, i8, −48…56. Oslo: 4 (UTC+1) |
| 11 | date display | minutes between each time, 0 = off (default). Shown at second 30, not when the tubes are off at night. Firmware before 1.2 ignores the field |
| 12–13 | PWM frequency | brightness PWM in Hz, u16 LE, 100–2000 (default 1000). From firmware 1.9 |

* The brightness is PWM on G/BL to the drivers, at the frequency in bytes 12–13 (1 kHz before
  firmware 1.9). The percentage is perceptual: the driver is on (p/100)² of the time. The tubes
  strike again on every pulse, so a lower frequency means fewer strikes and longer pulses at low
  brightness.
* Older clients may write 8 bytes. Then the 170 V rail is set to the default value of 160.0 V.
* 8 or 10 bytes give Oslo time (UTC+1) with EU DST.
* 8, 10 or 12 bytes give 1000 Hz PWM. Firmware 1.2–1.8 reads and writes 12 bytes.
* Values out of range are rejected with ATT error `0x13`.
* The date display is a band scrolled to the left, one tube per 150 ms: `0000` (0.6 s), `DD.MM`
  (2.5 s), `0000`, `YYYY` (2.5 s), `0000`, and finally the clock. The whole display takes about 8 s.

The settings are stored in the RV-3032's user EEPROM, five seconds after the last change.
The clock also keeps them after a power cut.

### Manual display: `8f1e0007-5a2b-4c3d-9e4f-6a7b8c9d0e1f` (write), 6 bytes

| Byte | Field | Notes |
|---|---|---|
| 0 | mode | 0 = normal clock, 1 = show the bytes below |
| 1–4 | digit in tubes 1–4 | 0–9, `0xFF` = off. Tube 1 is leftmost (tens of hours) |
| 5 | decimal points | bit 2t = left and bit 2t+1 = right point in tube t (0 = tube 1) |

The image is shown at normal brightness until mode 0 is written or the client disconnects. ACP and
night mode are suspended in the meantime.

### Name: `8f1e0008-5a2b-4c3d-9e4f-6a7b8c9d0e1f` (read, write), up to 14 bytes (firmware 1.10+)

The clock's name as UTF-8, 0–14 bytes, without control characters. Reading gives 14 bytes padded
with `0x00`; a write may be shorter and may be padded with `0x00`. Spaces at the ends are removed.
An empty name gives the default `Nixie-XXXX`.

The name is stored in the RV-3032's user EEPROM (`DBh–EAh`: length, 14 bytes, checksum). After a
valid write the clock answers, stores the name and restarts about half a second later, so both the
advertised name and the GAP device name become `Nixie <name>`. Invalid names are rejected with ATT
error `0x13`.

### Control: `8f1e0004-5a2b-4c3d-9e4f-6a7b8c9d0e1f` (write), 1 byte

| Value | Command |
|---|---|
| `0xA0` | Start the long ACP cycle now (5 min, normal brightness) |
| `0xA1` | Stop a running ACP cycle |
| `0xA2` | Show the date now (from firmware 1.2) |
| `0xA3` | Show π with 100 decimals (easter egg, firmware 1.7+). Also comes by itself every year on 14 March at 15:14:15 |
| `0xB0` | Start the bootloader in **USB DFU mode** (`dfu-util`, see `firmware/boot/README.md`) |

Other values are rejected with ATT error `0x13`.

### Firmware update over BLE

| Characteristic | UUID | Properties |
|---|---|---|
| DFU_CTRL | `8f1e0005-5a2b-4c3d-9e4f-6a7b8c9d0e1f` | write, notify |
| DFU_DATA | `8f1e0006-5a2b-4c3d-9e4f-6a7b8c9d0e1f` | write, write without response (1.5+) |

1. Enable notify on DFU_CTRL.
2. Write `[0x01, size u32]` (START) to DFU_CTRL and wait for the reply.
3. Write chunks to DFU_DATA: `[offset u32][up to 240 bytes]` (64 bytes before firmware 1.3). The
   offset must be sequential and divisible by 4. Each write is acknowledged, and errors give ATT
   error `0x13`.

   **Faster from firmware 1.5:** write the chunks *without response* (Write Command). The clock
   acknowledges each chunk with a notify `[0x04, status, received u32]` on DFU_CTRL. Keep at most
   about 6 chunks in flight (the clock's queue holds 8). If a chunk is lost, one acknowledgement
   comes with status 3 (wrong offset) and `received`, and later chunks are ignored until you resume
   from `received`. If no acknowledgement arrives within a couple of seconds, resend from the last
   acknowledgement. The web page uses this when DFU_DATA has the "write without response" property.
4. Write `[0x02, crc32 u32]` (FINISH). CRC-32 is IEEE/zlib over the whole file. With a correct CRC
   the update is marked, and the clock restarts. The bootloader swaps in the new firmware and rolls
   back if it does not start.

The clock asks for long radio packets (251 bytes) and 2M PHY on connect, and for a 7.5–15 ms
connection interval when START arrives. The phone decides whether to accept.

Flash can only be written in short time slots between radio events. From firmware 1.6 the DFU
partition is therefore erased in advance while the clock waits for a connection, the chunks are
collected in RAM and written one page (4 KiB) at a time, and FINISH also checks the CRC of what is
in flash (status 4 if it does not match).

`[0x03]` (ABORT) cancels. Replies come as notify on DFU_CTRL:
`[command, status, received u32]`. Status is 0 OK, 1 wrong state, 2 wrong size, 3 wrong offset,
4 flash error or 5 CRC mismatch.
