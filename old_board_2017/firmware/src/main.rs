//! Firmware for the 2017 nixie clock with a Seeed XIAO ESP32-C6 on the perfboard adapter.
//!
//! - Keeps time with the DS3231 and NTP; time zone and summer time from a POSIX TZ rule.
//! - Puts up its own Wi-Fi network ("Nixie-XXXX") with a captive portal: join it from an iPhone
//!   and the setup page opens by itself. Give it the home network and it shows up as
//!   http://nixie.local there.
//! - Bluetooth LE with the nRF clock's protocol, so its web page works from Chrome on Android.
//! - Buttons: MIN/HOUR short press steps the time; hold MIN for date, temperature and IP
//!   address; hold HOUR for the setup network (15 minutes); hold both for a tube test.
//!
//! Pins (XIAO, see old_board_2017/README.md): SER D8 (GPIO19), RCK D9 (GPIO20), SRCK D10 (GPIO18),
//! all three inverted by the 74HCT04; SDA D4 (GPIO22), SCL D5 (GPIO23); MIN D2 (GPIO2),
//! HOUR D6 (GPIO16, shared with the RTC's SQW). GPIO16 is UART0 TX by default, so the console runs
//! on the USB-C port (USB Serial/JTAG) instead, see sdkconfig.defaults.

mod ble;
mod clock;
mod display;
mod net;
mod settings;
mod view;
mod web;

use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::hal::adc::attenuation;
use esp_idf_svc::hal::adc::oneshot::config::{AdcChannelConfig, Calibration};
use esp_idf_svc::hal::adc::oneshot::{AdcChannelDriver, AdcDriver};
use esp_idf_svc::hal::gpio::{Input, PinDriver, Pull};
use esp_idf_svc::hal::i2c::{I2cConfig, I2cDriver};
use esp_idf_svc::hal::peripherals::Peripherals;
use esp_idf_svc::hal::units::Hertz;
use esp_idf_svc::hal::task::thread::ThreadSpawnConfiguration;
use esp_idf_svc::nvs::{EspDefaultNvsPartition, EspNvs};

use display::{Chain, Frame};
use net::Status;
use settings::Settings;
use view::{Show, View};

pub const VERSION: &str = env!("CARGO_PKG_VERSION");

/// 170 V measurement on XIAO D0 (GPIO0): 2 MΩ from 170 V, 22 kΩ ∥ 100 nF to GND, so 170 V gives
/// 1.85 V in theory. Measured on the board: 170.0 V gave 1.949 V (the 2 MΩ is about 5 % low).
/// `HV_CAL` fine-tunes against the ADC once the clock reports a value.
const HV_DIVIDER: f32 = 170.0 / 1.949;
const HV_CAL: f32 = 169.9 / 169.3; // multimeter / app, 2026-12-17
/// 12 V input on XIAO D1 (GPIO1): 82 kΩ from 12 V, 8.2 kΩ ∥ 100 nF to GND, so 12 V gives 1.09 V.
/// Measured on the board: 11.62 V gave 1.048 V.
const IN_DIVIDER: f32 = 11.62 / 1.048;
const IN_CAL: f32 = 11.59 / 11.4; // multimeter / app, 2026-12-17

/// The RTC, shared by the display (temperature), the network loop (NTP) and the web page.
pub static RTC: Mutex<Option<clock::Rtc>> = Mutex::new(None);

pub struct App {
    pub settings: Settings,
    pub status: Status,
    pub show: Option<Show>,
    /// The setup network stays on until then (HOUR held).
    pub setup_until: Option<Instant>,
    /// Settings changed: write them to NVS.
    pub save: bool,
    pub boot: Instant,
    /// What the tubes show now, for the web page.
    pub frame: Frame,
    pub level: u8,
}

