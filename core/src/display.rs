//! Hva som skal lyse, og hvordan det blir til 48 bit for seks kjedede TPIC6B595.
//!
//! Kjeden: nRF → (nivåskifter) → SER IN på U10 → SER OUT U10 → SER IN U11 → … → U15.
//! Etter 48 klokkepulser ligger første bit som ble sendt i U15:DRAIN7, og siste bit i
//! U10:DRAIN0. Vi sender derfor de 48 bitene med MSB først der bit *n* = global utgang *n*
//! (n = 8 × brikke + DRAIN-nummer, brikke 0 = U10 … 5 = U15).

use crate::protocol::{manual, settings_flags, Settings};
use crate::time::DateTime;

pub const TUBES: usize = 4;
/// Antall byte som skiftes ut (6 × 8 utganger).
pub const FRAME_BYTES: usize = 6;

/// Utgangsnummer (0-basert, globalt) for hvert siffer i hvert rør.
/// Rør 0 er lengst til venstre (tiere for timer) = N1 på kortet.
///
/// Tilordningen er valgt slik at hver katode går i et rett spor fra rørpinnen ned til driveren, uten
/// kryssinger og uten spor mellom rørbena, ikke i stigende rekkefølge. Den må stemme med `TPIC_MAP` i
/// `hardware/tools/gen_schematic.py`.
pub const DIGIT_OUTPUT: [[u8; 10]; TUBES] = [
    // siffer:  0   1   2   3   4   5   6   7   8   9
    /* N1 */ [34, 41, 42, 43, 47, 46, 45, 44, 32, 33],
    /* N2 */ [30, 37, 38, 39, 27, 26, 25, 24, 28, 29],
    /* N3 */ [9, 18, 17, 16, 23, 22, 21, 20, 11, 10],
    /* N4 */ [5, 13, 14, 15, 3, 2, 1, 0, 7, 6],
];

/// Utgangsnummer for (venstre, høyre) desimalpunkt i hvert rør.
pub const DP_OUTPUT: [(u8, u8); TUBES] = [(40, 35), (36, 31), (19, 8), (12, 4)];

/// Hva ett rør skal vise.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub struct TubeState {
    pub digit: Option<u8>,
    pub dp_left: bool,
    pub dp_right: bool,
}

pub type Frame = [TubeState; TUBES];

/// Bygger de 6 bytene som skiftes ut på SPI (MSB først).
pub fn encode_frame(frame: &Frame) -> [u8; FRAME_BYTES] {
    let mut bits: u64 = 0;
    for (t, s) in frame.iter().enumerate() {
        if let Some(d) = s.digit {
            if d < 10 {
                bits |= 1 << DIGIT_OUTPUT[t][d as usize];
            }
        }
        if s.dp_left {
            bits |= 1 << DP_OUTPUT[t].0;
        }
        if s.dp_right {
            bits |= 1 << DP_OUTPUT[t].1;
        }
    }
    let all = bits.to_be_bytes();
    let mut out = [0u8; FRAME_BYTES];
    out.copy_from_slice(&all[8 - FRAME_BYTES..]);
    out
}

/// Klokkevisning HH:MM.
pub fn clock_frame(dt: &DateTime, settings: &Settings) -> Frame {
    let hour = if settings.has(settings_flags::H24) { dt.hour } else { dt.hour12() };
    let h_tens = hour / 10;
    let mut f = [
        TubeState { digit: Some(h_tens), ..Default::default() },
        TubeState { digit: Some(hour % 10), ..Default::default() },
        TubeState { digit: Some(dt.minute / 10), ..Default::default() },
        TubeState { digit: Some(dt.minute % 10), ..Default::default() },
    ];
    if h_tens == 0 && !settings.has(settings_flags::LEADING_ZERO) {
        f[0].digit = None;
    }
    if settings.has(settings_flags::BLINK_DP) && dt.second % 2 == 0 {
        // Kolon-erstatning: høyre punkt på rør 1
        f[1].dp_right = true;
    }
    if !settings.has(settings_flags::H24) && dt.hour >= 12 {
        // PM-indikator: høyre punkt på siste rør
        f[3].dp_right = true;
    }
    f
}

// ---------------------------------------------------------------------------
// Anti-cathode-poisoning
// ---------------------------------------------------------------------------

/// Antall steg i én ACP-syklus (alle sifre gjennomløpes flere ganger).
pub const ACP_STEPS: u16 = 10 * 6;
/// Tid per steg i millisekunder (60 steg × 80 ms ≈ 5 s).
pub const ACP_STEP_MS: u64 = 80;

