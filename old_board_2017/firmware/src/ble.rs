//! Bluetooth LE with the same GATT protocol as the nRF52840 clock (docs/ble-protokoll.md), so the
//! web page (https://dagare.github.io/nixie-clock/) can talk to this clock from Chrome on Android,
//! macOS, Windows and Linux.
//!
//! What maps and what does not:
//! - Current Time (0x2A2B): read, write and notify, in local time.
//! - Status: the flags, brightness, firmware version, the measured 12 V input (D1) and 170 V (D0).
//!   There is no USB PD, so those fields are 0.
//! - Settings: brightness, 12/24 h, night mode, leading zero, blinking point, hourly digit run
//!   (the "short ACP" bit), time zone with EU summer time, and the date display. The 170 V target,
//!   the PWM frequency, the ACP interval and the long night ACP have nothing to act on here: they
//!   are checked, then ignored, and read back as fixed values.
//! - Manual display and the control commands for ACP and the date. No firmware update over BLE:
//!   use the clock's own web page.

use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use esp32_nimble::utilities::BleUuid;
use esp32_nimble::{uuid128, BLEAdvertisementData, BLEDevice, NimbleProperties};

use crate::clock::{self, Local};
use crate::display::Frame;
use crate::settings::{clean_name, Dots, Settings, NAME_MAX};
use crate::view::Show;
use crate::{App, RTC, VERSION};

const CTS_SERVICE: BleUuid = BleUuid::from_uuid16(0x1805);
const CTS_CHAR: BleUuid = BleUuid::from_uuid16(0x2A2B);
const NIXIE_SERVICE: BleUuid = uuid128!("8f1e0001-5a2b-4c3d-9e4f-6a7b8c9d0e1f");
const STATUS_CHAR: BleUuid = uuid128!("8f1e0002-5a2b-4c3d-9e4f-6a7b8c9d0e1f");
const SETTINGS_CHAR: BleUuid = uuid128!("8f1e0003-5a2b-4c3d-9e4f-6a7b8c9d0e1f");
const CONTROL_CHAR: BleUuid = uuid128!("8f1e0004-5a2b-4c3d-9e4f-6a7b8c9d0e1f");
const DISPLAY_CHAR: BleUuid = uuid128!("8f1e0007-5a2b-4c3d-9e4f-6a7b8c9d0e1f");
const NAME_CHAR: BleUuid = uuid128!("8f1e0008-5a2b-4c3d-9e4f-6a7b8c9d0e1f");

/// ATT error "Value Not Allowed".
const NOT_ALLOWED: u8 = 0x13;

// Status flags (byte 7).
const ST_HV_ON: u8 = 1 << 0;
const ST_INPUT_OK: u8 = 1 << 1;
const ST_RTC_VALID: u8 = 1 << 3;
const ST_NIGHT: u8 = 1 << 4;
const ST_ACP: u8 = 1 << 6;
/// This is the old 2017 board: the app hides USB PD, the PWM frequency, the 170 V target and DFU.
const ST_BOARD_2017: u8 = 1 << 7;

// Settings flags (byte 1).
const SF_24H: u8 = 1 << 0;
const SF_NIGHT: u8 = 1 << 1;
const SF_SHORT_ACP: u8 = 1 << 2;
const SF_LEADING_ZERO: u8 = 1 << 3;
const SF_BLINK: u8 = 1 << 4;
const SF_DST: u8 = 1 << 6;

/// Fixed values read back for settings this board cannot act on.
const HV_TARGET_DV: u16 = 1700;
const PWM_HZ: u16 = 100; // the display loop dims in 10 ms steps

/// Monday = 1 … Sunday = 7, from the days since 1970-01-01 (a Thursday).
fn weekday(epoch: i64) -> u8 {
    ((epoch.div_euclid(86_400) + 3).rem_euclid(7) + 1) as u8
}

fn cts_value() -> [u8; 10] {
    if !clock::is_set() {
        return [0; 10];
    }
    let (epoch, ms) = clock::now();
    let l = clock::local(epoch);
    let y = (l.year as u16).to_le_bytes();
    let local_epoch = clock::from_local(&l);
    [y[0], y[1], l.month, l.day, l.hour, l.minute, l.second, weekday(local_epoch), (ms as u32 * 256 / 1000) as u8, 0]
}

