//! Byte-format for de egendefinerte BLE-karakteristikkene. Se
//! `docs/ble-protokoll.md` – nettsida (`web/index.html`) bruker samme format.
//! Alle flerbyte-felt er little-endian.

/// 128-bit UUID-er (tekstform, brukes av `#[gatt_service]` i firmware).
pub mod uuid {
    pub const NIXIE_SERVICE: &str = "8f1e0001-5a2b-4c3d-9e4f-6a7b8c9d0e1f";
    pub const STATUS: &str = "8f1e0002-5a2b-4c3d-9e4f-6a7b8c9d0e1f";
    pub const SETTINGS: &str = "8f1e0003-5a2b-4c3d-9e4f-6a7b8c9d0e1f";
    pub const CONTROL: &str = "8f1e0004-5a2b-4c3d-9e4f-6a7b8c9d0e1f";
    pub const DFU_CTRL: &str = "8f1e0005-5a2b-4c3d-9e4f-6a7b8c9d0e1f";
    pub const DFU_DATA: &str = "8f1e0006-5a2b-4c3d-9e4f-6a7b8c9d0e1f";
    pub const DISPLAY: &str = "8f1e0007-5a2b-4c3d-9e4f-6a7b8c9d0e1f";
    pub const NAME: &str = "8f1e0008-5a2b-4c3d-9e4f-6a7b8c9d0e1f";
}

/// Navnet på klokka (NAME, les/skriv): 0–`MAX_LEN` byte UTF-8 uten kontrolltegn, fylt ut med 0 ved
/// lesing. Tomt navn gir standardnavnet `Nixie-XXXX`. Med et navn kringkaster klokka
/// `Nixie <navn>`, så nettsida finner den fortsatt på prefikset.
pub mod name {
    pub const MAX_LEN: usize = 14;
    pub const PREFIX: &[u8] = b"Nixie";
    /// Lengste navn som kringkastes: `Nixie ` + navnet.
    pub const ADV_MAX: usize = PREFIX.len() + 1 + MAX_LEN;

    /// Navn skrevet over BLE: fjerner 0-utfylling og mellomrom i endene. `None` hvis det er for
    /// langt, ikke er UTF-8 eller har kontrolltegn.
    pub fn parse(b: &[u8]) -> Option<([u8; MAX_LEN], usize)> {
        let end = b.iter().position(|&c| c == 0).unwrap_or(b.len());
        let s = core::str::from_utf8(&b[..end]).ok()?.trim();
        if s.len() > MAX_LEN || s.chars().any(char::is_control) || b[end..].iter().any(|&c| c != 0) {
            return None;
        }
        let mut out = [0u8; MAX_LEN];
        out[..s.len()].copy_from_slice(s.as_bytes());
        Some((out, s.len()))
    }

    /// Navnet klokka kringkaster: `Nixie <navn>`, eller `Nixie-XXXX` (de to siste bytene av
    /// BLE-adressen, lagret little-endian) uten navn. Returnerer lengden.
    pub fn advertised(name: &[u8], addr: &[u8; 6], out: &mut [u8; ADV_MAX]) -> usize {
        const HEX: &[u8; 16] = b"0123456789ABCDEF";
        let p = PREFIX.len();
        out[..p].copy_from_slice(PREFIX);
        if name.is_empty() {
            out[p] = b'-';
            for (i, b) in [addr[1], addr[0]].iter().enumerate() {
                out[p + 1 + 2 * i] = HEX[(b >> 4) as usize];
                out[p + 2 + 2 * i] = HEX[(b & 0xF) as usize];
            }
            p + 5
        } else {
            let n = name.len().min(MAX_LEN);
            out[p] = b' ';
            out[p + 1..p + 1 + n].copy_from_slice(&name[..n]);
            p + 1 + n
        }
    }
}

/// Manuell styring av rørene (DISPLAY, skriv 6 byte), se `display::manual_frame`:
/// `[modus, siffer N1, N2, N3, N4, desimalpunkter]`. Siffer 0–9, 0xFF = slukket.
/// Desimalpunkter: bit 2t = venstre og bit 2t+1 = høyre punkt i rør t (0 = N1).
/// Modus 0 gir klokka tilbake, 1 viser bildet til modus 0 eller frakobling.
pub mod manual {
    pub const LEN: usize = 6;
    pub const MODE_CLOCK: u8 = 0;
    pub const MODE_MANUAL: u8 = 1;
    pub const DIGIT_OFF: u8 = 0xFF;
}