/// Skal ACP startes nå? Kjøres på sekund 0 i hvert intervall, men aldri når
/// rørene er slått helt av i nattmodus.
pub fn acp_due(dt: &DateTime, settings: &Settings) -> bool {
    if !settings.has(settings_flags::ACP) || dt.second != 0 {
        return false;
    }
    if settings.effective_brightness(dt.minute_of_day()) == 0 {
        return false;
    }
    let interval = if settings.acp_interval_min == 0 { 60 } else { settings.acp_interval_min as u16 };
    dt.minute_of_day() % interval == 0
}

/// Timene da den lange nattrunden kjøres (på hel time).
pub const ACP_NIGHT_HOURS: [u8; 1] = [3];
/// Lengden på hver nattrunde i minutter.
pub const ACP_NIGHT_MIN: u64 = 5;
/// Antall steg i én nattrunde (5 min × 60 s / 80 ms = 3750).
pub const ACP_NIGHT_STEPS: u16 = (ACP_NIGHT_MIN * 60_000 / ACP_STEP_MS) as u16;

/// Skal den lange nattrunden startes nå? Kjøres på hel time i [`ACP_NIGHT_HOURS`] med vanlig
/// lysstyrke, også når rørene ellers er slukket i nattmodus.
pub fn acp_night_due(dt: &DateTime, settings: &Settings) -> bool {
    settings.has(settings_flags::ACP_NIGHT)
        && dt.second == 0
        && dt.minute == 0
        && ACP_NIGHT_HOURS.contains(&dt.hour)
}

/// Bilde for ACP-steg `step`. Rørene forskyves mot hverandre slik at alle
/// katoder lyser like lenge.
pub fn acp_frame(step: u16) -> Frame {
    let mut f = Frame::default();
    for (t, s) in f.iter_mut().enumerate() {
        s.digit = Some(((step + t as u16 * 3) % 10) as u8);
    }
    f
}

// ---------------------------------------------------------------------------
// Datovisning
// ---------------------------------------------------------------------------
//
// Et «bånd» rulles mot venstre gjennom de fire rørene:
//
//   0000  DD.MM  0000  ÅÅÅÅ  0000  HHMM
//
// Klokka hopper først til 0000 så man ser at noe skjer. Datoen glir inn fra høyre og blir
// stående, så glir den ut og året inn, og til slutt klokka. Det er alltid nuller mellom
// feltene, så bare ett tall er i bevegelse om gangen.

/// Tid per steg i millisekunder.
pub const DATE_STEP_MS: u64 = 150;
/// Hvor mange steg 0000 vises før rullingen starter.
const DATE_START_HOLD: u16 = 4;
/// Hvor mange steg DD.MM og ÅÅÅÅ blir stående.
const DATE_HOLD: u16 = 17;
/// Antall rør i båndet: 0000 DDMM 0000 ÅÅÅÅ 0000 HHMM.
const DATE_TAPE: usize = 6 * TUBES;
/// Siste vindusposisjon (klokka).
const DATE_LAST_POS: usize = DATE_TAPE - TUBES;

/// Hvor mange steg vinduet står på posisjon `pos`.
const fn date_hold(pos: usize) -> u16 {
    match pos {
        0 => DATE_START_HOLD,
        4 | 12 => DATE_HOLD,
        _ => 1,
    }
}

/// Antall steg i hele datovisningen (ca. 8 s).
pub const DATE_STEPS: u16 = {
    let mut n = 0;
    let mut pos = 0;
    while pos < DATE_LAST_POS {
        n += date_hold(pos);
        pos += 1;
    }
    n
};

/// Skal datoen vises nå? På sekund 30 i hvert intervall (ACP går på sekund 0), men ikke når
/// rørene er slukket om natta.
pub fn date_due(dt: &DateTime, settings: &Settings) -> bool {
    let interval = settings.date_interval_min as u16;
    interval != 0
        && dt.second == 30
        && dt.minute_of_day() % interval == 0
        && settings.effective_brightness(dt.minute_of_day()) != 0
}

