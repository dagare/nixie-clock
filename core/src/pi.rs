//! Påskeegg: π med 100 desimaler, regnet ut mens sifrene ruller over rørene.
//!
//! Sifrene lages ett og ett med spigot-algoritmen til Rabinowitz og Wagon (1995), bare med
//! heltall og ca. 0,7 KiB minne. Den gir sifrene i rekkefølge, men kan holde igjen noen når den
//! møter en rekke med nier (de kan bli til nuller med mente), så de kommer i små klumper.
//!
//! Visningen er et bånd som rulles mot venstre, som datovisningen:
//!
//!   0000  3.1415926535 … (100 desimaler)  0000  HHMM

use crate::display::{Frame, TubeState, TUBES};
use crate::protocol::Settings;
use crate::time::DateTime;

/// Antall desimaler som vises.
pub const PI_DECIMALS: u16 = 100;
/// Tid per steg (ett nytt siffer) i millisekunder.
pub const PI_STEP_MS: u64 = 250;

/// Antall sifre som regnes ut. Noen ekstra, siden de siste sifrene fra algoritmen kan være feil.
const COMPUTE: usize = PI_DECIMALS as usize + 1 + 10;
const LEN: usize = COMPUTE * 10 / 3 + 1;

/// Hvor mange steg 0000 vises før π ruller inn.
const START_HOLD: u16 = 4;
/// Hvor mange steg de siste sifrene blir stående før klokka ruller inn igjen.
const END_HOLD: u16 = 12;
/// Antall steg i hele visningen (ca. 31 s).
pub const PI_STEPS: u16 = START_HOLD + (PI_DECIMALS + 1) + END_HOLD + 2 * TUBES as u16;

/// Lager sifrene i π ett og ett: 3, 1, 4, 1, 5, 9, …
pub struct PiDigits {
    a: [u16; LEN],
    /// Antall runder algoritmen har gått.
    rounds: usize,
    predigit: Option<u8>,
    nines: u8,
    queue: [u8; 16],
    head: usize,
    len: usize,
}

impl Default for PiDigits {
    fn default() -> Self {
        Self::new()
    }
}

impl PiDigits {
    pub fn new() -> Self {
        Self { a: [2; LEN], rounds: 0, predigit: None, nines: 0, queue: [0; 16], head: 0, len: 0 }
    }

    fn push(&mut self, d: u8) {
        let i = (self.head + self.len) % self.queue.len();
        self.queue[i] = d;
        self.len = (self.len + 1).min(self.queue.len());
    }

    /// Én runde av algoritmen: multipliser med 10 og normaliser, og ta ut neste sifferkandidat.
    fn round(&mut self) {
        let mut q: u32 = 0;
        for i in (1..=LEN as u32).rev() {
            let x = 10 * self.a[i as usize - 1] as u32 + q * i;
            let d = 2 * i - 1;
            self.a[i as usize - 1] = (x % d) as u16;
            q = x / d;
        }
        self.a[0] = (q % 10) as u16;
        let q = (q / 10) as u8;
        match q {
            9 => self.nines += 1,
            10 => {
                // Mente: forrige siffer øker, og niene blir nuller.
                self.push(self.predigit.unwrap_or(0) + 1);
                for _ in 0..self.nines {
                    self.push(0);
                }
                self.predigit = Some(0);
                self.nines = 0;
            }
            _ => {
                if let Some(p) = self.predigit {
                    self.push(p);
                }
                self.predigit = Some(q);
                for _ in 0..self.nines {
                    self.push(9);
                }
                self.nines = 0;
            }
        }
        self.rounds += 1;
    }
}

impl Iterator for PiDigits {
    type Item = u8;

    fn next(&mut self) -> Option<u8> {
        while self.len == 0 && self.rounds < COMPUTE {
            self.round();
        }
        if self.len == 0 {
            return None;
        }
        let d = self.queue[self.head];
        self.head = (self.head + 1) % self.queue.len();
        self.len -= 1;
        Some(d)
    }
}

/// Skal π vises nå? Hvert år på pi-dagen, 14. mars kl. 15:14:15 (3/14 15:9…).
pub fn pi_due(dt: &DateTime, settings: &Settings) -> bool {
    dt.month == 3
        && dt.day == 14
        && dt.hour == 15
        && dt.minute == 14
        && dt.second == 15
        && settings.effective_brightness(dt.minute_of_day()) != 0
}