fn days_in_month(year: i32, month: u8) -> u8 {
    match month {
        2 if (year % 4 == 0 && year % 100 != 0) || year % 400 == 0 => 29,
        2 => 28,
        4 | 6 | 9 | 11 => 30,
        _ => 31,
    }
}

/// Sets the clock and the DS3231 from a Current Time value (local time).
fn write_cts(d: &[u8]) -> bool {
    if d.len() < 7 {
        return false;
    }
    let year = u16::from_le_bytes([d[0], d[1]]) as i32;
    let (month, day, hour, minute, second) = (d[2], d[3], d[4], d[5], d[6]);
    if !(2000..=2099).contains(&year)
        || !(1..=12).contains(&month)
        || day == 0
        || day > days_in_month(year, month)
        || hour > 23
        || minute > 59
        || second > 59
    {
        return false;
    }
    let t = clock::from_local(&Local { year, month, day, hour, minute, second });
    clock::set_now(t, 0);
    if let Some(rtc) = RTC.lock().unwrap().as_mut() {
        if let Err(e) = rtc.write(t) {
            log::warn!("ble: rtc write failed: {e}");
        }
    }
    log::info!("ble: time set to {year}-{month:02}-{day:02} {hour:02}:{minute:02}:{second:02}");
    true
}

/// Standard-time offset from UTC in seconds, and whether summer time is in use, for the TZ rule
/// that is active now (read from January and July of this year).
fn tz_now() -> (i32, bool) {
    let (epoch, _) = clock::now();
    let year = clock::local(epoch).year;
    let at = |month: u8| {
        let utc = clock::from_local(&Local { year, month, day: 15, hour: 12, minute: 0, second: 0 });
        // from_local applies the rule; local(utc) - utc is the offset at that moment.
        let l = clock::local(utc);
        let as_utc = days_from_civil(l.year, l.month, l.day) * 86_400
            + l.hour as i64 * 3600
            + l.minute as i64 * 60
            + l.second as i64;
        (as_utc - utc) as i32
    };
    let (jan, jul) = (at(1), at(7));
    (jan.min(jul), jan != jul)
}

/// Days since 1970-01-01 for a proleptic Gregorian date.
fn days_from_civil(y: i32, m: u8, d: u8) -> i64 {
    let y = if m <= 2 { y - 1 } else { y } as i64;
    let era = y.div_euclid(400);
    let yoe = y - era * 400;
    let m = m as i64;
    let doy = (153 * (if m > 2 { m - 3 } else { m + 9 }) + 2) / 5 + d as i64 - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146_097 + doe - 719_468
}

/// A POSIX TZ rule for a standard offset in quarter hours east of UTC, with EU summer time
/// (last Sunday of March to last Sunday of October, at 01:00 UTC) when `dst` is set.
fn posix_tz(quarters: i8, dst: bool) -> (String, String) {
    let hm = |q: i32| format!("{}{:02}{:02}", if q < 0 { "-" } else { "+" }, q.abs() / 4, q.abs() % 4 * 15);
    let posix_off = |q: i32| {
        // POSIX counts west of UTC as positive.
        let m = -q * 15;
        let sign = if m < 0 { "-" } else { "" };
        format!("{sign}{}:{:02}", m.abs() / 60, m.abs() % 60)
    };
    let q = quarters as i32;
    let h = hm(q);
    let name = format!("UTC{}:{}", &h[..3], &h[3..]);
    let mut tz = format!("<{}>{}", hm(q), posix_off(q));
    if dst {
        // EU rules switch at 01:00 UTC: local standard time 01:00 + offset in spring, local summer
        // time 01:00 + offset + 1 h in autumn.
        let start = 60 + q * 15;
        let end = start + 60;
        let t = |m: i32| format!("{}:{:02}", m / 60, m.rem_euclid(60));
        tz += &format!("<{}>,M3.5.0/{},M10.5.0/{}", hm(q + 4), t(start), t(end));
    }
    (name, tz)
}