/// Bilde for steg `step` i datovisningen. `dt` er lokal tid; klokka på slutten vises slik
/// [`clock_frame`] ville vist den.
pub fn date_frame(step: u16, dt: &DateTime, settings: &Settings) -> Frame {
    let digit = |d: u8| TubeState { digit: Some(d), ..Default::default() };
    let mut tape = [digit(0); DATE_TAPE];
    let y = dt.year;
    let date = [dt.day / 10, dt.day % 10, dt.month / 10, dt.month % 10];
    let year = [(y / 1000 % 10) as u8, (y / 100 % 10) as u8, (y / 10 % 10) as u8, (y % 10) as u8];
    for i in 0..TUBES {
        tape[TUBES + i] = digit(date[i]);
        tape[3 * TUBES + i] = digit(year[i]);
    }
    tape[TUBES + 1].dp_right = true; // DD.MM
    // HHMM glir inn uten punkter (blinkende punkt og PM-punkt kommer tilbake når visningen er ferdig).
    for (t, c) in tape[DATE_LAST_POS..].iter_mut().zip(clock_frame(dt, settings)) {
        t.digit = c.digit;
    }

    let mut pos = 0;
    let mut left = step;
    while pos < DATE_LAST_POS && left >= date_hold(pos) {
        left -= date_hold(pos);
        pos += 1;
    }
    let mut f = Frame::default();
    f.copy_from_slice(&tape[pos..pos + TUBES]);
    f
}

// ---------------------------------------------------------------------------
// Selvtest ved oppstart
// ---------------------------------------------------------------------------

/// Steg i selvtesten: 0000, 1111 … 9999, deretter venstre og høyre desimalpunkt.
pub const SELFTEST_STEPS: u16 = 12;
/// Tid per steg i millisekunder (12 × 600 ms ≈ 7 s).
pub const SELFTEST_STEP_MS: u64 = 600;

/// Bilde for selvteststeg `step`: alle rør viser samme siffer, så en feilkoblet katode
/// (feil siffer eller mørkt rør) synes med en gang.
pub fn selftest_frame(step: u16) -> Frame {
    let mut f = Frame::default();
    for s in f.iter_mut() {
        match step {
            0..=9 => s.digit = Some(step as u8),
            10 => s.dp_left = true,
            _ => s.dp_right = true,
        }
    }
    f
}

// ---------------------------------------------------------------------------
// Manuell styring fra appen
// ---------------------------------------------------------------------------

