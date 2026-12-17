//! What the tubes should show right now: the time, the date, effects, and things asked for by the
//! buttons or the web page.

use std::time::Instant;

use crate::clock::{self, Local};
use crate::display::Frame;
use crate::settings::{Dots, Settings, Transition};

/// Something shown instead of the time for a while.
#[derive(Clone, Debug)]
pub enum Show {
    /// All digits on all tubes, for checking every cathode.
    Test { since: Instant },
    /// Date, temperature and IP address, one after the other.
    Info { since: Instant, temp: Option<f32>, ip: [u8; 4] },
    /// Four digits, e.g. a number sent from the web page.
    Number { frame: Frame, until: Instant },
    /// Set over BLE (manual display): stays until cleared or the client disconnects, at normal
    /// brightness, also at night.
    Manual { frame: Frame },
}

const INFO_STEP_MS: u128 = 2000;

/// Keeps the state that effects need between frames.
pub struct View {
    shown: [Option<u8>; 4],
    roll_from: [Option<u8>; 4],
    roll_start: Option<Instant>,
}

pub struct Out {
    pub frame: Frame,
    /// 0 = off, 1–10.
    pub level: u8,
}

fn time_digits(s: &Settings, l: &Local) -> [Option<u8>; 4] {
    let h = if s.hour12 {
        match l.hour % 12 {
            0 => 12,
            h => h,
        }
    } else {
        l.hour
    };
    let tens = h / 10;
    [
        if tens == 0 && !s.leading_zero { None } else { Some(tens) },
        Some(h % 10),
        Some(l.minute / 10),
        Some(l.minute % 10),
    ]
}

pub fn in_night(s: &Settings, m: u16) -> bool {
    if !s.night_enabled || s.night_start == s.night_end {
        return false;
    }
    if s.night_start < s.night_end {
        (s.night_start..s.night_end).contains(&m)
    } else {
        m >= s.night_start || m < s.night_end
    }
}

/// Up to three digits right-aligned with a dot after them (for IP octets).
fn octet(v: u8) -> Frame {
    let mut f = Frame::BLANK;
    f.digits[1] = if v >= 100 { Some(v / 100) } else { None };
    f.digits[2] = if v >= 10 { Some(v / 10 % 10) } else { None };
    f.digits[3] = Some(v % 10);
    f.dots = Frame::right_dot(3);
    f
}

impl View {
    pub fn new() -> Self {
        Self { shown: [None; 4], roll_from: [None; 4], roll_start: None }
    }

    /// Returns the frame and level, and whether a `Show` has run out.
    pub fn compose(&mut self, s: &Settings, show: Option<&Show>) -> (Out, bool) {
        let now = Instant::now();
        let (epoch, ms) = clock::now();
        let l = clock::local(epoch);
        let night = in_night(s, l.minute_of_day());
        let mut level = if night { s.night_brightness } else { s.brightness };

        if let Some(sh) = show {
            match sh {
                Show::Test { since } => {
                    let t = now.duration_since(*since).as_millis();
                    if t > 12_000 {
                        return (Out { frame: Frame::BLANK, level }, true);
                    }
                    let d = (t / 600 % 10) as u8;
                    let frame = Frame { digits: [Some(d); 4], dots: if t / 600 % 2 == 0 { 0x55 } else { 0xaa } };
                    return (Out { frame, level: level.max(5) }, false);
                }
                Show::Info { since, temp, ip } => {
                    let step = now.duration_since(*since).as_millis() / INFO_STEP_MS;
                    level = level.max(5);
                    let frame = match step {
                        0 => Frame {
                            digits: [Some(l.day / 10), Some(l.day % 10), Some(l.month / 10), Some(l.month % 10)],
                            dots: Frame::right_dot(1),
                        },
                        1 => match temp {
                            Some(t) => {
                                let t10 = (t * 10.0).round() as i32;
                                let a = t10.unsigned_abs();
                                Frame {
                                    digits: [
                                        None,
                                        if a >= 100 { Some((a / 100 % 10) as u8) } else { None },
                                        Some((a / 10 % 10) as u8),
                                        Some((a % 10) as u8),
                                    ],
                                    dots: Frame::right_dot(2),
                                }
                            }
                            None => Frame::BLANK,
                        },
                        2..=5 => octet(ip[(step - 2) as usize]),
                        _ => return (Out { frame: Frame::BLANK, level }, true),
                    };
                    return (Out { frame, level }, false);
                }
                Show::Manual { frame } => {
                    return (Out { frame: *frame, level: s.brightness }, false);
                }
                Show::Number { frame, until } => {
                    if now >= *until {
                        return (Out { frame: Frame::BLANK, level }, true);
                    }
                    return (Out { frame: *frame, level: level.max(5) }, false);
                }
            }
        }

        if level == 0 {
            return (Out { frame: Frame::BLANK, level: 0 }, false);
        }
        if !clock::is_set() {
            // No time yet: dashes are not possible on a nixie, so blink the dots.
            let dots = if ms < 500 { 0xff } else { 0 };
            return (Out { frame: Frame { digits: [None; 4], dots }, level }, false);
        }

        // Hourly cathode care: every digit on every tube for a few seconds.
        if s.cathode_care && l.minute == 0 && l.second < 3 && !night {
            let t = (l.second as u128 * 1000 + ms as u128) / 60;
            let frame = Frame { digits: core::array::from_fn(|i| Some(((t + i as u128 * 3) % 10) as u8)), dots: 0 };
            return (Out { frame, level }, false);
        }

        let mut digits = time_digits(s, &l);
        let mut dots = match s.dots {
            Dots::Off => 0,
            Dots::On => Frame::right_dot(1) | Frame::left_dot(2),
            Dots::Blink if ms < 500 => Frame::right_dot(1) | Frame::left_dot(2),
            Dots::Blink => 0,
        };
        if s.date_every > 0 && l.minute % s.date_every == 0 && (30..34).contains(&l.second) {
            digits = [Some(l.day / 10), Some(l.day % 10), Some(l.month / 10), Some(l.month % 10)];
            dots = Frame::right_dot(1);
        }

        // Slot-machine roll on the tubes whose digit changed.
        if digits != self.shown {
            if s.transition == Transition::Slot && self.shown.iter().any(|d| d.is_some()) {
                self.roll_from = self.shown;
                self.roll_start = Some(now);
            }
            self.shown = digits;
        }
        if let Some(start) = self.roll_start {
            let t = now.duration_since(start).as_millis();
            if t < 700 {
                for i in 0..4 {
                    if self.roll_from[i] != digits[i] {
                        if let Some(d) = digits[i] {
                            digits[i] = Some(((d as u128 + 1 + t / 70) % 10) as u8); // lands on d
                        }
                    }
                }
            } else {
                self.roll_start = None;
            }
        }
        (Out { frame: Frame { digits, dots }, level }, false)
    }
}
