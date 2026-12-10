//! Dato/tid, BCD-konvertering for RTC-en (RV-3032) og koding av BLE Current Time
//! Service (CTS, characteristic 0x2A2B).

/// Dato og klokkeslett. RTC-en holder UTC; visningen regnes om til lokal tid med
/// [`utc_to_local`] (tidssone og EU-sommertid fra innstillingene). Tid fra telefonen er lokal
/// og regnes tilbake med [`local_to_utc`].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub struct DateTime {
    /// Fullt årstall, 2000–2099 (RTC-en lagrer bare to sifre).
    pub year: u16,
    /// 1–12
    pub month: u8,
    /// 1–31
    pub day: u8,
    /// 0–23
    pub hour: u8,
    /// 0–59
    pub minute: u8,
    /// 0–59
    pub second: u8,
}

impl DateTime {
    pub const fn new(year: u16, month: u8, day: u8, hour: u8, minute: u8, second: u8) -> Self {
        Self { year, month, day, hour, minute, second }
    }

    /// Sjekker at alle felt er innenfor gyldige grenser (inkl. skuddår).
    pub fn is_valid(&self) -> bool {
        (2000..=2099).contains(&self.year)
            && (1..=12).contains(&self.month)
            && self.day >= 1
            && self.day <= days_in_month(self.year, self.month)
            && self.hour < 24
            && self.minute < 60
            && self.second < 60
    }

    /// Ukedag etter ISO 8601 / CTS: 1 = mandag … 7 = søndag.
    pub fn weekday(&self) -> u8 {
        // Sakamotos algoritme gir 0 = søndag.
        const T: [u16; 12] = [0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4];
        let mut y = self.year;
        if self.month < 3 {
            y -= 1;
        }
        let d = (y + y / 4 - y / 100 + y / 400 + T[(self.month - 1) as usize] + self.day as u16) % 7;
        if d == 0 { 7 } else { d as u8 }
    }

    /// Time i 12-timersformat (1–12).
    pub fn hour12(&self) -> u8 {
        match self.hour % 12 {
            0 => 12,
            h => h,
        }
    }

    /// Minutter siden midnatt.
    pub fn minute_of_day(&self) -> u16 {
        self.hour as u16 * 60 + self.minute as u16
    }
}

// ---------------------------------------------------------------------------
// Tidssone og sommertid (EU-regler)
// ---------------------------------------------------------------------------

/// Dager siden 2000-01-01.
fn days_since_2000(year: u16, month: u8, day: u8) -> u32 {
    let mut d = 0u32;
    for y in 2000..year {
        d += if is_leap_year(y) { 366 } else { 365 };
    }
    for m in 1..month {
        d += days_in_month(year, m) as u32;
    }
    d + day as u32 - 1
}

impl DateTime {
    /// Minutter siden 2000-01-01 00:00 (sekundene telles ikke).
    pub fn minutes_since_2000(&self) -> u32 {
        days_since_2000(self.year, self.month, self.day) * 1440 + self.minute_of_day() as u32
    }

    /// Fra minutter siden 2000-01-01, med gitte sekunder.
    pub fn from_minutes_since_2000(min: u32, second: u8) -> Self {
        let mut days = min / 1440;
        let mod_ = min % 1440;
        let mut year = 2000;
        loop {
            let len = if is_leap_year(year) { 366 } else { 365 };
            if days < len {
                break;
            }
            days -= len;
            year += 1;
        }
        let mut month = 1;
        while days >= days_in_month(year, month) as u32 {
            days -= days_in_month(year, month) as u32;
            month += 1;
        }
        Self::new(year, month, days as u8 + 1, (mod_ / 60) as u8, (mod_ % 60) as u8, second)
    }

    /// Legger til (eller trekker fra) minutter.
    pub fn add_minutes(&self, delta: i32) -> Self {
        let m = (self.minutes_since_2000() as i64 + delta as i64).max(0) as u32;
        Self::from_minutes_since_2000(m, self.second)
    }
}

/// Dag i måneden for siste søndag i `month`.
fn last_sunday(year: u16, month: u8) -> u8 {
    let last = days_in_month(year, month);
    let wd = DateTime::new(year, month, last, 0, 0, 0).weekday(); // 7 = søndag
    last - (wd % 7)
}

/// Gjelder EU-sommertid ved dette UTC-tidspunktet? Fra siste søndag i mars kl. 01:00 UTC til
/// siste søndag i oktober kl. 01:00 UTC.
pub fn eu_dst_active(utc: &DateTime) -> bool {
    let start = DateTime::new(utc.year, 3, last_sunday(utc.year, 3), 1, 0, 0).minutes_since_2000();
    let end = DateTime::new(utc.year, 10, last_sunday(utc.year, 10), 1, 0, 0).minutes_since_2000();
    (start..end).contains(&utc.minutes_since_2000())
}

/// UTC → lokal tid. `offset_min` er normaltid (Oslo: +60).
pub fn utc_to_local(utc: &DateTime, offset_min: i16, eu_dst: bool) -> DateTime {
    let dst = if eu_dst && eu_dst_active(utc) { 60 } else { 0 };
    utc.add_minutes(offset_min as i32 + dst)
}

