//! Seks kjedede TPIC6B595 (48 utganger) via SPIM + LE (RCK) + BL (G).
//!
//! TPIC6B595 har 5 V-logikk (VIH ≥ 0,85 × VCC = 4,25 V), så CLK, DIN, LE og BL går
//! gjennom en CD40109B nivåskifter (3,3 V → 5 V, ikke-inverterende).
//!
//! * Data skiftes inn på stigende SRCK → SPI mode 0 (CPOL=0, CPHA=0), MSB først.
//! * Stigende RCK (LE) kopierer skiftregisteret til utgangene.
//! * G (BL) er aktiv lav: høy slukker alle utganger. PWM på G gir lysstyrke. En pullup
//!   (R24) holder G høy mens MCU er i reset, så rørene er mørke til første bilde er skiftet ut.
//! * SRCLR er koblet fast til 5 V.

use embassy_nrf::gpio::Output;
use embassy_nrf::pwm::{DutyCycle, SimplePwm};
use embassy_nrf::spim::Spim;
use embassy_time::Timer;
use nixie_core::display::{encode_frame, Frame, FRAME_BYTES};

/// PWM-telleren går på 1 MHz. Perioden (COUNTERTOP) er 1 MHz / frekvens: 1000 ved 1 kHz,
/// 10 000 ved 100 Hz. Maks er 32 767, så frekvensen må være minst 31 Hz.
pub const PWM_CLOCK_HZ: u32 = 1_000_000;
/// Startverdi: 1 kHz.
pub const PWM_TOP: u16 = 1000;

pub struct Tpic<'d> {
    spi: Spim<'d>,
    le: Output<'d>,
    bl: SimplePwm<'d>,
    last: Option<[u8; FRAME_BYTES]>,
    last_brightness: Option<u8>,
    top: u16,
}

impl<'d> Tpic<'d> {
    pub fn new(spi: Spim<'d>, le: Output<'d>, bl: SimplePwm<'d>) -> Self {
        let mut s = Self { spi, le, bl, last: None, last_brightness: None, top: PWM_TOP };
        s.set_brightness(0);
        s
    }

    /// Skifter ut et nytt bilde hvis det er endret.
    pub async fn show(&mut self, frame: &Frame) {
        let bytes = encode_frame(frame);
        if self.last == Some(bytes) {
            return;
        }
        if self.spi.write(&bytes).await.is_err() {
            defmt::warn!("TPIC6B595: SPI-feil");
            return;
        }
        // RCK-puls (≥ 40 ns i databladet; via nivåskifter, så litt romsligere)
        self.le.set_high();
        Timer::after_micros(2).await;
        self.le.set_low();
        self.last = Some(bytes);
    }

    /// PWM-frekvens i Hz. Hver periode tenner rørene på nytt, så lavere frekvens gir færre
    /// tenninger og lengre på-tid ved lav lysstyrke.
    pub fn set_frequency(&mut self, hz: u16) {
        let top = (PWM_CLOCK_HZ / hz.max(31) as u32).min(32_767) as u16;
        if top == self.top {
            return;
        }
        self.bl.set_max_duty(top);
        self.top = top;
        // Pulsbredden er regnet i tellerverdier, så den må regnes ut på nytt.
        if let Some(p) = self.last_brightness.take() {
            self.set_brightness(p);
        }
    }

    /// Lysstyrke 0–100 %. Kvadratisk kurve gir jevnere opplevd dimming.
    pub fn set_brightness(&mut self, percent: u8) {
        let p = percent.min(100);
        if self.last_brightness == Some(p) {
            return;
        }
        let on = (p as u32 * p as u32 * self.top as u32 / 10_000) as u16;
        // normal(x): utgangen er lav mens telleren < x. G er aktiv lav → x/TOP andel «på».
        self.bl.set_duty(0, DutyCycle::normal(on));
        self.last_brightness = Some(p);
    }
}
