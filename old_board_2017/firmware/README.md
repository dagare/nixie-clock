# Firmware for the 2017 board (XIAO ESP32-C6)

Rust on ESP-IDF (`esp-idf-svc`), for the
[perfboard adapter](../README.md#perfboard-adapter-xiao-esp32-c6--sn74hct04n): a Seeed XIAO
ESP32-C6 and a 74HCT04 in the old NodeMCU sockets.

## What it does

- **Its own Wi-Fi network** called `Nixie-XXXX` (open, or with a password you set). Join it from
  an iPhone and the setup page opens by itself (captive portal): the clock answers every DNS
  question with its own address.
- **Home network:** pick it on the page; the clock then fetches the time with NTP and can be
  reached at **http://nixie.local** (mDNS/Bonjour, which iOS and macOS resolve directly). Its own
  network turns off once the home network works, and comes back on by itself if the home network
  has been gone for a minute.
- **Time:** the DS3231 keeps UTC through power cuts; NTP corrects it (and the DS3231) when online.
  Time zone with summer time from a list on the page (POSIX rules, so no tables to update).
  Without a network, "Set" on the page takes the phone's time.
- **The page** works in Safari and can be added to the home screen. It shows the tubes live and has
  all settings: 12/24 h, leading zero, brightness, dots (blink/on/off), slot-machine change of
  minute, date every n minutes, hourly cathode care, night mode (dimmed or off), reversed tube order,
  inverted or straight driver signals (one 74HCT04 on the way, or none),
  Wi-Fi, firmware update over the air, restart.
- **Bluetooth LE** with the same protocol as the nRF52840 clock
  ([`docs/ble-protokoll.md`](../../docs/ble-protokoll.md)), advertised under the same name as the
  Wi-Fi network (`Nixie-XXXX`), or as `Nixie <name>` once the clock has a name. The name (up to
  14 bytes) is set under Name in the web app or on the clock's own page, is saved with the other
  settings and takes effect without a restart. The [web app](https://dagare.github.io/nixie-clock/) connects from Chrome on
  Android, macOS, Windows and Linux (Web Bluetooth; not Safari on iPhone, which has no Web
  Bluetooth: use the Wi-Fi page there). What works over BLE:

  | Works | Does not apply on this board |
  |---|---|
  | Setting the time (also automatically on connect), measured 12 V input and 170 V | |
  | Brightness, night mode and night brightness, 12/24 h, leading zero, blinking point | USB PD (shown as 0 V), 170 V target (set by RV1) |
  | Time zone with EU summer time, date display | PWM frequency (read back as 100 Hz: the 10 ms dimming) |
  | Manual display, "show date", digit run (the ACP buttons start the 12 s tube test) | Firmware update over BLE (use the Wi-Fi page) |
  | The clock's name | |

  Brightness is set in 10 % steps here (1–10). The "short ACP" switch is the hourly digit run.
  A time zone from BLE replaces the one chosen on the Wi-Fi page only when it differs.
- **Dimming** by switching the tubes on and off every 10 ms (the drivers' G is tied low on this
  board, so there is no hardware PWM).
- **Buttons:**

  | Press | Does |
  |---|---|
  | MIN short | minute + 1 (seconds to 0) |
  | HOUR short | hour + 1 |
  | MIN held 1.5 s | date, temperature (DS3231 sensor), IP address octet by octet |
  | HOUR held 3 s | the clock's own network on for 15 minutes (the tubes flash once) |
  | both held 2 s | every digit on every tube (test) |

## Pins

| Signal | XIAO | GPIO |
|---|---|---|
| SER (data, inverted by the 74HCT04) | D8 | 19 |
| RCK (latch, inverted) | D9 | 20 |
| SRCK (clock, inverted) | D10 | 18 |
| SDA / SCL (DS3231) | D4 / D5 | 22 / 23 |
| MIN / HOUR buttons (HOUR shares its line with the RTC's SQW) | D2 / D6 | 2 / 16 |
| RF switch on / ceramic antenna | — | 3 low / 14 low |

The bit order of the drivers and the tube wiring are in [`src/display.rs`](src/display.rs),
taken from the traced schematic in [`../kicad`](../kicad).

## Build and flash

```sh
rustup toolchain install nightly --component rust-src
cargo install ldproxy espflash
cd old_board_2017/firmware
cargo run --release            # builds, flashes over USB-C and shows the log
```

The first build downloads ESP-IDF into `.embuild/` (a few minutes). Later updates can go over
Wi-Fi: make a file with

```sh
espflash save-image --chip esp32c6 target/riscv32imac-esp-espidf/release/nixie-2017 nixie-2017.bin
```

and pick it under Firmware → Update on the page.