/// Dekoder en skriving til DISPLAY (se `protocol::manual`). `Some(None)` = tilbake til klokka,
/// `Some(Some(frame))` = vis dette bildet, `None` = ugyldig.
pub fn manual_frame(b: &[u8]) -> Option<Option<Frame>> {
    if b.len() != manual::LEN {
        return None;
    }
    match b[0] {
        manual::MODE_CLOCK => Some(None),
        manual::MODE_MANUAL => {
            let mut f = Frame::default();
            for (t, s) in f.iter_mut().enumerate() {
                s.digit = match b[1 + t] {
                    d @ 0..=9 => Some(d),
                    manual::DIGIT_OFF => None,
                    _ => return None,
                };
                s.dp_left = b[5] & (1 << (2 * t)) != 0;
                s.dp_right = b[5] & (1 << (2 * t + 1)) != 0;
            }
            Some(Some(f))
        }
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mapping_has_no_collisions() {
        let mut used = 0u64;
        for t in 0..TUBES {
            for &o in DIGIT_OUTPUT[t].iter().chain([DP_OUTPUT[t].0, DP_OUTPUT[t].1].iter()) {
                assert!(o < 48);
                assert_eq!(used & (1 << o), 0, "utgang {o} brukt to ganger");
                used |= 1 << o;
            }
        }
        assert_eq!(used.count_ones(), 48);
    }

    #[test]
    fn encode_bit_order() {
        // N1, siffer 4 → U15:DRAIN7 → bit 47 → første bit som sendes
        let mut f = Frame::default();
        f[0].digit = Some(4);
        assert_eq!(encode_frame(&f), [0x80, 0, 0, 0, 0, 0]);
        // N4, siffer 7 → U10:DRAIN0 → bit 0 → siste bit som sendes
        let mut f = Frame::default();
        f[3].digit = Some(7);
        assert_eq!(encode_frame(&f), [0, 0, 0, 0, 0, 0x01]);
        // N1, venstre punkt → U15:DRAIN0 → bit 40 → byte 0, verdi 1
        let mut f = Frame::default();
        f[0].dp_left = true;
        assert_eq!(encode_frame(&f), [0x01, 0, 0, 0, 0, 0]);
        // N1, siffer 8 → U14:DRAIN0 → bit 32 → byte 1, verdi 1
        let mut f = Frame::default();
        f[0].digit = Some(8);
        assert_eq!(encode_frame(&f), [0, 0x01, 0, 0, 0, 0]);
        // Tomt bilde → alt av
        assert_eq!(encode_frame(&Frame::default()), [0; FRAME_BYTES]);
    }

    #[test]
    fn clock_24h_and_12h() {
        let mut s = Settings::default();
        let dt = DateTime::new(2026, 11, 5, 21, 7, 1);
        let f = clock_frame(&dt, &s);
        let digits: [Option<u8>; 4] = core::array::from_fn(|i| f[i].digit);
        assert_eq!(digits, [Some(2), Some(1), Some(0), Some(7)]);
        assert!(!f[3].dp_right);

        s.flags &= !settings_flags::H24;
        s.flags &= !settings_flags::LEADING_ZERO;
        let f = clock_frame(&dt, &s);
        let digits: [Option<u8>; 4] = core::array::from_fn(|i| f[i].digit);
        assert_eq!(digits, [None, Some(9), Some(0), Some(7)]);
        assert!(f[3].dp_right, "PM-punkt");
    }

    #[test]
    fn acp_schedule() {
        let mut s = Settings::default(); // ACP hvert 15. minutt når den er slått på
        assert!(!acp_due(&DateTime::new(2026, 1, 1, 10, 15, 0), &s), "kort runde er av som standard");
        s.flags |= settings_flags::ACP;
        assert!(acp_due(&DateTime::new(2026, 1, 1, 10, 15, 0), &s));
        assert!(!acp_due(&DateTime::new(2026, 1, 1, 10, 15, 1), &s));
        assert!(!acp_due(&DateTime::new(2026, 1, 1, 10, 16, 0), &s));
    }

    #[test]
    fn acp_night_schedule() {
        let mut s = Settings::default();
        s.flags |= settings_flags::NIGHT;
        s.night_brightness = 0; // rørene av om natta, nattrunden skal likevel gå
        assert!(acp_night_due(&DateTime::new(2026, 1, 1, 3, 0, 0), &s));
        assert!(!acp_night_due(&DateTime::new(2026, 1, 1, 3, 0, 1), &s));
        assert!(!acp_night_due(&DateTime::new(2026, 1, 1, 2, 0, 0), &s));
        assert!(!acp_night_due(&DateTime::new(2026, 1, 1, 4, 0, 0), &s));
        assert!(!acp_night_due(&DateTime::new(2026, 1, 1, 14, 0, 0), &s));
        s.flags &= !settings_flags::ACP_NIGHT;
        assert!(!acp_night_due(&DateTime::new(2026, 1, 1, 3, 0, 0), &s));
        assert_eq!(ACP_NIGHT_STEPS, 3750);
    }

    fn digits(f: &Frame) -> [Option<u8>; TUBES] {
        [f[0].digit, f[1].digit, f[2].digit, f[3].digit]
    }

    #[test]
    fn date_tape() {
        let s = Settings::default();
        let dt = DateTime::new(2026, 3, 7, 14, 25, 30);
        // Starter med 0000
        assert_eq!(digits(&date_frame(0, &dt, &s)), [Some(0); 4]);
        // Datoen glir inn fra høyre (07 har ledende null)
        assert_eq!(digits(&date_frame(DATE_START_HOLD, &dt, &s)), [Some(0), Some(0), Some(0), Some(0)]);
        assert_eq!(digits(&date_frame(DATE_START_HOLD + 1, &dt, &s)), [Some(0), Some(0), Some(0), Some(7)]);
        assert_eq!(digits(&date_frame(DATE_START_HOLD + 2, &dt, &s)), [Some(0), Some(0), Some(7), Some(0)]);
        // DD.MM står stille
        let dd = date_frame(DATE_START_HOLD + 3, &dt, &s);
        assert_eq!(digits(&dd), [Some(0), Some(7), Some(0), Some(3)]);
        assert!(dd[1].dp_right && !dd[3].dp_right);
        assert_eq!(date_frame(DATE_START_HOLD + 3 + DATE_HOLD - 1, &dt, &s), dd);
        // Så glir datoen ut og nuller inn: punktet følger med mot venstre
        let f = date_frame(DATE_START_HOLD + 3 + DATE_HOLD, &dt, &s);
        assert_eq!(digits(&f), [Some(7), Some(0), Some(3), Some(0)]);
        assert!(f[0].dp_right);
        assert_eq!(digits(&date_frame(DATE_START_HOLD + 6 + DATE_HOLD, &dt, &s)), [Some(0); 4]);
        // Året glir inn fra nuller og står stille
        assert_eq!(digits(&date_frame(DATE_START_HOLD + 7 + DATE_HOLD, &dt, &s)), [Some(0), Some(0), Some(0), Some(2)]);
        let yyyy = date_frame(DATE_START_HOLD + 10 + DATE_HOLD, &dt, &s);
        assert_eq!(digits(&yyyy), [Some(2), Some(0), Some(2), Some(6)]);
        assert!(yyyy.iter().all(|t| !t.dp_left && !t.dp_right));
        assert_eq!(date_frame(DATE_START_HOLD + 10 + 2 * DATE_HOLD - 1, &dt, &s), yyyy);
        // Året glir ut mot 0000 før klokka
        assert_eq!(digits(&date_frame(DATE_START_HOLD + 13 + 2 * DATE_HOLD, &dt, &s)), [Some(0); 4]);
        // Siste steg er klokka, og alt etterpå også
        assert_eq!(digits(&date_frame(DATE_STEPS, &dt, &s)), [Some(1), Some(4), Some(2), Some(5)]);
        // Klokka glir inn uten punkter, selv med blinkende punkt og PM-punkt
        let mut s12 = s;
        s12.flags = (s12.flags | settings_flags::BLINK_DP) & !settings_flags::H24;
        let end = date_frame(DATE_STEPS, &DateTime::new(2026, 3, 7, 14, 25, 30), &s12);
        assert!(end.iter().all(|t| !t.dp_left && !t.dp_right));
        assert_eq!(DATE_STEPS, DATE_START_HOLD + 2 * DATE_HOLD + 17);
    }

    #[test]
    fn date_schedule() {
        let mut s = Settings::default();
        assert!(!date_due(&DateTime::new(2026, 1, 1, 12, 0, 30), &s)); // av som standard
        s.date_interval_min = 5;
        assert!(date_due(&DateTime::new(2026, 1, 1, 12, 0, 30), &s));
        assert!(date_due(&DateTime::new(2026, 1, 1, 12, 5, 30), &s));
        assert!(!date_due(&DateTime::new(2026, 1, 1, 12, 5, 0), &s));
        assert!(!date_due(&DateTime::new(2026, 1, 1, 12, 6, 30), &s));
        s.flags |= settings_flags::NIGHT;
        s.night_brightness = 0;
        assert!(!date_due(&DateTime::new(2026, 1, 1, 2, 0, 30), &s)); // rørene av om natta
    }

    #[test]
    fn settings_date_interval_roundtrip() {
        let mut s = Settings::default();
        s.date_interval_min = 10;
        assert_eq!(Settings::decode(&s.encode()).unwrap().date_interval_min, 10);
        assert_eq!(Settings::decode(&s.encode()[..crate::protocol::SETTINGS_LEN_V2]).unwrap().date_interval_min, 0);
    }

    #[test]
    fn acp_visits_every_digit() {
        for t in 0..TUBES {
            let mut seen = [false; 10];
            for step in 0..ACP_STEPS {
                seen[acp_frame(step)[t].digit.unwrap() as usize] = true;
            }
            assert!(seen.iter().all(|&x| x));
        }
    }

    #[test]
    fn selftest_shows_same_digit_on_all_tubes_then_dps() {
        for step in 0..10 {
            let f = selftest_frame(step);
            assert!(f.iter().all(|s| s.digit == Some(step as u8) && !s.dp_left && !s.dp_right));
        }
        assert!(selftest_frame(10).iter().all(|s| s.digit.is_none() && s.dp_left && !s.dp_right));
        assert!(selftest_frame(11).iter().all(|s| s.digit.is_none() && !s.dp_left && s.dp_right));
    }

    #[test]
    fn manual_frame_decodes() {
        assert_eq!(manual_frame(&[0, 0, 0, 0, 0, 0]), Some(None));
        let f = manual_frame(&[1, 1, 2, 0xFF, 9, 0b1000_0001]).unwrap().unwrap();
        assert_eq!(f[0], TubeState { digit: Some(1), dp_left: true, dp_right: false });
        assert_eq!(f[1].digit, Some(2));
        assert_eq!(f[2].digit, None);
        assert_eq!(f[3], TubeState { digit: Some(9), dp_left: false, dp_right: true });
        assert_eq!(manual_frame(&[1, 10, 0, 0, 0, 0]), None);
        assert_eq!(manual_frame(&[2, 0, 0, 0, 0, 0]), None);
        assert_eq!(manual_frame(&[1, 0, 0, 0, 0]), None);
    }
}