/// Lokal tid → UTC. Den doble timen om høsten tolkes som sommertid (første gang).
pub fn local_to_utc(local: &DateTime, offset_min: i16, eu_dst: bool) -> DateTime {
    let std = local.add_minutes(-(offset_min as i32));
    if eu_dst && eu_dst_active(&std.add_minutes(-60)) {
        std.add_minutes(-60)
    } else {
        std
    }
}

pub fn is_leap_year(year: u16) -> bool {
    (year % 4 == 0 && year % 100 != 0) || year % 400 == 0
}

pub fn days_in_month(year: u16, month: u8) -> u8 {
    match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if is_leap_year(year) => 29,
        2 => 28,
        _ => 0,
    }
}

pub const fn to_bcd(v: u8) -> u8 {
    ((v / 10) << 4) | (v % 10)
}

pub const fn from_bcd(v: u8) -> u8 {
    (v >> 4) * 10 + (v & 0x0F)
}

// ---------------------------------------------------------------------------
// RTC-registrene (sek, min, time, ukedag, dato, måned, år): RV-3032-C7 har dem på 0x01–0x07
// (RV-3028 på 0x00–0x06), med samme BCD-koding.
// ---------------------------------------------------------------------------

/// Koder tid til de 7 tidsregistrene i RTC-en (24-timersmodus).
pub fn to_rtc_regs(dt: &DateTime) -> [u8; 7] {
    [
        to_bcd(dt.second),
        to_bcd(dt.minute),
        to_bcd(dt.hour),
        // Ukedag er 0–6 i RTC-en; vi bruker 0 = mandag.
        dt.weekday() - 1,
        to_bcd(dt.day),
        to_bcd(dt.month),
        to_bcd((dt.year - 2000) as u8),
    ]
}

/// Dekoder de 7 tidsregistrene fra RTC-en. Returnerer `None` ved ugyldige
/// verdier (f.eks. etter strømbrudd uten backup).
pub fn from_rtc_regs(r: &[u8; 7]) -> Option<DateTime> {
    let dt = DateTime {
        second: from_bcd(r[0] & 0x7F),
        minute: from_bcd(r[1] & 0x7F),
        hour: from_bcd(r[2] & 0x3F),
        day: from_bcd(r[4] & 0x3F),
        month: from_bcd(r[5] & 0x1F),
        year: 2000 + from_bcd(r[6]) as u16,
    };
    dt.is_valid().then_some(dt)
}

// ---------------------------------------------------------------------------
// Bluetooth Current Time Service, characteristic 0x2A2B «Current Time».
// 10 byte: år (u16 LE), måned, dag, time, minutt, sekund, ukedag (1–7,
// 0 = ukjent), Fractions256, Adjust Reason.
// ---------------------------------------------------------------------------

pub const CTS_LEN: usize = 10;

/// Adjust Reason-bit i CTS.
pub mod adjust_reason {
    pub const MANUAL: u8 = 0x01;
    pub const EXTERNAL_REFERENCE: u8 = 0x02;
    pub const TIME_ZONE_CHANGE: u8 = 0x04;
    pub const DST_CHANGE: u8 = 0x08;
}

pub fn to_cts(dt: &DateTime, reason: u8) -> [u8; CTS_LEN] {
    let y = dt.year.to_le_bytes();
    [y[0], y[1], dt.month, dt.day, dt.hour, dt.minute, dt.second, dt.weekday(), 0, reason]
}