fn percent_to_level(p: u8) -> u8 {
    ((p as u16 + 5) / 10).min(10) as u8
}

fn settings_value(s: &Settings) -> [u8; 14] {
    let mut flags = 0;
    if !s.hour12 {
        flags |= SF_24H;
    }
    if s.night_enabled {
        flags |= SF_NIGHT;
    }
    if s.cathode_care {
        flags |= SF_SHORT_ACP;
    }
    if s.leading_zero {
        flags |= SF_LEADING_ZERO;
    }
    if s.dots == Dots::Blink {
        flags |= SF_BLINK;
    }
    let (off, dst) = tz_now();
    if dst {
        flags |= SF_DST;
    }
    let hv = HV_TARGET_DV.to_le_bytes();
    let pwm = PWM_HZ.to_le_bytes();
    [
        s.brightness * 10,
        flags,
        (s.night_start / 60) as u8,
        (s.night_start % 60) as u8,
        (s.night_end / 60) as u8,
        (s.night_end % 60) as u8,
        s.night_brightness * 10,
        60, // the digit run is hourly
        hv[0],
        hv[1],
        (off / 900) as i8 as u8,
        s.date_every,
        pwm[0],
        pwm[1],
    ]
}

/// Applies a Settings write. Returns false (ATT error 0x13) for a bad length or value.
fn write_settings(app: &Mutex<App>, d: &[u8]) -> bool {
    if ![8, 10, 12, 14].contains(&d.len()) {
        return false;
    }
    let (bright, flags, ns_h, ns_m, ne_h, ne_m, night_b) = (d[0], d[1], d[2], d[3], d[4], d[5], d[6]);
    if bright > 100 || night_b > 100 || ns_h > 23 || ne_h > 23 || ns_m > 59 || ne_m > 59 {
        return false;
    }
    if d.len() >= 10 && !(1450..=1850).contains(&u16::from_le_bytes([d[8], d[9]])) {
        return false;
    }
    let tz = if d.len() >= 12 { d[10] as i8 } else { 4 };
    if !(-48..=56).contains(&tz) {
        return false;
    }
    if d.len() >= 14 && !(100..=2000).contains(&u16::from_le_bytes([d[12], d[13]])) {
        return false;
    }
    let dst = if d.len() >= 12 { flags & SF_DST != 0 } else { true };

    let mut a = app.lock().unwrap();
    let s = &mut a.settings;
    s.brightness = percent_to_level(bright).max(1);
    s.hour12 = flags & SF_24H == 0;
    s.night_enabled = flags & SF_NIGHT != 0;
    s.cathode_care = flags & SF_SHORT_ACP != 0;
    s.leading_zero = flags & SF_LEADING_ZERO != 0;
    s.dots = match (flags & SF_BLINK != 0, s.dots) {
        (true, _) => Dots::Blink,
        (false, Dots::Blink) => Dots::On,
        (false, d) => d,
    };
    s.night_start = ns_h as u16 * 60 + ns_m as u16;
    s.night_end = ne_h as u16 * 60 + ne_m as u16;
    s.night_brightness = percent_to_level(night_b);
    if d.len() >= 12 {
        s.date_every = d[11];
    }
    // Only replace the time zone when it actually differs, so a named zone from the web page
    // ("Europe/Oslo") stays as it is.
    let (off, cur_dst) = tz_now();
    if (off / 900) as i8 != tz || cur_dst != dst {
        let (name, rule) = posix_tz(tz, dst);
        log::info!("ble: time zone {name} ({rule})");
        s.tz_name = name;
        s.tz = rule.clone();
        clock::set_timezone(&rule);
    }
    s.clamp();
    a.save = true;
    true
}