/// Firmwareoppdatering over BLE (se docs/ble-protokoll.md).
pub mod dfu {
    /// DFU_CTRL: `[START, størrelse u32 LE]` – nullstill og start ny overføring
    pub const START: u8 = 0x01;
    /// DFU_CTRL: `[FINISH, crc32 u32 LE]` – kontroller, merk som oppdatert og start på nytt
    pub const FINISH: u8 = 0x02;
    /// DFU_CTRL: `[ABORT]`
    pub const ABORT: u8 = 0x03;
    /// Kvittering (notify på DFU_CTRL) for biter skrevet *uten svar* til DFU_DATA (firmware 1.5+):
    /// `[DATA, status, mottatt u32 LE]`. OK etter hver bit; ved feil (typisk tapt bit, så offset
    /// ikke stemmer) kommer én feilkvittering, og senere biter ignoreres til klienten fortsetter fra
    /// `mottatt`.
    pub const DATA: u8 = 0x04;
    /// Svar (notify på DFU_CTRL): `[kommando, status, mottatt u32 LE]`
    pub const OK: u8 = 0x00;
    pub const ERR_STATE: u8 = 0x01;
    pub const ERR_SIZE: u8 = 0x02;
    pub const ERR_OFFSET: u8 = 0x03;
    pub const ERR_FLASH: u8 = 0x04;
    pub const ERR_CRC: u8 = 0x05;
    /// Maks nyttelast per DFU_DATA-skriving (etter 4 byte offset). 4 + 240 = 244 byte = ATT-MTU 247 − 3.
    /// Firmware før 1.3 tok maks 64; nettsida prøver 240 først og faller tilbake.
    pub const MAX_CHUNK: usize = 240;
}

/// CRC-32 (IEEE 802.3 / ISO-HDLC, samme som zlib) – trinnvis: start med
/// `0xFFFF_FFFF`, mat med `crc32_update`, og avslutt med `!crc`.
pub const fn crc32_update(mut crc: u32, data: &[u8]) -> u32 {
    let mut i = 0;
    while i < data.len() {
        crc ^= data[i] as u32;
        let mut k = 0;
        while k < 8 {
            crc = if crc & 1 != 0 { (crc >> 1) ^ 0xEDB8_8320 } else { crc >> 1 };
            k += 1;
        }
        i += 1;
    }
    crc
}

pub const fn crc32(data: &[u8]) -> u32 {
    !crc32_update(0xFFFF_FFFF, data)
}

/// Kommandoer til kontroll-karakteristikken (skriv 1 byte).
pub mod command {
    /// Start bootloaderen i USB DFU-modus (for `dfu-util` over USB-C).
    pub const ENTER_USB_DFU: u8 = 0xB0;
    /// Start den lange ACP-runden nå (samme som om natta).
    pub const ACP_START: u8 = 0xA0;
    /// Stopp en ACP-runde som går.
    pub const ACP_STOP: u8 = 0xA1;
    /// Vis datoen nå (samme animasjon som den jevnlige datovisningen).
    pub const SHOW_DATE: u8 = 0xA2;
    /// Påskeegg: vis π med 100 desimaler (firmware 1.7+).
    pub const SHOW_PI: u8 = 0xA3;
}

pub const FW_VERSION: (u8, u8) = (1, 10);

// ---------------------------------------------------------------------------
// Settings (les/skriv), 14 byte (8, 10 og 12 byte fra eldre klienter godtas)
// ---------------------------------------------------------------------------

pub const SETTINGS_LEN: usize = 14;
/// Lengden før 170 V-innstillingen kom med.
pub const SETTINGS_LEN_V1: usize = 8;
/// Lengden før tidssonen kom med.
pub const SETTINGS_LEN_V2: usize = 10;
/// Lengden før PWM-frekvensen kom med (firmware 1.2–1.8).
pub const SETTINGS_LEN_V3: usize = 12;
/// PWM-frekvens for lysstyrken (G/BL) i Hz. Lavere frekvens gir færre tenninger av rørene.
pub const PWM_HZ_DEFAULT: u16 = 1000;
pub const PWM_HZ_MIN: u16 = 100;
pub const PWM_HZ_MAX: u16 = 2000;
/// Tidssone (normaltid) i kvarter fra UTC. Oslo: +4 (UTC+1).
pub const TZ_DEFAULT_Q: i8 = 4;
pub const TZ_MIN_Q: i8 = -48;
pub const TZ_MAX_Q: i8 = 56;
/// Gyldig område for 170 V-skinna i 0,1 V (samme som `hv::MIN_MV`..`hv::MAX_MV`).
pub const HV_TARGET_MIN_DV: u16 = 1450;
pub const HV_TARGET_MAX_DV: u16 = 1850;
pub const HV_TARGET_DEFAULT_DV: u16 = 1600;