/// Dekoder en CTS «Current Time»-verdi. Godtar også 7 byte (Exact Time 256
/// uten ukedag/fraksjon/årsak) for robusthet mot ulike klienter.
pub fn from_cts(b: &[u8]) -> Option<DateTime> {
    if b.len() < 7 {
        return None;
    }
    let dt = DateTime {
        year: u16::from_le_bytes([b[0], b[1]]),
        month: b[2],
        day: b[3],
        hour: b[4],
        minute: b[5],
        second: b[6],
    };
    dt.is_valid().then_some(dt)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bcd_roundtrip() {
        for v in 0..100u8 {
            assert_eq!(from_bcd(to_bcd(v)), v);
        }
        assert_eq!(to_bcd(59), 0x59);
    }

    #[test]
    fn weekday_known_dates() {
        // 5. november 2026 er en torsdag.
        assert_eq!(DateTime::new(2026, 11, 5, 0, 0, 0).weekday(), 4);
        // 1. januar 2000 var en lørdag.
        assert_eq!(DateTime::new(2000, 1, 1, 0, 0, 0).weekday(), 6);
        // 29. februar 2024 var en torsdag.
        assert_eq!(DateTime::new(2024, 2, 29, 0, 0, 0).weekday(), 4);
        // Søndag = 7
        assert_eq!(DateTime::new(2026, 11, 8, 0, 0, 0).weekday(), 7);
    }

    #[test]
    fn validity() {
        assert!(DateTime::new(2024, 2, 29, 23, 59, 59).is_valid());
        assert!(!DateTime::new(2025, 2, 29, 0, 0, 0).is_valid());
        assert!(!DateTime::new(2026, 13, 1, 0, 0, 0).is_valid());
        assert!(!DateTime::new(2026, 1, 1, 24, 0, 0).is_valid());
        assert!(!DateTime::new(1999, 1, 1, 0, 0, 0).is_valid());
    }

    #[test]
    fn rtc_regs_roundtrip() {
        let dt = DateTime::new(2026, 11, 5, 21, 7, 42);
        let regs = to_rtc_regs(&dt);
        assert_eq!(regs, [0x42, 0x07, 0x21, 3, 0x05, 0x11, 0x26]);
        assert_eq!(from_rtc_regs(&regs), Some(dt));
        assert_eq!(from_rtc_regs(&[0; 7]), None); // dag/måned 0 er ugyldig
    }

    #[test]
    fn cts_roundtrip() {
        let dt = DateTime::new(2026, 11, 5, 21, 7, 42);
        let b = to_cts(&dt, adjust_reason::MANUAL);
        assert_eq!(b, [0xEA, 0x07, 11, 5, 21, 7, 42, 4, 0, 1]);
        assert_eq!(from_cts(&b), Some(dt));
        assert_eq!(from_cts(&b[..7]), Some(dt));
        assert_eq!(from_cts(&b[..6]), None);
    }

    #[test]
    fn minutes_roundtrip() {
        for dt in [
            DateTime::new(2000, 1, 1, 0, 0, 5),
            DateTime::new(2024, 2, 29, 23, 59, 0),
            DateTime::new(2026, 12, 31, 12, 34, 56),
            DateTime::new(2099, 12, 31, 23, 59, 59),
        ] {
            assert_eq!(DateTime::from_minutes_since_2000(dt.minutes_since_2000(), dt.second), dt);
        }
        assert_eq!(DateTime::new(2026, 12, 31, 23, 30, 0).add_minutes(60), DateTime::new(2027, 1, 1, 0, 30, 0));
        assert_eq!(DateTime::new(2026, 3, 1, 0, 30, 0).add_minutes(-60), DateTime::new(2026, 2, 28, 23, 30, 0));
    }

    #[test]
    fn eu_dst_oslo() {
        // 2026: sommertid 29. mars 01:00 UTC til 25. oktober 01:00 UTC.
        assert!(!eu_dst_active(&DateTime::new(2026, 3, 29, 0, 59, 0)));
        assert!(eu_dst_active(&DateTime::new(2026, 3, 29, 1, 0, 0)));
        assert!(eu_dst_active(&DateTime::new(2026, 10, 25, 0, 59, 0)));
        assert!(!eu_dst_active(&DateTime::new(2026, 10, 25, 1, 0, 0)));
        // Vinter: UTC+1, sommer: UTC+2
        assert_eq!(utc_to_local(&DateTime::new(2026, 1, 10, 12, 0, 0), 60, true), DateTime::new(2026, 1, 10, 13, 0, 0));
        assert_eq!(utc_to_local(&DateTime::new(2026, 7, 10, 12, 0, 0), 60, true), DateTime::new(2026, 7, 10, 14, 0, 0));
        assert_eq!(utc_to_local(&DateTime::new(2026, 7, 10, 12, 0, 0), 60, false), DateTime::new(2026, 7, 10, 13, 0, 0));
        // Overgangene: 02:00 → 03:00 om våren, 03:00 → 02:00 om høsten (lokal tid)
        assert_eq!(utc_to_local(&DateTime::new(2026, 3, 29, 0, 59, 0), 60, true).hour, 1);
        assert_eq!(utc_to_local(&DateTime::new(2026, 3, 29, 1, 0, 0), 60, true).hour, 3);
        assert_eq!(utc_to_local(&DateTime::new(2026, 10, 25, 0, 59, 0), 60, true).minute_of_day(), 2 * 60 + 59);
        assert_eq!(utc_to_local(&DateTime::new(2026, 10, 25, 1, 0, 0), 60, true).minute_of_day(), 2 * 60);
        // Tilbake til UTC
        for utc in [
            DateTime::new(2026, 1, 10, 12, 0, 7),
            DateTime::new(2026, 7, 10, 12, 0, 7),
            DateTime::new(2026, 3, 29, 1, 30, 0),
            DateTime::new(2026, 10, 25, 0, 30, 0),
            DateTime::new(2026, 12, 31, 23, 30, 0),
        ] {
            assert_eq!(local_to_utc(&utc_to_local(&utc, 60, true), 60, true), utc);
        }
    }

    #[test]
    fn hour12() {
        assert_eq!(DateTime::new(2026, 1, 1, 0, 0, 0).hour12(), 12);
        assert_eq!(DateTime::new(2026, 1, 1, 12, 0, 0).hour12(), 12);
        assert_eq!(DateTime::new(2026, 1, 1, 13, 0, 0).hour12(), 1);
    }
}