fn status_value(a: &App) -> [u8; 14] {
    // Input OK from about 10.5 V; without the divider (reads near 0) assume it is fine.
    let vin = a.status.vin_mv;
    let mut flags = ST_BOARD_2017;
    if vin < 1000 || vin >= 10_500 {
        flags |= ST_INPUT_OK;
    }
    if a.level > 0 {
        flags |= ST_HV_ON;
    }
    if a.status.rtc_ok && clock::is_set() {
        flags |= ST_RTC_VALID;
    }
    if crate::view::in_night(&a.settings, clock::local(clock::now().0).minute_of_day()) {
        flags |= ST_NIGHT;
    }
    if matches!(a.show, Some(Show::Test { .. })) {
        flags |= ST_ACP;
    }
    let mut v = VERSION.split('.').map(|x| x.parse::<u8>().unwrap_or(0));
    let (major, minor) = (v.next().unwrap_or(0), v.next().unwrap_or(0));
    let hv = a.status.hv_dv.to_le_bytes();
    let vin = if vin < 1000 { [0, 0] } else { vin.to_le_bytes() };
    [vin[0], vin[1], 0, 0, 0, 0, 0, flags, 0, a.level * 10, major, minor, hv[0], hv[1]]
}

fn date_frame() -> Frame {
    let l = clock::local(clock::now().0);
    Frame {
        digits: [Some(l.day / 10), Some(l.day % 10), Some(l.month / 10), Some(l.month % 10)],
        dots: Frame::right_dot(1),
    }
}

/// The Bluetooth name: "Nixie <name>", or "Nixie-XXXX" (as the clock's own network) without a name.
/// The web page finds the clock by the "Nixie" prefix either way.
pub fn ble_name(s: &Settings) -> String {
    if s.name.is_empty() {
        crate::net::ap_ssid()
    } else {
        format!("Nixie {}", s.name)
    }
}

/// A name written over BLE: UTF-8, at most `NAME_MAX` bytes, may be padded with zeros, no
/// control characters. `None` if it is not valid.
fn parse_name(d: &[u8]) -> Option<String> {
    let end = d.iter().position(|&c| c == 0).unwrap_or(d.len());
    let s = std::str::from_utf8(&d[..end]).ok()?.trim();
    if s.len() > NAME_MAX || s.chars().any(char::is_control) || d[end..].iter().any(|&c| c != 0) {
        return None;
    }
    Some(clean_name(s))
}

