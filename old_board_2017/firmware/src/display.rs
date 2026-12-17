//! The tubes: seven TPIC6B595 in a chain, driven through the inverting 74HCT04 on the perfboard.
//!
//! Wiring traced from the 2017 board (see old_board_2017/kicad): the data enters U5 and runs
//! U5 → U6 → U7 → U9 → U8 → U10 → U12. Tube pads: 2 = left dot, 3–11 = digits 1–9,
//! 12 = digit 0, 13 = right dot. NX1 is the leftmost tube seen from the front.

use esp_idf_svc::hal::delay::Ets;
use esp_idf_svc::hal::gpio::{Output, PinDriver};

/// What the tubes show: a digit (or blank) per tube, and the dots (bit 2·t = left dot of tube t,
/// bit 2·t+1 = right dot).
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub struct Frame {
    pub digits: [Option<u8>; 4],
    pub dots: u8,
}

impl Frame {
    pub const BLANK: Frame = Frame { digits: [None; 4], dots: 0 };

    pub fn left_dot(t: usize) -> u8 {
        1 << (2 * t)
    }

    pub fn right_dot(t: usize) -> u8 {
        1 << (2 * t + 1)
    }
}

/// Position in the chain (0 = U5) of each driver, by reference.
const U5: u8 = 0;
const U6: u8 = 1;
const U7: u8 = 2;
const U9: u8 = 3;
const U8: u8 = 4;
const U10: u8 = 5;
const U12: u8 = 6;

/// A cathode: (driver position in the chain, drain 0–7).
type Cathode = (u8, u8);

/// Drains of a driver that carries the "full" set of a tube: DRAIN0..7 = digit 3, 2, 1,
/// left dot, right dot, digit 0, 9, 8.
const fn full(u: u8) -> [Cathode; 8] {
    [(u, 0), (u, 1), (u, 2), (u, 3), (u, 4), (u, 5), (u, 6), (u, 7)]
}

struct Tube {
    /// Digit 0–9 → cathode.
    digit: [Cathode; 10],
    left_dot: Cathode,
    right_dot: Cathode,
}

/// Builds a tube from its "full" driver and the driver/first drain carrying digits 7, 6, 5, 4.
const fn tube(full_u: u8, half_u: u8, half_lo: u8) -> Tube {
    let f = full(full_u);
    let (u, lo) = (half_u, half_lo);
    Tube {
        digit: [f[5], f[2], f[1], f[0], (u, lo + 3), (u, lo + 2), (u, lo + 1), (u, lo), f[7], f[6]],
        left_dot: f[3],
        right_dot: f[4],
    }
}

const TUBES: [Tube; 4] = [tube(U5, U6, 0), tube(U7, U6, 4), tube(U8, U9, 4), tube(U10, U12, 4)];

/// The 56 register bits for a frame; bit `8·driver + drain` set = that cathode on.
pub fn bits(frame: &Frame, reverse: bool) -> u64 {
    let mut b = 0u64;
    let mut set = |c: Cathode| b |= 1 << (c.0 as u32 * 8 + c.1 as u32);
    for (i, d) in frame.digits.iter().enumerate() {
        let t = &TUBES[if reverse { 3 - i } else { i }];
        if let Some(d) = d {
            set(t.digit[(*d % 10) as usize]);
        }
    }
    for i in 0..4 {
        let t = &TUBES[if reverse { 3 - i } else { i }];
        // Reversed order also swaps which dot is "left".
        let (l, r) = if reverse { (&t.right_dot, &t.left_dot) } else { (&t.left_dot, &t.right_dot) };
        if frame.dots & Frame::left_dot(i) != 0 {
            set(*l);
        }
        if frame.dots & Frame::right_dot(i) != 0 {
            set(*r);
        }
    }
    b
}

/// The three lines to the drivers. All three are inverted by the 74HCT04, so the idle level of
/// our clock and latch pins is high (low at the drivers) and the data goes out inverted.
pub struct Chain<'d> {
    ser: PinDriver<'d, Output>,
    srck: PinDriver<'d, Output>,
    rck: PinDriver<'d, Output>,
}

impl<'d> Chain<'d> {
    pub fn new(
        mut ser: PinDriver<'d, Output>,
        mut srck: PinDriver<'d, Output>,
        mut rck: PinDriver<'d, Output>,
    ) -> anyhow::Result<Self> {
        ser.set_high()?;
        srck.set_high()?;
        rck.set_high()?;
        Ok(Self { ser, srck, rck })
    }

    /// Shifts the 56 bits out, last driver's last drain first, and latches them.
    pub fn write(&mut self, bits: u64) -> anyhow::Result<()> {
        for i in (0..56).rev() {
            // Inverted: a 1 for the driver is a low pin here.
            if bits & (1 << i) != 0 {
                self.ser.set_low()?;
            } else {
                self.ser.set_high()?;
            }
            Ets::delay_us(1);
            self.srck.set_low()?; // rising edge at the driver: shift
            Ets::delay_us(1);
            self.srck.set_high()?;
        }
        Ets::delay_us(1);
        self.rck.set_low()?; // rising edge at the driver: latch
        Ets::delay_us(1);
        self.rck.set_high()?;
        Ok(())
    }
}
