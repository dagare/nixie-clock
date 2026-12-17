//! Time: the system clock (UTC, set from the DS3231 at start and from NTP when online), the
//! local time through the POSIX TZ string (handles summer time), and the DS3231 itself.

use esp_idf_svc::hal::delay::BLOCK;
use esp_idf_svc::hal::i2c::I2cDriver;
use esp_idf_svc::sys;

const DS3231: u8 = 0x68;

/// Local broken-down time.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Local {
    pub year: i32,
    pub month: u8,
    pub day: u8,
    pub hour: u8,
    pub minute: u8,
    pub second: u8,
}

impl Local {
    pub fn minute_of_day(&self) -> u16 {
        self.hour as u16 * 60 + self.minute as u16
    }
}

/// Seconds since 1970 (UTC) and the millisecond within the second.
pub fn now() -> (i64, u16) {
    let mut tv = sys::timeval { tv_sec: 0, tv_usec: 0 };
    unsafe { sys::gettimeofday(&mut tv, core::ptr::null_mut()) };
    (tv.tv_sec as i64, (tv.tv_usec / 1000) as u16)
}

pub fn set_now(epoch: i64, millis: u16) {
    let tv = sys::timeval { tv_sec: epoch as _, tv_usec: (millis as i32 * 1000) as _ };
    unsafe { sys::settimeofday(&tv, core::ptr::null()) };
}

/// True once the clock holds a plausible time (after 2024).
pub fn is_set() -> bool {
    now().0 > 1_704_067_200
}

pub fn set_timezone(posix: &str) {
    std::env::set_var("TZ", posix);
    unsafe { sys::tzset() };
}

pub fn local(epoch: i64) -> Local {
    let t: sys::time_t = epoch as _;
    let mut tm: sys::tm = unsafe { core::mem::zeroed() };
    unsafe { sys::localtime_r(&t, &mut tm) };
    Local {
        year: tm.tm_year + 1900,
        month: (tm.tm_mon + 1) as u8,
        day: tm.tm_mday as u8,
        hour: tm.tm_hour as u8,
        minute: tm.tm_min as u8,
        second: tm.tm_sec as u8,
    }
}

/// Local time back to UTC seconds (mktime uses TZ).
pub fn from_local(l: &Local) -> i64 {
    let mut tm: sys::tm = unsafe { core::mem::zeroed() };
    tm.tm_year = l.year - 1900;
    tm.tm_mon = l.month as i32 - 1;
    tm.tm_mday = l.day as i32;
    tm.tm_hour = l.hour as i32;
    tm.tm_min = l.minute as i32;
    tm.tm_sec = l.second as i32;
    tm.tm_isdst = -1;
    unsafe { sys::mktime(&mut tm) as i64 }
}

// --- civil date <-> days (UTC, for the RTC) ------------------------------------------------------

fn days_from_civil(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = y.div_euclid(400);
    let yoe = y - era * 400;
    let mp = (m + 9) % 12;
    let doy = (153 * mp + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146_097 + doe - 719_468
}

fn civil_from_days(z: i64) -> (i64, i64, i64) {
    let z = z + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    (yoe + era * 400 + if m <= 2 { 1 } else { 0 }, m, d)
}

fn bcd(v: u8) -> u8 {
    (v / 10) << 4 | (v % 10)
}

fn unbcd(v: u8) -> u8 {
    (v >> 4) * 10 + (v & 0x0f)
}

/// The DS3231 on the ZS-042 module. It keeps UTC.
pub struct Rtc {
    i2c: I2cDriver<'static>,
}

impl Rtc {
    pub fn new(mut i2c: I2cDriver<'static>) -> Self {
        // SQW shares NodeMCU D0 with the MIN button. Keep it an idle open-drain interrupt pin
        // (INTCN = 1, alarms off: the power-on value), and clear any old alarm flag so it is not
        // pulled low. Old firmware may have left a square wave on, which would look like presses.
        let _ = i2c.write(DS3231, &[0x0e, 0x1c], BLOCK);
        let mut st = [0u8];
        if i2c.write_read(DS3231, &[0x0f], &mut st, BLOCK).is_ok() && st[0] & 0x03 != 0 {
            let _ = i2c.write(DS3231, &[0x0f, st[0] & !0x03], BLOCK);
        }
        Self { i2c }
    }

    /// UTC seconds, or None if the oscillator has stopped (time lost) or the chip is missing.
    pub fn read(&mut self) -> anyhow::Result<Option<i64>> {
        let mut r = [0u8; 7];
        self.i2c.write_read(DS3231, &[0x00], &mut r, BLOCK)?;
        let mut status = [0u8];
        self.i2c.write_read(DS3231, &[0x0f], &mut status, BLOCK)?;
        if status[0] & 0x80 != 0 {
            return Ok(None);
        }
        let sec = unbcd(r[0] & 0x7f) as i64;
        let min = unbcd(r[1] & 0x7f) as i64;
        let hour = unbcd(r[2] & 0x3f) as i64;
        let day = unbcd(r[4] & 0x3f) as i64;
        let month = unbcd(r[5] & 0x1f) as i64;
        let year = 2000 + unbcd(r[6]) as i64;
        if !(1..=12).contains(&month) || !(1..=31).contains(&day) {
            return Ok(None);
        }
        Ok(Some(days_from_civil(year, month, day) * 86_400 + hour * 3600 + min * 60 + sec))
    }

    pub fn write(&mut self, epoch: i64) -> anyhow::Result<()> {
        let days = epoch.div_euclid(86_400);
        let s = epoch.rem_euclid(86_400);
        let (y, m, d) = civil_from_days(days);
        let dow = ((days + 3).rem_euclid(7) + 1) as u8; // 1 = Monday
        let regs = [
            0x00,
            bcd((s % 60) as u8),
            bcd((s / 60 % 60) as u8),
            bcd((s / 3600) as u8),
            dow,
            bcd(d as u8),
            bcd(m as u8),
            bcd((y - 2000).clamp(0, 99) as u8),
        ];
        self.i2c.write(DS3231, &regs, BLOCK)?;
        // Clear the "oscillator stopped" flag.
        let mut status = [0u8];
        self.i2c.write_read(DS3231, &[0x0f], &mut status, BLOCK)?;
        self.i2c.write(DS3231, &[0x0f, status[0] & !0x80], BLOCK)?;
        Ok(())
    }

    /// The chip's own temperature sensor, °C in quarter degrees.
    pub fn temperature(&mut self) -> anyhow::Result<f32> {
        let mut r = [0u8; 2];
        self.i2c.write_read(DS3231, &[0x11], &mut r, BLOCK)?;
        Ok(r[0] as i8 as f32 + (r[1] >> 6) as f32 * 0.25)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn civil_round_trip() {
        for z in [-1, 0, 19_000, 20_454, 30_000] {
            let (y, m, d) = civil_from_days(z);
            assert_eq!(days_from_civil(y, m, d), z);
        }
        assert_eq!(days_from_civil(2026, 12, 15), 20_802);
    }
}