pub mod settings_flags {
    /// 24-timersvisning (ellers 12 t)
    pub const H24: u8 = 1 << 0;
    /// Nattmodus aktivert
    pub const NIGHT: u8 = 1 << 1;
    /// Kort ACP-runde jevnlig (hvert `acp_interval_min`), av som standard
    pub const ACP: u8 = 1 << 2;
    /// Vis ledende null i timer (09:05 i stedet for  9:05)
    pub const LEADING_ZERO: u8 = 1 << 3;
    /// Blinkende desimalpunkt hvert sekund
    pub const BLINK_DP: u8 = 1 << 4;
    /// Lang siffergymnastikk (ACP) én gang midt på natta, med vanlig lysstyrke
    pub const ACP_NIGHT: u8 = 1 << 5;
    /// Sommertid etter EU-regler (siste søndag i mars og oktober kl. 01:00 UTC)
    pub const EU_DST: u8 = 1 << 6;
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub struct Settings {
    /// Lysstyrke 0–100 %
    pub brightness: u8,
    pub flags: u8,
    /// Start nattmodus, minutter etter midnatt (time*60+min)
    pub night_start: u16,
    /// Slutt nattmodus, minutter etter midnatt
    pub night_end: u16,
    /// Lysstyrke i nattmodus 0–100 % (0 = rør av)
    pub night_brightness: u8,
    /// Minutter mellom hver ACP-syklus (0 = bare én gang i timen, på hel time)
    pub acp_interval_min: u8,
    /// Ønsket spenning på 170 V-skinna i 0,1 V (1450–1850)
    pub hv_target_dv: u16,
    /// Tidssone (normaltid) i kvarter fra UTC, −48..=56. Oslo: +4.
    pub tz_q: i8,
    /// Minutter mellom hver datovisning (DD.MM, så ÅÅÅÅ), 0 = av
    pub date_interval_min: u8,
    /// PWM-frekvens for lysstyrken i Hz (100–2000)
    pub pwm_hz: u16,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            brightness: 80,
            flags: settings_flags::H24 | settings_flags::ACP_NIGHT | settings_flags::LEADING_ZERO | settings_flags::EU_DST,
            night_start: 23 * 60,
            night_end: 6 * 60 + 30,
            night_brightness: 10,
            acp_interval_min: 15,
            hv_target_dv: HV_TARGET_DEFAULT_DV,
            tz_q: TZ_DEFAULT_Q,
            date_interval_min: 0,
            pwm_hz: PWM_HZ_DEFAULT,
        }
    }
}

impl Settings {
    pub fn has(&self, flag: u8) -> bool {
        self.flags & flag != 0
    }

    pub fn encode(&self) -> [u8; SETTINGS_LEN] {
        let s = (self.night_start / 60, self.night_start % 60);
        let e = (self.night_end / 60, self.night_end % 60);
        let hv = self.hv_target_dv.to_le_bytes();
        let hz = self.pwm_hz.to_le_bytes();
        [
            self.brightness,
            self.flags,
            s.0 as u8,
            s.1 as u8,
            e.0 as u8,
            e.1 as u8,
            self.night_brightness,
            self.acp_interval_min,
            hv[0],
            hv[1],
            self.tz_q as u8,
            self.date_interval_min,
            hz[0],
            hz[1],
        ]
    }