/// π-visningen. Kall [`PiShow::next`] hvert [`PI_STEP_MS`] til den gir `None`.
pub struct PiShow {
    digits: PiDigits,
    window: Frame,
    step: u16,
}

impl Default for PiShow {
    fn default() -> Self {
        Self::new()
    }
}

impl PiShow {
    pub fn new() -> Self {
        let zero = TubeState { digit: Some(0), ..Default::default() };
        Self { digits: PiDigits::new(), window: [zero; TUBES], step: 0 }
    }

    fn shift_in(&mut self, t: TubeState) {
        self.window.copy_within(1.., 0);
        self.window[TUBES - 1] = t;
    }

    /// Neste bilde. `clock` er klokkebildet som ruller inn til slutt (punktene tas ikke med).
    pub fn next(&mut self, clock: &Frame) -> Option<Frame> {
        let s = self.step;
        if s >= PI_STEPS {
            return None;
        }
        self.step += 1;
        let digit = |d: u8| TubeState { digit: Some(d), ..Default::default() };
        let pi_end = START_HOLD + PI_DECIMALS + 1;
        let hold_end = pi_end + END_HOLD;
        if s < START_HOLD {
            // 0000 står
        } else if s < pi_end {
            let d = self.digits.next().unwrap_or(0);
            let mut t = digit(d);
            t.dp_right = s == START_HOLD; // 3.
            self.shift_in(t);
        } else if s < hold_end {
            // de siste sifrene står
        } else if s < hold_end + TUBES as u16 {
            self.shift_in(digit(0));
        } else {
            let i = (s - hold_end) as usize - TUBES;
            self.shift_in(TubeState { digit: clock[i].digit, ..Default::default() });
        }
        Some(self.window)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const PI_101: &str = "31415926535897932384626433832795028841971693993751058209749445923078164062862089986280348253421170679";

    #[test]
    fn hundred_decimals() {
        let got: Vec<u8> = PiDigits::new().take(101).collect();
        let want: Vec<u8> = PI_101.bytes().map(|b| b - b'0').collect();
        assert_eq!(got, want);
    }

    #[test]
    fn show_sequence() {
        let s = Settings::default();
        let dt = DateTime::new(2026, 3, 14, 15, 14, 15);
        let clock = crate::display::clock_frame(&dt, &s);
        let mut show = PiShow::new();
        let frames: Vec<Frame> = core::iter::from_fn(|| show.next(&clock)).collect();
        assert_eq!(frames.len(), PI_STEPS as usize);
        let digits = |f: &Frame| f.map(|t| t.digit.unwrap());
        assert_eq!(digits(&frames[0]), [0, 0, 0, 0]);
        // 3 kommer inn fra høyre med punktet
        assert_eq!(digits(&frames[START_HOLD as usize]), [0, 0, 0, 3]);
        assert!(frames[START_HOLD as usize][3].dp_right);
        // «3.141»: punktet har fulgt 3-tallet mot venstre
        let f = frames[START_HOLD as usize + 3];
        assert_eq!(digits(&f), [3, 1, 4, 1]);
        assert!(f[0].dp_right && !f[1].dp_right && !f[3].dp_right);
        // De fire siste desimalene: …0679
        let last = frames[(START_HOLD + PI_DECIMALS) as usize];
        assert_eq!(digits(&last), [0, 6, 7, 9]);
        assert_eq!(frames[(START_HOLD + PI_DECIMALS + END_HOLD) as usize], last);
        // Til slutt klokka, uten punkter
        let end = frames[PI_STEPS as usize - 1];
        assert_eq!(digits(&end), [1, 5, 1, 4]);
        assert!(end.iter().all(|t| !t.dp_left && !t.dp_right));
        assert!(show.next(&clock).is_none());
    }

    #[test]
    fn due_on_pi_day() {
        let s = Settings::default();
        assert!(pi_due(&DateTime::new(2027, 3, 14, 15, 14, 15), &s));
        assert!(!pi_due(&DateTime::new(2027, 3, 14, 15, 14, 16), &s));
        assert!(!pi_due(&DateTime::new(2027, 3, 15, 15, 14, 15), &s));
    }
}