pub fn start(app: Arc<Mutex<App>>) -> anyhow::Result<()> {
    let mut name = ble_name(&app.lock().unwrap().settings);
    let dev = BLEDevice::take();
    BLEDevice::set_device_name(&name)?;
    let server = dev.get_server();
    let adv = dev.get_advertising();

    server.on_connect(|server, desc| {
        log::info!("ble: connected {:?}", desc.address());
        let _ = server.update_conn_params(desc.conn_handle(), 12, 24, 0, 400);
    });
    let a = app.clone();
    server.on_disconnect(move |_desc, reason| {
        log::info!("ble: disconnected ({reason:?})");
        let mut a = a.lock().unwrap();
        if matches!(a.show, Some(Show::Manual { .. })) {
            a.show = None;
        }
    });
    server.advertise_on_disconnect(true);

    // Current Time Service.
    let cts = server.create_service(CTS_SERVICE);
    let time = cts.lock().create_characteristic(
        CTS_CHAR,
        NimbleProperties::READ | NimbleProperties::WRITE | NimbleProperties::NOTIFY,
    );
    time.lock()
        .on_read(|v, _| {
            v.set_value(&cts_value());
        })
        .on_write(|args| {
            if !write_cts(args.recv_data()) {
                args.reject_with_error_code(NOT_ALLOWED);
            }
        });

    // Nixie service.
    let nixie = server.create_service(NIXIE_SERVICE);
    let status = nixie.lock().create_characteristic(STATUS_CHAR, NimbleProperties::READ | NimbleProperties::NOTIFY);
    let a = app.clone();
    status.lock().on_read(move |v, _| {
        let s = status_value(&a.lock().unwrap());
        v.set_value(&s);
    });

    let settings = nixie.lock().create_characteristic(SETTINGS_CHAR, NimbleProperties::READ | NimbleProperties::WRITE);
    let (a, b) = (app.clone(), app.clone());
    settings
        .lock()
        .on_read(move |v, _| {
            let s = a.lock().unwrap().settings.clone();
            v.set_value(&settings_value(&s));
        })
        .on_write(move |args| {
            if !write_settings(&b, args.recv_data()) {
                args.reject_with_error_code(NOT_ALLOWED);
            }
        });

    let control = nixie.lock().create_characteristic(CONTROL_CHAR, NimbleProperties::WRITE);
    let a = app.clone();
    control.lock().on_write(move |args| {
        let d = args.recv_data();
        let mut a = a.lock().unwrap();
        match d {
            [0xA0] => a.show = Some(Show::Test { since: Instant::now() }),
            [0xA1] => {
                if matches!(a.show, Some(Show::Test { .. })) {
                    a.show = None;
                }
            }
            [0xA2] => {
                a.show = Some(Show::Number { frame: date_frame(), until: Instant::now() + Duration::from_secs(5) })
            }
            _ => args.reject_with_error_code(NOT_ALLOWED),
        }
    });

    let display = nixie.lock().create_characteristic(DISPLAY_CHAR, NimbleProperties::WRITE);
    let a = app.clone();
    display.lock().on_write(move |args| {
        let d = args.recv_data();
        if d.len() != 6 || d[0] > 1 || d[1..5].iter().any(|&x| x > 9 && x != 0xFF) {
            args.reject_with_error_code(NOT_ALLOWED);
            return;
        }
        let mut a = a.lock().unwrap();
        if d[0] == 0 {
            if matches!(a.show, Some(Show::Manual { .. })) {
                a.show = None;
            }
        } else {
            let digits = core::array::from_fn(|i| if d[1 + i] == 0xFF { None } else { Some(d[1 + i]) });
            a.show = Some(Show::Manual { frame: Frame { digits, dots: d[5] } });
        }
    });

    // The clock's name: read gives it padded with zeros to 14 bytes, a write saves it and the
    // advertised name follows within half a second (below).
    let name_ch = nixie.lock().create_characteristic(NAME_CHAR, NimbleProperties::READ | NimbleProperties::WRITE);
    let (a, b) = (app.clone(), app.clone());
    name_ch
        .lock()
        .on_read(move |v, _| {
            let mut buf = [0u8; NAME_MAX];
            let n = a.lock().unwrap().settings.name.clone();
            buf[..n.len()].copy_from_slice(n.as_bytes());
            v.set_value(&buf);
        })
        .on_write(move |args| match parse_name(args.recv_data()) {
            Some(n) => {
                log::info!("ble: name \"{n}\"");
                let mut a = b.lock().unwrap();
                a.settings.name = n;
                a.save = true;
            }
            None => args.reject_with_error_code(NOT_ALLOWED),
        });

    adv.lock().set_data(BLEAdvertisementData::new().name(&name).add_service_uuid(NIXIE_SERVICE))?;
    adv.lock().start()?;
    log::info!("ble: advertising as {name}");

    // Notifies the time every minute and the status when it changes.
    std::thread::Builder::new().stack_size(4 * 1024).spawn(move || {
        let mut last_status = [0u8; 14];
        let mut last_minute = 255;
        loop {
            std::thread::sleep(Duration::from_millis(500));
            // A new name from the app or the clock's web page: advertise it. While connected the
            // new data is used when advertising starts again after the disconnect.
            let want = ble_name(&app.lock().unwrap().settings);
            if want != name {
                name = want;
                log::info!("ble: advertising as {name}");
                let _ = BLEDevice::set_device_name(&name);
                let mut adv = adv.lock();
                let idle = server.connected_count() == 0;
                if idle {
                    let _ = adv.stop();
                }
                let _ = adv.set_data(BLEAdvertisementData::new().name(&name).add_service_uuid(NIXIE_SERVICE));
                if idle {
                    let _ = adv.start();
                }
            }
            if server.connected_count() == 0 {
                continue;
            }
            let s = status_value(&app.lock().unwrap());
            if s != last_status {
                last_status = s;
                status.lock().set_value(&s).notify();
            }
            let t = cts_value();
            if t[5] != last_minute {
                last_minute = t[5];
                time.lock().set_value(&t).notify();
            }
        }
    })?;
    Ok(())
}