    /// Dekoder og validerer. Returnerer `None` ved feil lengde eller verdier
    /// utenfor gyldig område. 8 byte (uten 170 V) gir standardspenningen, 8 eller 10 byte (uten
    /// tidssone) gir Oslo-tid med EU-sommertid, og under 14 byte gir 1 kHz PWM.
    pub fn decode(b: &[u8]) -> Option<Self> {
        let (hv_target_dv, tz_q) = match b.len() {
            SETTINGS_LEN_V1 => (HV_TARGET_DEFAULT_DV, TZ_DEFAULT_Q),
            SETTINGS_LEN_V2 => (u16::from_le_bytes([b[8], b[9]]), TZ_DEFAULT_Q),
            SETTINGS_LEN_V3 | SETTINGS_LEN => (u16::from_le_bytes([b[8], b[9]]), b[10] as i8),
            _ => return None,
        };
        if !(TZ_MIN_Q..=TZ_MAX_Q).contains(&tz_q) {
            return None;
        }
        // Eldre klienter kjenner ikke sommertidsflagget: behold standarden (på).
        let flags = if b.len() < SETTINGS_LEN_V3 { b[1] | settings_flags::EU_DST } else { b[1] };
        let pwm_hz = if b.len() >= SETTINGS_LEN { u16::from_le_bytes([b[12], b[13]]) } else { PWM_HZ_DEFAULT };
        if !(PWM_HZ_MIN..=PWM_HZ_MAX).contains(&pwm_hz) {
            return None;
        }
        if !(HV_TARGET_MIN_DV..=HV_TARGET_MAX_DV).contains(&hv_target_dv) {
            return None;
        }
        if b[0] > 100 || b[6] > 100 || b[2] > 23 || b[3] > 59 || b[4] > 23 || b[5] > 59 {
            return None;
        }
        Some(Self {
            brightness: b[0],
            flags,
            night_start: b[2] as u16 * 60 + b[3] as u16,
            night_end: b[4] as u16 * 60 + b[5] as u16,
            night_brightness: b[6],
            acp_interval_min: b[7],
            hv_target_dv,
            tz_q,
            date_interval_min: if b.len() >= SETTINGS_LEN_V3 { b[11] } else { 0 },
            pwm_hz,
        })
    }

    /// Er `minute_of_day` innenfor nattvinduet? Håndterer vindu over midnatt.
    pub fn is_night(&self, minute_of_day: u16) -> bool {
        if !self.has(settings_flags::NIGHT) || self.night_start == self.night_end {
            return false;
        }
        if self.night_start < self.night_end {
            (self.night_start..self.night_end).contains(&minute_of_day)
        } else {
            minute_of_day >= self.night_start || minute_of_day < self.night_end
        }
    }

    /// UTC (fra RTC-en) → lokal tid etter tidssone og sommertid.
    pub fn to_local(&self, utc: &crate::time::DateTime) -> crate::time::DateTime {
        crate::time::utc_to_local(utc, self.tz_q as i16 * 15, self.has(settings_flags::EU_DST))
    }

    /// Lokal tid (fra telefonen) → UTC for RTC-en.
    pub fn to_utc(&self, local: &crate::time::DateTime) -> crate::time::DateTime {
        crate::time::local_to_utc(local, self.tz_q as i16 * 15, self.has(settings_flags::EU_DST))
    }

    /// Effektiv lysstyrke akkurat nå.
    pub fn effective_brightness(&self, minute_of_day: u16) -> u8 {
        if self.is_night(minute_of_day) {
            self.night_brightness
        } else {
            self.brightness
        }
    }
}

// ---------------------------------------------------------------------------
// Status (les/notify), 12 byte
// ---------------------------------------------------------------------------

pub const STATUS_LEN: usize = 14;

pub mod status_flags {
    /// Høyspenning (170 V) er på
    pub const HV_ON: u8 = 1 << 0;
    /// Inngangsspenningen er høy nok (≥ 12 V-kontrakt)
    pub const INPUT_OK: u8 = 1 << 1;
    /// USB PD-kontrakt forhandlet
    pub const PD_ACTIVE: u8 = 1 << 2;
    /// RTC har gyldig tid
    pub const RTC_VALID: u8 = 1 << 3;
    /// Nattmodus aktiv akkurat nå
    pub const NIGHT_ACTIVE: u8 = 1 << 4;
    /// Laderen tilbyr ingen fast spenning ≥ 12 V
    pub const SOURCE_TOO_WEAK: u8 = 1 << 5;
    /// En ACP-runde går akkurat nå
    pub const ACP_RUNNING: u8 = 1 << 6;
    /// Det gamle 2017-kortet (XIAO ESP32-C6, 12 V uten USB PD, 170 V satt med RV1). Settes aldri av
    /// nRF52840-firmwaren; nettsida skjuler da det kortet ikke har.
    pub const BOARD_2017: u8 = 1 << 7;
}

/// Bitene i `Status::protocol`.
pub mod protocol_bits {
    /// USB-C-lader tilkoblet (CC-deteksjon)
    pub const ATTACHED: u8 = 1 << 0;
    /// Laderens Source_Capabilities er lest
    pub const CAPS_READ: u8 = 1 << 1;
    /// USB PD-kontrakt forhandlet
    pub const PD: u8 = 1 << 3;
}