fn main() -> anyhow::Result<()> {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();
    log::info!("nixie-2017 {VERSION}");

    let p = Peripherals::take()?;
    let sysloop = EspSystemEventLoop::take()?;
    let nvs_part = EspDefaultNvsPartition::take()?;
    let mut nvs = EspNvs::new(nvs_part.clone(), "nixie", true)?;

    // XIAO ESP32-C6: GPIO3 low turns on the RF switch, GPIO14 low picks the ceramic antenna.
    let mut rf_en = PinDriver::output(p.pins.gpio3)?;
    rf_en.set_low()?;
    let mut ant = PinDriver::output(p.pins.gpio14)?;
    ant.set_low()?;

    // Tubes first, blank, so nothing random shows while the rest starts.
    let mut chain = Chain::new(
        PinDriver::output(p.pins.gpio19)?,
        PinDriver::output(p.pins.gpio18)?,
        PinDriver::output(p.pins.gpio20)?,
    )?;
    chain.write(0)?;

    let settings = settings::load(&nvs);
    clock::set_timezone(&settings.tz);

    let i2c = I2cDriver::new(p.i2c0, p.pins.gpio22, p.pins.gpio23, &I2cConfig::new().baudrate(Hertz(100_000)))?;
    let mut rtc = clock::Rtc::new(i2c);
    let mut rtc_ok = false;
    match rtc.read() {
        Ok(Some(t)) => {
            clock::set_now(t, 0);
            rtc_ok = true;
            log::info!("rtc: time read");
        }
        Ok(None) => log::warn!("rtc: time lost, waiting for NTP or the web page"),
        Err(e) => log::warn!("rtc: not found ({e})"),
    }
    let temp = rtc.temperature().ok();
    *RTC.lock().unwrap() = Some(rtc);

    let app = Arc::new(Mutex::new(App {
        settings,
        status: Status { rtc_ok, temp, ..Default::default() },
        show: None,
        setup_until: None,
        save: false,
        boot: Instant::now(),
        frame: Frame::BLANK,
        level: 0,
    }));

    // 170 V on D0 and the 12 V input on D1: average 32 calibrated readings each half second;
    // report changes of 0.5 V (170 V) or 0.1 V (input) and more.
    let (adc1, hv_pin, in_pin) = (p.adc1, p.pins.gpio0, p.pins.gpio1);
    let a = app.clone();
    std::thread::Builder::new().stack_size(4 * 1024).spawn(move || -> anyhow::Result<()> {
        let adc = AdcDriver::new(adc1)?;
        let cfg = AdcChannelConfig {
            attenuation: attenuation::adc_atten_t_ADC_ATTEN_DB_11,
            calibration: Calibration::Curve,
            ..Default::default()
        };
        let mut hv_ch = AdcChannelDriver::new(&adc, hv_pin, &cfg)?;
        let mut in_ch = AdcChannelDriver::new(&adc, in_pin, &cfg)?;
        let avg = |read: &mut dyn FnMut() -> Option<u16>| {
            let (mut sum, mut n) = (0u32, 0u32);
            for _ in 0..32 {
                if let Some(mv) = read() {
                    sum += mv as u32;
                    n += 1;
                }
            }
            (n > 0).then(|| sum as f32 / n as f32 / 1000.0)
        };
        loop {
            let hv = avg(&mut || hv_ch.read().ok());
            let vin = avg(&mut || in_ch.read().ok());
            {
                let mut a = a.lock().unwrap();
                if let Some(v) = hv {
                    let dv = (v * HV_DIVIDER * HV_CAL * 10.0).round().clamp(0.0, 3000.0) as u16;
                    if dv.abs_diff(a.status.hv_dv) >= 5 {
                        a.status.hv_dv = dv;
                    }
                }
                if let Some(v) = vin {
                    let mv = (v * IN_DIVIDER * IN_CAL * 1000.0).round().clamp(0.0, 40_000.0) as u16;
                    if mv.abs_diff(a.status.vin_mv) >= 100 {
                        a.status.vin_mv = mv;
                    }
                }
            }
            std::thread::sleep(Duration::from_millis(500));
        }
    })?;

    let min_btn = PinDriver::input(p.pins.gpio2, Pull::Up)?;
    let hour_btn = PinDriver::input(p.pins.gpio16, Pull::Up)?;

    // The display runs above the network tasks' default priority so dimming stays steady.
    ThreadSpawnConfiguration { name: Some(c"tubes"), priority: 10, ..Default::default() }.set()?;
    let a = app.clone();
    std::thread::Builder::new().stack_size(6 * 1024).spawn(move || {
        if let Err(e) = tubes(a, chain, min_btn, hour_btn) {
            log::error!("tubes: {e}");
        }
    })?;
    ThreadSpawnConfiguration::default().set()?;

    let wifi = net::new_wifi(p.modem, sysloop, nvs_part)?;
    let a = app.clone();
    std::thread::Builder::new().stack_size(4 * 1024).spawn(move || net::dns_server(a))?;
    let _server = web::start(app.clone(), wifi.clone())?;
    if let Err(e) = ble::start(app.clone()) {
        log::error!("ble: {e}");
    }

    // An update that got this far works; keep it.
    if let Ok(mut ota) = esp_idf_svc::ota::EspOta::new() {
        let _ = ota.mark_running_slot_valid();
    }

    // Saves settings when the web page has changed them.
    let a = app.clone();
    std::thread::Builder::new().stack_size(6 * 1024).spawn(move || loop {
        std::thread::sleep(Duration::from_millis(300));
        let s = {
            let mut app = a.lock().unwrap();
            if !std::mem::take(&mut app.save) {
                continue;
            }
            app.settings.clone()
        };
        clock::set_timezone(&s.tz);
        if let Err(e) = settings::save(&mut nvs, &s) {
            log::error!("settings: save failed: {e}");
        }
    })?;

    net::run(app, wifi)
}