/// Bitmaske over faste spenninger laderen tilbyr (fra Source_Capabilities).
pub mod pdo_mask {
    pub const V5: u8 = 1 << 0;
    pub const V9: u8 = 1 << 1;
    pub const V12: u8 = 1 << 2;
    pub const V15: u8 = 1 << 3;
    pub const V20: u8 = 1 << 4;
    pub const V28: u8 = 1 << 5;
    pub const PPS: u8 = 1 << 6;
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub struct Status {
    /// Målt VBUS i millivolt (ADC)
    pub vbus_mv: u16,
    /// Forhandlet PD-spenning i millivolt (0 = ingen PD)
    pub pd_mv: u16,
    /// Maks strøm i gjeldende PD-kontrakt, milliampere
    pub pd_max_ma: u16,
    /// Hvilke faste spenninger laderen tilbyr, se [`pdo_mask`]
    pub pdo_mask: u8,
    /// Se [`status_flags`]
    pub flags: u8,
    /// Tilkoblingsstatus, se [`protocol_bits`]
    pub protocol: u8,
    /// Gjeldende lysstyrke 0–100 %
    pub brightness: u8,
    /// Målt 170 V-skinne i 0,1 V (170V FEEDBACK), 0 = ikke målt
    pub hv_dv: u16,
}

impl Status {
    pub fn encode(&self) -> [u8; STATUS_LEN] {
        let v = self.vbus_mv.to_le_bytes();
        let p = self.pd_mv.to_le_bytes();
        let c = self.pd_max_ma.to_le_bytes();
        [
            v[0],
            v[1],
            p[0],
            p[1],
            c[0],
            c[1],
            self.pdo_mask,
            self.flags,
            self.protocol,
            self.brightness,
            FW_VERSION.0,
            FW_VERSION.1,
            self.hv_dv.to_le_bytes()[0],
            self.hv_dv.to_le_bytes()[1],
        ]
    }

    pub fn decode(b: &[u8]) -> Option<Self> {
        if b.len() < 10 {
            return None;
        }
        Some(Self {
            vbus_mv: u16::from_le_bytes([b[0], b[1]]),
            pd_mv: u16::from_le_bytes([b[2], b[3]]),
            pd_max_ma: u16::from_le_bytes([b[4], b[5]]),
            pdo_mask: b[6],
            flags: b[7],
            protocol: b[8],
            brightness: b[9],
            // byte 10–11 er firmwareversjonen; eldre firmware sender ikke 170 V-målingen
            hv_dv: if b.len() >= 14 { u16::from_le_bytes([b[12], b[13]]) } else { 0 },
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn name_parse_and_advertise() {
        assert_eq!(name::parse(b""), Some(([0; name::MAX_LEN], 0)));
        let (n, len) = name::parse(b"  Stue\0\0\0").unwrap();
        assert_eq!(&n[..len], b"Stue");
        assert_eq!(name::parse("Kjøkken".as_bytes()).map(|x| x.1), Some(8));
        assert_eq!(name::parse(b"0123456789abcde"), None); // 15 byte
        assert_eq!(name::parse(b"a\nb"), None);
        assert_eq!(name::parse(b"a\0b"), None);
        assert_eq!(name::parse(&[0xC3]), None);
        let mut out = [0u8; name::ADV_MAX];
        let l = name::advertised(b"", &[0x34, 0x12, 0, 0, 0, 0], &mut out);
        assert_eq!(&out[..l], b"Nixie-1234");
        let l = name::advertised(b"Stue", &[0; 6], &mut out);
        assert_eq!(&out[..l], b"Nixie Stue");
        let l = name::advertised(b"0123456789abcd", &[0; 6], &mut out);
        assert_eq!(l, name::ADV_MAX);
    }

    #[test]
    fn settings_roundtrip() {
        let s = Settings::default();
        assert_eq!(Settings::decode(&s.encode()), Some(s));
        assert_eq!(Settings::decode(&[0; 7]), None);
        let mut bad = s.encode();
        bad[0] = 101;
        assert_eq!(Settings::decode(&bad), None);
    }

    #[test]
    fn settings_pwm_hz() {
        let mut s = Settings::default();
        assert_eq!(s.pwm_hz, 1000);
        s.pwm_hz = 200;
        let b = s.encode();
        assert_eq!(Settings::decode(&b), Some(s));
        // Firmware 1.2–1.8 og eldre klienter (12 byte): 1 kHz, resten beholdes
        let old = Settings::decode(&b[..SETTINGS_LEN_V3]).unwrap();
        assert_eq!(old.pwm_hz, PWM_HZ_DEFAULT);
        assert_eq!(old.tz_q, s.tz_q);
        assert_eq!(old.flags, s.flags);
        // Utenfor området avvises
        let mut bad = b;
        bad[12..14].copy_from_slice(&50u16.to_le_bytes());
        assert_eq!(Settings::decode(&bad), None);
        bad[12..14].copy_from_slice(&2500u16.to_le_bytes());
        assert_eq!(Settings::decode(&bad), None);
    }

    #[test]
    fn settings_hv_target() {
        let mut s = Settings::default();
        s.hv_target_dv = 1625;
        let b = s.encode();
        assert_eq!(b.len(), SETTINGS_LEN);
        assert_eq!(Settings::decode(&b), Some(s));
        // Eldre klient (8 byte): standardspenning
        assert_eq!(Settings::decode(&b[..SETTINGS_LEN_V1]).unwrap().hv_target_dv, HV_TARGET_DEFAULT_DV);
        // Utenfor området avvises
        let mut bad = b;
        bad[8..10].copy_from_slice(&1900u16.to_le_bytes());
        assert_eq!(Settings::decode(&bad), None);
        bad[8..10].copy_from_slice(&1400u16.to_le_bytes());
        assert_eq!(Settings::decode(&bad), None);
    }

    #[test]
    fn settings_timezone() {
        let s = Settings::default();
        assert_eq!(s.tz_q, 4);
        assert!(s.has(settings_flags::EU_DST));
        let mut t = s;
        t.tz_q = -20; // UTC−5
        t.flags &= !settings_flags::EU_DST;
        assert_eq!(Settings::decode(&t.encode()), Some(t));
        // 10 byte fra eldre klient: Oslo og sommertid
        let old = Settings::decode(&t.encode()[..SETTINGS_LEN_V2]).unwrap();
        assert_eq!(old.tz_q, TZ_DEFAULT_Q);
        assert!(old.has(settings_flags::EU_DST));
        let mut bad = t.encode();
        bad[10] = 60;
        assert_eq!(Settings::decode(&bad), None);
        // Oslo om sommeren: 12:00 UTC er 14:00
        let utc = crate::time::DateTime::new(2026, 7, 1, 12, 0, 0);
        assert_eq!(s.to_local(&utc).hour, 14);
        assert_eq!(s.to_utc(&s.to_local(&utc)), utc);
    }

    #[test]
    fn night_window_over_midnight() {
        let mut s = Settings::default();
        s.flags |= settings_flags::NIGHT;
        s.night_start = 23 * 60;
        s.night_end = 6 * 60 + 30;
        assert!(s.is_night(23 * 60));
        assert!(s.is_night(0));
        assert!(s.is_night(6 * 60 + 29));
        assert!(!s.is_night(6 * 60 + 30));
        assert!(!s.is_night(12 * 60));
        assert_eq!(s.effective_brightness(2 * 60), s.night_brightness);
        assert_eq!(s.effective_brightness(12 * 60), s.brightness);
    }

    #[test]
    fn night_window_same_day_and_disabled() {
        let mut s = Settings::default();
        s.flags |= settings_flags::NIGHT;
        s.night_start = 13 * 60;
        s.night_end = 14 * 60;
        assert!(s.is_night(13 * 60 + 30));
        assert!(!s.is_night(14 * 60));
        s.flags &= !settings_flags::NIGHT;
        assert!(!s.is_night(13 * 60 + 30));
    }

    #[test]
    fn crc32_known_values() {
        assert_eq!(crc32(b"123456789"), 0xCBF4_3926);
        assert_eq!(crc32(b""), 0);
        // Trinnvis = samlet
        let c = crc32_update(crc32_update(0xFFFF_FFFF, b"1234"), b"56789");
        assert_eq!(!c, 0xCBF4_3926);
    }

    #[test]
    fn status_roundtrip() {
        let st = Status {
            vbus_mv: 12_034,
            pd_mv: 12_000,
            pd_max_ma: 1_500,
            pdo_mask: pdo_mask::V5 | pdo_mask::V9 | pdo_mask::V12,
            flags: status_flags::HV_ON | status_flags::INPUT_OK,
            protocol: 0x08,
            brightness: 80,
            hv_dv: 1_698,
        };
        let b = st.encode();
        assert_eq!(b.len(), STATUS_LEN);
        assert_eq!(Status::decode(&b), Some(st));
    }
}