/// Steps the time by the buttons and writes it to the RTC.
fn step_time(hours: bool) {
    if !clock::is_set() {
        clock::set_now(1_767_225_600, 0); // 2026-01-01 00:00 UTC as a starting point
    }
    let (epoch, _) = clock::now();
    let mut l = clock::local(epoch);
    if hours {
        l.hour = (l.hour + 1) % 24;
    } else {
        l.minute = (l.minute + 1) % 60;
    }
    l.second = 0;
    let t = clock::from_local(&l);
    clock::set_now(t, 0);
    if let Some(rtc) = RTC.lock().unwrap().as_mut() {
        let _ = rtc.write(t);
    }
}

struct Button {
    down_since: Option<Instant>,
    held_fired: bool,
}

enum Press {
    None,
    Short,
    Held,
}

impl Button {
    fn new() -> Self {
        Self { down_since: None, held_fired: false }
    }

    fn update(&mut self, down: bool, hold: Duration) -> Press {
        match (down, self.down_since) {
            (true, None) => {
                self.down_since = Some(Instant::now());
                self.held_fired = false;
                Press::None
            }
            (true, Some(t)) if !self.held_fired && t.elapsed() >= hold => {
                self.held_fired = true;
                Press::Held
            }
            (false, Some(t)) => {
                self.down_since = None;
                if !self.held_fired && t.elapsed() >= Duration::from_millis(30) {
                    Press::Short
                } else {
                    Press::None
                }
            }
            _ => Press::None,
        }
    }
}

const PWM_PERIOD_MS: u64 = 10;

fn tubes(
    app: Arc<Mutex<App>>,
    mut chain: Chain<'static>,
    min_btn: PinDriver<'static, Input>,
    hour_btn: PinDriver<'static, Input>,
) -> anyhow::Result<()> {
    let mut view = View::new();
    let mut last_bits = u64::MAX;
    let mut minb = Button::new();
    let mut hourb = Button::new();
    let mut both_since: Option<Instant> = None;
    let mut last_temp = Instant::now();

    loop {
        // Buttons (pressed = low).
        let (m, h) = (min_btn.is_low(), hour_btn.is_low());
        if m && h {
            let t = *both_since.get_or_insert_with(Instant::now);
            if t.elapsed() > Duration::from_secs(2) {
                app.lock().unwrap().show = Some(Show::Test { since: Instant::now() });
                both_since = Some(Instant::now() + Duration::from_secs(3600));
            }
            minb = Button::new();
            hourb = Button::new();
            minb.held_fired = true;
            hourb.held_fired = true;
        } else {
            both_since = None;
            match minb.update(m, Duration::from_millis(1500)) {
                Press::Short => step_time(false),
                Press::Held => {
                    let mut a = app.lock().unwrap();
                    let ip = a.status.sta_ip.or(a.status.ap_ip).map(|i| i.octets()).unwrap_or([0; 4]);
                    a.show = Some(Show::Info { since: Instant::now(), temp: a.status.temp, ip });
                }
                Press::None => {}
            }
            match hourb.update(h, Duration::from_secs(3)) {
                Press::Short => step_time(true),
                Press::Held => {
                    let mut a = app.lock().unwrap();
                    a.setup_until = Some(Instant::now() + Duration::from_secs(15 * 60));
                    a.show = Some(Show::Test { since: Instant::now() - Duration::from_millis(10_800) });
                    log::info!("setup network on for 15 minutes");
                }
                Press::None => {}
            }
        }

        if last_temp.elapsed() > Duration::from_secs(60) {
            last_temp = Instant::now();
            let t = RTC.lock().unwrap().as_mut().and_then(|r| r.temperature().ok());
            app.lock().unwrap().status.temp = t;
        }

        let (out, reverse, invert) = {
            let mut a = app.lock().unwrap();
            let s = a.settings.clone();
            let (out, done) = view.compose(&s, a.show.as_ref());
            if done {
                a.show = None;
            }
            a.frame = out.frame;
            a.level = out.level;
            (out, s.reverse_tubes, s.invert_signals)
        };
        if chain.set_inverted(invert)? {
            last_bits = u64::MAX; // write again with the new levels
        }

        let bits = if out.level == 0 { 0 } else { display::bits(&out.frame, reverse) };
        if out.level >= 10 || bits == 0 {
            if bits != last_bits {
                chain.write(bits)?;
                last_bits = bits;
            }
            std::thread::sleep(Duration::from_millis(PWM_PERIOD_MS));
        } else {
            // Dimming: on for `level` ms of every 10 ms.
            chain.write(bits)?;
            std::thread::sleep(Duration::from_millis(out.level as u64));
            chain.write(0)?;
            last_bits = 0;
            std::thread::sleep(Duration::from_millis(PWM_PERIOD_MS - out.level as u64));
        }
    }
}
