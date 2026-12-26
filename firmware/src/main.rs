//! Nixie-klokke: nRF52840 + 4 × IN-14 + 6 × TPIC6B595.
//!
//! Oppgaver:
//! * `power_task`  – måler VBUS, styrer STUSB4500 (≥ 12 V) og slår HV av/på.
//! * `display_task` – leser RV-3032, tegner tid/ACP, lysstyrke og nattmodus.
//! * BLE (i `main`) – CTS + status/innstillinger for nettsida og iPhone.
//!
//! Pinnetilordning: se `docs/maskinvare.md`.

#![no_std]
#![no_main]

mod ble;
mod dfu;
mod tpic;
mod rv3032;
mod state;
mod stusb4500;

use defmt::{info, unwrap, warn};
use embassy_embedded_hal::shared_bus::asynch::i2c::I2cDevice;
use embassy_executor::Spawner;
use embassy_futures::select::{select, select3, Either, Either3};
use embassy_nrf::gpio::{Input, Level, Output, OutputDrive, Pull};
use embassy_nrf::mode::Async;
use embassy_nrf::peripherals::{RNG, SPI2, TWISPI0};
use embassy_nrf::pwm::{DutyCycle, Prescaler, SimpleConfig, SimplePwm};
use embassy_nrf::saadc::{self, ChannelConfig, Saadc};
use embassy_nrf::spim::{self, Spim};
use embassy_nrf::twim::{self, Twim};
use embassy_nrf::wdt::{self, Watchdog, WatchdogHandle};
use embassy_nrf::{bind_interrupts, rng};
use embassy_sync::blocking_mutex::raw::NoopRawMutex;
use embassy_sync::mutex::Mutex;
use embassy_time::{Duration, Instant, Timer};
use nixie_core::hv;
use nixie_core::pi::{pi_due, PiShow, PI_STEP_MS};
use nixie_core::display::{
    acp_due, acp_frame, acp_night_due, date_due, date_frame, ACP_NIGHT_STEPS, DATE_STEPS, DATE_STEP_MS, clock_frame, selftest_frame, Frame, ACP_STEPS, ACP_STEP_MS, SELFTEST_STEPS, SELFTEST_STEP_MS,
};
use nixie_core::power::{choose_request, parse_rdo, sink_pdo, vbus_mv_from_adc, HvGate, SourceCaps, VoltageRequest, SINK_MA};
use nixie_core::protocol::{protocol_bits, status_flags, Settings};
use nrf_sdc::mpsl::MultiprotocolServiceLayer;
use nrf_sdc::{self as sdc, mpsl};
use static_cell::StaticCell;
use {defmt_rtt as _, panic_probe as _};

bind_interrupts!(struct Irqs {
    RNG => rng::InterruptHandler<RNG>;
    EGU0_SWI0 => mpsl::LowPrioInterruptHandler;
    CLOCK_POWER => mpsl::ClockInterruptHandler;
    RADIO => mpsl::HighPrioInterruptHandler;
    TIMER0 => mpsl::HighPrioInterruptHandler;
    RTC0 => mpsl::HighPrioInterruptHandler;
    TWISPI0 => twim::InterruptHandler<TWISPI0>;
    SPI2 => spim::InterruptHandler<SPI2>;
    SAADC => saadc::InterruptHandler;
});

type I2cBus = Mutex<NoopRawMutex, Twim<'static>>;
type SharedI2c = I2cDevice<'static, NoopRawMutex, Twim<'static>>;

#[embassy_executor::task]
async fn mpsl_task(mpsl: &'static MultiprotocolServiceLayer<'static>) -> ! {
    mpsl.run().await
}

// ---------------------------------------------------------------------------
// Strøm
// ---------------------------------------------------------------------------

#[embassy_executor::task]
async fn power_task(
    mut adc: Saadc<'static, 2>,
    i2c: SharedI2c,
    mut hv_pwm: SimplePwm<'static>,
    mut hv_en: Output<'static>,
    mut alert: Input<'static>,
) {
    let mut pd = stusb4500::Stusb4500::new(i2c);
    let mut gate = HvGate::new();
    let mut caps: Option<SourceCaps> = None;
    let mut attached = false;
    let mut too_weak = false;
    let mut want_12v = false;
    let mut resets_left: u8 = 3;
    let mut last_reset = Instant::now();
    let mut contract = (0u16, 0u16); // (mV, mA)
    let mut tick: u32 = 0;
    // 170 V-justering (HV_PWM, se core/src/hv.rs): duty er andelen høy. 100 % gir lavest spenning
    // (ca. 142 V), og HV slås alltid på derfra. Korreksjonen fra den lukkede sløyfen huskes mellom
    // hver gang HV slås av og på. hv_ticks: hvor lenge HV har vært på.
    let mut duty: u16 = hv::PWM_TOP;
    let mut corr: i32 = 0;
    let mut hv_ticks: u32 = 0;

    adc.calibrate().await;

    // Sink-PDO-er: PDO3 = 20 V (høyest prioritet), PDO2 = 15 V. 12 V legges
    // inn senere hvis laderen verken har 20 eller 15 V.
    let pd_ok = match pd.init().await {
        Ok(id) => {
            info!("[pd] STUSB4500, device-ID 0x{:02x}", id);
            let ok = pd.set_sink_pdos(&[sink_pdo(15_000, SINK_MA), sink_pdo(20_000, SINK_MA)]).await.is_ok()
                && pd.soft_reset().await.is_ok();
            last_reset = Instant::now();
            ok
        }
        Err(_) => {
            warn!("[pd] fant ikke STUSB4500 på I2C");
            false
        }
    };

    loop {
        // Vent på ALERT (lav) eller neste måling om 200 ms.
        if let Either::First(()) = select(alert.wait_for_low(), Timer::after_millis(200)).await {
            if let Ok(ev) = pd.service_alert().await {
                if let Some(c) = ev.caps {
                    info!("[pd] laderen tilbyr: {}", c.by_position[..c.count]);
                    match choose_request(&c) {
                        Some(v) => {
                            too_weak = false;
                            if v == VoltageRequest::V12 && !want_12v {
                                // Ingen 20/15 V: legg 12 V inn som PDO3 og forhandle på nytt.
                                info!("[pd] bytter til 12 V");
                                want_12v = true;
                                let _ = pd.set_sink_pdos(&[sink_pdo(15_000, SINK_MA), sink_pdo(12_000, SINK_MA)]).await;
                                let _ = pd.soft_reset().await;
                            }
                        }
                        None => {
                            warn!("[pd] laderen tilbyr ikke ≥ 12 V – HV forblir av");
                            too_weak = true;
                        }
                    }
                    caps = Some(c);
                }
                if ev.attach_changed {
                    // Ny lader: glem det vi visste, og be om 20 V igjen hvis vi
                    // byttet til 12 V for den forrige.
                    caps = None;
                    too_weak = false;
                    resets_left = 3;
                    last_reset = Instant::now();
                    if want_12v {
                        want_12v = false;
                        let _ = pd.set_sink_pdos(&[sink_pdo(15_000, SINK_MA), sink_pdo(20_000, SINK_MA)]).await;
                        let _ = pd.soft_reset().await;
                    }
                }
            }
            // Hvis ALERT fortsatt er lav (ukjent alarm), unngå en tett løkke.
            if alert.is_low() {
                Timer::after_millis(20).await;
            }
            continue;
        }

        let mut buf = [0i16; 2];
        adc.sample(&mut buf).await;
        let vbus = vbus_mv_from_adc(buf[0]);
        // 170V FEEDBACK (R12–R15 på AIN1): målt skinne i mV
        let hv_meas = hv::sense_mv_from_adc(buf[1]);

        // PD-status hvert sekund
        if pd_ok && tick % 5 == 0 {
            attached = pd.attached().await.unwrap_or(false);
            contract = match pd.rdo().await {
                Ok(rdo) if rdo != 0 => {
                    let (pos, ma) = parse_rdo(rdo);
                    match caps.as_ref().and_then(|c| c.at_position(pos)) {
                        Some(p) => (p.mv, p.max_ma),
                        None => (nearest_fixed(vbus), ma),
                    }
                }
                _ => (0, 0),
            };
            // Har vi ikke fått Source_Capabilities, be om dem på nytt (maks 3 ganger).
            if attached && caps.is_none() && resets_left > 0 && last_reset.elapsed() > Duration::from_secs(3) {
                resets_left -= 1;
                last_reset = Instant::now();
                let _ = pd.soft_reset().await;
            }
        }
        tick = tick.wrapping_add(1);

        let dark = state::get(&state::DISPLAY_DARK);
        let hv_on = gate.update(vbus) && !dark && !too_weak;
        hv_ticks = if hv_on { hv_ticks.saturating_add(1) } else { 0 };
        // Myk start: duty står på 100 % mens HV er av, og kjøres ned mot settpunktet med høyst
        // RAMP_STEP per 200 ms (ca. 2,5 s til 170 V). Duty settes før HV_EN.
        // Ønsket spenning fra innstillingene (appen), 145–185 V.
        let target_mv = state::get(&state::SETTINGS).hv_target_dv as u32 * 100;
        let want = hv::duty_for_mv(hv::setpoint_mv(target_mv, corr));
        duty = if hv_on { hv::ramp(duty, want) } else { hv::PWM_TOP };
        hv_pwm.set_duty(0, DutyCycle::inverted(duty));
        hv_en.set_level(if hv_on { Level::High } else { Level::Low });

        // Lukket sløyfe: når rampen er ferdig og HV har vært på i 2 s, flyttes settpunktet ut fra
        // 170V FEEDBACK. correction_step gjør ingenting hvis målingen ikke er troverdig, og holder
        // korreksjonen innenfor ±TRIM_LIMIT_MV fra modellen.
        if hv_on && duty == want && hv_ticks > 10 {
            corr = hv::correction_step(corr, hv_meas, target_mv);
        }

        let pd_active = contract.0 != 0;
        state::update_status(|s| {
            s.vbus_mv = vbus;
            s.hv_dv = (hv_meas / 100).min(u16::MAX as u32) as u16;
            s.pd_mv = contract.0;
            s.pd_max_ma = contract.1;
            s.pdo_mask = caps.as_ref().map_or(0, |c| c.mask());
            s.protocol = if attached { protocol_bits::ATTACHED } else { 0 }
                | if caps.is_some() { protocol_bits::CAPS_READ } else { 0 }
                | if pd_active { protocol_bits::PD } else { 0 };
            let keep = s.flags & (status_flags::RTC_VALID | status_flags::NIGHT_ACTIVE);
            s.flags = keep
                | if hv_on { status_flags::HV_ON } else { 0 }
                | if gate.is_on() { status_flags::INPUT_OK } else { 0 }
                | if pd_active { status_flags::PD_ACTIVE } else { 0 }
                | if too_weak { status_flags::SOURCE_TOO_WEAK } else { 0 };
        });
    }
}

/// Nærmeste standardspenning til målt VBUS (når laderens PDO-liste mangler).
fn nearest_fixed(vbus: u16) -> u16 {
    [5_000u16, 9_000, 12_000, 15_000, 20_000].into_iter().min_by_key(|v| v.abs_diff(vbus)).unwrap()
}

// ---------------------------------------------------------------------------
// Visning
// ---------------------------------------------------------------------------

/// Selvtest etter hver oppstart: 0000, 1111 … 9999 og så desimalpunktene, på full lysstyrke,
/// så en feilkoblet katode eller et dødt rør synes med en gang. Venter til 170 V har vært på i
/// ca. 3 s (myk start), men høyst 15 s; uten HV (for eksempel 5 V uten PD) kjøres den likevel,
/// slik at sekvensen kan sjekkes med måleinstrument på driverne.
async fn selftest(tubes: &mut tpic::Tpic<'static>) {
    let start = Instant::now();
    let mut hv_since: Option<Instant> = None;
    while start.elapsed() < Duration::from_secs(15) {
        if state::get(&state::STATUS).flags & status_flags::HV_ON != 0 {
            let t = *hv_since.get_or_insert(Instant::now());
            if t.elapsed() >= Duration::from_secs(3) {
                break;
            }
        } else {
            hv_since = None;
        }
        Timer::after_millis(100).await;
    }

    info!("[disp] selvtest");
    tubes.set_brightness(100);
    for step in 0..SELFTEST_STEPS {
        tubes.show(&selftest_frame(step)).await;
        Timer::after_millis(SELFTEST_STEP_MS).await;
    }
    tubes.show(&Frame::default()).await;
}

#[embassy_executor::task]
async fn display_task(mut tubes: tpic::Tpic<'static>, i2c: SharedI2c) {
    let mut rtc = rv3032::Rv3032::new(i2c);
    tubes.show(&Frame::default()).await;

    if rtc.configure_backup().await.is_err() {
        warn!("[rtc] fant ikke RV-3032");
    }
    let mut settings = match rtc.load_settings().await {
        Ok(Some(s)) => s,
        _ => Settings::default(),
    };
    state::set(&state::SETTINGS, settings);
    info!("[disp] innstillinger: {}", settings);
    if let Ok(n) = rtc.load_name().await {
        state::set(&state::NAME, n);
    }
    state::NAME_LOADED.signal(());

    selftest(&mut tubes).await;

    // (steg, antall steg, nattrunde med vanlig lysstyrke)
    let mut acp_step: Option<(u16, u16, bool)> = None;
    let mut last_acp_minute: Option<u16> = None;
    // Steg i datovisningen
    let mut date_step: Option<u16> = None;
    let mut last_date_minute: Option<u16> = None;
    // π-visningen (påskeegg), regnes ut mens den vises
    let mut pi_show: Option<PiShow> = None;
    let mut persist_at: Option<Instant> = None;

    loop {
        let wait_ms = if acp_step.is_some() {
            ACP_STEP_MS
        } else if pi_show.is_some() {
            PI_STEP_MS
        } else if date_step.is_some() {
            DATE_STEP_MS
        } else {
            100
        };
        match select3(Timer::after(Duration::from_millis(wait_ms)), state::SET_TIME.wait(), state::NEW_SETTINGS.wait()).await {
            Either3::First(()) => {}
            Either3::Second(local) => {
                // Telefonen gir lokal tid; RTC-en holder UTC.
                let dt = settings.to_utc(&local);
                if rtc.set(&dt).await.is_err() {
                    warn!("[rtc] kunne ikke stille tiden");
                }
            }
            Either3::Third(s) => {
                settings = s;
                state::set(&state::SETTINGS, s);
                // Vent litt før EEPROM-skriving, slik at en glidebryter ikke sliter den ut.
                persist_at = Some(Instant::now() + Duration::from_secs(5));
            }
        }

        if let Some((n, len)) = state::NEW_NAME.try_take() {
            // Lagre ventende innstillinger og navnet, og start på nytt med det nye BLE-navnet.
            if persist_at.take().is_some() && rtc.store_settings(&settings).await.is_err() {
                warn!("[rtc] kunne ikke lagre innstillinger");
            }
            if rtc.store_name(&n, len).await.is_err() {
                warn!("[rtc] kunne ikke lagre navnet");
            } else {
                info!("[disp] nytt navn lagret, starter på nytt");
                Timer::after_millis(500).await;
                cortex_m::peripheral::SCB::sys_reset();
            }
        }

        if persist_at.is_some_and(|t| Instant::now() >= t) {
            persist_at = None;
            if rtc.store_settings(&settings).await.is_err() {
                warn!("[rtc] kunne ikke lagre innstillinger");
            }
        }

        let now = rtc.now().await.ok().flatten().map(|utc| settings.to_local(&utc));
        state::set(&state::NOW, now);

        if let Some(start) = state::ACP_REQUEST.try_take() {
            acp_step = start.then_some((0, ACP_NIGHT_STEPS, true));
        }
        if state::DATE_REQUEST.try_take().is_some() {
            date_step = Some(0);
        }
        if state::PI_REQUEST.try_take().is_some() {
            pi_show = Some(PiShow::new());
        }

        let manual = state::get(&state::MANUAL);
        if manual.is_some() {
            acp_step = None;
            date_step = None;
            pi_show = None;
        }
        let (frame, brightness, night) = match (manual, now) {
            // Manuell styring fra appen: vis bildet med vanlig lysstyrke.
            (Some(f), _) => (f, settings.brightness, false),
            (None, Some(dt)) => {
                let mod_ = dt.minute_of_day();
                if acp_step.is_none() && last_acp_minute != Some(mod_) {
                    if acp_night_due(&dt, &settings) {
                        info!("[disp] lang ACP-runde om natta");
                        last_acp_minute = Some(mod_);
                        acp_step = Some((0, ACP_NIGHT_STEPS, true));
                    } else if acp_due(&dt, &settings) {
                        last_acp_minute = Some(mod_);
                        acp_step = Some((0, ACP_STEPS, false));
                    }
                }
                if acp_step.is_some() {
                    date_step = None;
                    pi_show = None;
                } else if pi_show.is_none() && pi_due(&dt, &settings) {
                    info!("[disp] pi-dagen");
                    pi_show = Some(PiShow::new());
                }
                if pi_show.is_some() {
                    date_step = None;
                } else if date_step.is_none() && last_date_minute != Some(mod_) && date_due(&dt, &settings) {
                    last_date_minute = Some(mod_);
                    date_step = Some(0);
                }
                let mut brightness = settings.effective_brightness(mod_);
                let frame = match acp_step {
                    Some((step, len, long)) => {
                        acp_step = if step + 1 >= len { None } else { Some((step + 1, len, long)) };
                        if long {
                            brightness = settings.brightness;
                        }
                        acp_frame(step)
                    }
                    None => {
                        let clock = clock_frame(&dt, &settings);
                        match pi_show.as_mut().and_then(|p| p.next(&clock)) {
                            Some(f) => f,
                            None => {
                                pi_show = None;
                                match date_step {
                                    Some(step) => {
                                        date_step = (step + 1 < DATE_STEPS).then_some(step + 1);
                                        date_frame(step, &dt, &settings)
                                    }
                                    None => clock,
                                }
                            }
                        }
                    }
                };
                (frame, brightness, settings.is_night(mod_))
            }
            (None, None) => {
                // Ingen gyldig tid: blink «00:00» til telefonen har stilt klokka.
                let on = (Instant::now().as_millis() / 500) % 2 == 0;
                let mut f = Frame::default();
                if on {
                    for t in f.iter_mut() {
                        t.digit = Some(0);
                    }
                }
                (f, settings.brightness, false)
            }
        };

        tubes.show(&frame).await;
        tubes.set_frequency(settings.pwm_hz);
        tubes.set_brightness(brightness);
        state::set(&state::DISPLAY_DARK, brightness == 0);
        state::update_status(|s| {
            s.brightness = brightness;
            s.flags &= !(status_flags::RTC_VALID | status_flags::NIGHT_ACTIVE | status_flags::ACP_RUNNING);
            if acp_step.is_some() {
                s.flags |= status_flags::ACP_RUNNING;
            }
            if now.is_some() {
                s.flags |= status_flags::RTC_VALID;
            }
            if night {
                s.flags |= status_flags::NIGHT_ACTIVE;
            }
        });
    }
}

// ---------------------------------------------------------------------------
// Oppstart
// ---------------------------------------------------------------------------

fn build_sdc<'d, const N: usize>(
    p: nrf_sdc::Peripherals<'d>,
    rng: &'d mut rng::Rng<Async>,
    mpsl: &'d MultiprotocolServiceLayer,
    mem: &'d mut sdc::Mem<N>,
) -> Result<nrf_sdc::SoftdeviceController<'d>, nrf_sdc::Error> {
    sdc::Builder::new()?
        .support_adv()
        .support_peripheral()
        .support_dle_peripheral()
        .support_le_2m_phy()
        .support_phy_update_peripheral()
        .peripheral_count(1)?
        // 251 byte per radiopakke (Data Length Extension), så en DFU-bit på 244 byte går i én pakke.
        .buffer_cfg(251, 251, 3, 3)?
        .build(p, rng, mpsl, mem)
}

/// Knappene HOUR (P1.10, pad 2) og MIN (P0.29, pad 8) på E73-modulen, mot GND (intern pull-up).
/// Kort trykk: timen/minuttet ett steg fram (sekundene nullstilles). Holdt inne: fortsetter å
/// telle, raskere etter hvert. Begge holdt i 3 s: rørtest (ACP-runde).
#[embassy_executor::task]
async fn button_task(hour: Input<'static>, min: Input<'static>) -> ! {
    const POLL_MS: u64 = 20;
    let mut down_ms = [0u32; 2];
    let mut next_ms = [0u32; 2];
    let mut both_ms = 0u32;
    loop {
        Timer::after_millis(POLL_MS).await;
        let down = [hour.is_low(), min.is_low()];
        if down[0] && down[1] {
            both_ms += POLL_MS as u32;
            if both_ms == 3000 {
                info!("[knapp] begge holdt: rørtest");
                state::ACP_REQUEST.signal(true);
            }
            // Ikke tell tiden når begge holdes.
            down_ms = [u32::MAX / 2; 2];
            continue;
        }
        both_ms = 0;
        for i in 0..2 {
            if !down[i] {
                down_ms[i] = 0;
                continue;
            }
            if down_ms[i] >= u32::MAX / 2 {
                continue; // var del av et dobbelttrykk, vent til den slippes
            }
            down_ms[i] += POLL_MS as u32;
            let t = down_ms[i];
            // Første steg etter 40 ms (avprelling), så gjentak etter 600 ms: hvert 250 ms,
            // og hvert 80 ms etter 3 s.
            let fire = if t == 40 {
                next_ms[i] = 600;
                true
            } else if t >= next_ms[i] && t > 40 {
                next_ms[i] = t + if t >= 3000 { 80 } else { 250 };
                true
            } else {
                false
            };
            if fire {
                step_time(i == 0);
            }
        }
    }
}

/// Stiller lokal tid ett steg fram (time eller minutt) og sender den til visningsoppgaven,
/// som skriver den til RTC-en.
fn step_time(hours: bool) {
    let mut t = state::get(&state::NOW).unwrap_or(nixie_core::time::DateTime::new(2026, 1, 1, 0, 0, 0));
    if hours {
        t.hour = (t.hour + 1) % 24;
    } else {
        t.minute = (t.minute + 1) % 60;
    }
    t.second = 0;
    state::set(&state::NOW, Some(t));
    state::SET_TIME.signal(t);
}

#[embassy_executor::task]
async fn watchdog_task(mut handle: WatchdogHandle) -> ! {
    // Bootloaderen starter watchdogen (5 s). Mates så lenge executoren lever.
    loop {
        handle.pet();
        Timer::after_secs(1).await;
    }
}

/// Statisk tilfeldig BLE-adresse avledet fra FICR (unik per brikke).
fn ble_address() -> [u8; 6] {
    let ficr = embassy_nrf::pac::FICR;
    let lo = ficr.deviceaddr(0).read();
    let hi = ficr.deviceaddr(1).read();
    let mut a = [0u8; 6];
    a[..4].copy_from_slice(&lo.to_le_bytes());
    a[4..].copy_from_slice(&(hi as u16).to_le_bytes());
    a[5] |= 0xC0; // «static random»-adresse krever de to øverste bitene satt
    a
}

#[embassy_executor::main]
async fn main(spawner: Spawner) {
    let p = embassy_nrf::init(Default::default());
    info!("Nixie-klokke starter");

    // --- HV av før alt annet
    let hv_en = Output::new(p.P0_22, Level::Low, OutputDrive::Standard);

    // --- Watchdog fra bootloaderen (finnes ikke ved programmering via SWD uten bootloader)
    if let Some(cfg) = wdt::Config::try_new(&p.WDT) {
        if let Ok((_wdt, [handle])) = Watchdog::try_new(p.WDT, cfg) {
            spawner.spawn(unwrap!(watchdog_task(handle)));
        }
    }

    // --- I2C (RV-3032 og STUSB4500), 400 kHz, eksterne pull-ups
    static I2C_TX: StaticCell<[u8; 16]> = StaticCell::new();
    let mut i2c_cfg = twim::Config::default();
    i2c_cfg.frequency = twim::Frequency::K400;
    // SDA P0.26, SCL P0.07 (E73-modulen har ikke P0.27)
    let twim = Twim::new(p.TWISPI0, Irqs, p.P0_26, p.P0_07, i2c_cfg, I2C_TX.init([0; 16]));
    static I2C_BUS: StaticCell<I2cBus> = StaticCell::new();
    let bus = I2C_BUS.init(Mutex::new(twim));

    // --- TPIC6B595-kjeden: SPIM2 (SCK P0.13, DIN P0.15), LE/RCK P0.17, BL/G P0.20 (PWM0)
    let mut spi_cfg = spim::Config::default();
    spi_cfg.frequency = spim::Frequency::K500; // CD40109B ved 5 V: god margin
    spi_cfg.mode = spim::MODE_0; // TPIC6B595 skifter inn på stigende SRCK
    let spi = Spim::new_txonly(p.SPI2, Irqs, p.P0_13, p.P0_15, spi_cfg);
    let le = Output::new(p.P0_17, Level::Low, OutputDrive::Standard);
    let mut pwm_cfg = SimpleConfig::default();
    pwm_cfg.prescaler = Prescaler::Div16; // 1 MHz
    pwm_cfg.max_duty = tpic::PWM_TOP; // 1 kHz
    let bl = SimplePwm::new_1ch(p.PWM0, p.P0_20, &pwm_cfg);
    let tubes = tpic::Tpic::new(spi, le, bl);

    // --- 170 V-justering: PWM1 på P0.28 (HV_PWM), 16 kHz, to RC-ledd (R37/C18, R43/C29) inn i FBX via R11.
    // Høy pinne gir lav spenning; avslått PWM står høy. Starter på 100 % (ca. 142 V).
    let mut hv_cfg = SimpleConfig::default();
    hv_cfg.prescaler = Prescaler::Div1; // 16 MHz
    hv_cfg.max_duty = hv::PWM_TOP; // 16 kHz
    hv_cfg.ch0_idle_level = Level::High;
    let mut hv_pwm = SimplePwm::new_1ch(p.PWM1, p.P0_28, &hv_cfg);
    hv_pwm.set_duty(0, DutyCycle::inverted(hv::PWM_TOP));

    // --- VBUS-måling på AIN0 (P0.02)
    // AIN0 (P0.02): VBUS. AIN1 (P0.03): 170V FEEDBACK.
    let adc = Saadc::new(
        p.SAADC,
        Irqs,
        saadc::Config::default(),
        [ChannelConfig::single_ended(p.P0_02), ChannelConfig::single_ended(p.P0_03)],
    );
    // ALERT fra STUSB4500 (open drain, ekstern 10k pull-up)
    let pd_alert = Input::new(p.P0_24, Pull::None);

    // Knappene (valgfrie): HOUR på P1.10 (pad 2), MIN på P0.29 (pad 8), til GND (pad 5),
    // gjennom e73-breakout-kortet.
    let hour_btn = Input::new(p.P1_10, Pull::Up);
    let min_btn = Input::new(p.P0_29, Pull::Up);
    spawner.spawn(unwrap!(button_task(hour_btn, min_btn)));

    spawner.spawn(unwrap!(display_task(tubes, I2cDevice::new(bus))));
    spawner.spawn(unwrap!(power_task(adc, I2cDevice::new(bus), hv_pwm, hv_en, pd_alert)));

    // --- BLE (MPSL + SoftDevice Controller)
    let mpsl_p = mpsl::Peripherals::new(p.RTC0, p.TIMER0, p.TEMP, p.PPI_CH19, p.PPI_CH30, p.PPI_CH31);
    let lfclk_cfg = mpsl::raw::mpsl_clock_lfclk_cfg_t {
        // Bruk 32,768 kHz-krystallen på modulen hvis den finnes (bedre strømforbruk);
        // RC holder for BLE alene, tidsnøyaktigheten kommer fra RV-3028.
        source: mpsl::raw::MPSL_CLOCK_LF_SRC_RC as u8,
        rc_ctiv: mpsl::raw::MPSL_RECOMMENDED_RC_CTIV as u8,
        rc_temp_ctiv: mpsl::raw::MPSL_RECOMMENDED_RC_TEMP_CTIV as u8,
        accuracy_ppm: mpsl::raw::MPSL_DEFAULT_CLOCK_ACCURACY_PPM as u16,
        skip_wait_lfclk_started: mpsl::raw::MPSL_DEFAULT_SKIP_WAIT_LFCLK_STARTED != 0,
    };
    // Én timeslot-økt: nrf_mpsl::Flash skriver til flash i MPSL-timeslots (mark_booted, DFU over BLE).
    static SESSION_MEM: StaticCell<mpsl::SessionMem<1>> = StaticCell::new();
    static MPSL: StaticCell<MultiprotocolServiceLayer> = StaticCell::new();
    let mpsl = MPSL.init(unwrap!(mpsl::MultiprotocolServiceLayer::with_timeslots(
        mpsl_p,
        Irqs,
        lfclk_cfg,
        SESSION_MEM.init(mpsl::SessionMem::new())
    )));
    spawner.spawn(unwrap!(mpsl_task(&*mpsl)));

    let sdc_p = sdc::Peripherals::new(
        p.PPI_CH17, p.PPI_CH18, p.PPI_CH20, p.PPI_CH21, p.PPI_CH22, p.PPI_CH23, p.PPI_CH24, p.PPI_CH25, p.PPI_CH26,
        p.PPI_CH27, p.PPI_CH28, p.PPI_CH29,
    );
    let mut rng = rng::Rng::new(p.RNG, Irqs);
    let mut sdc_mem = sdc::Mem::<8192>::new();
    let sdc = unwrap!(build_sdc(sdc_p, &mut rng, mpsl, &mut sdc_mem));

    // Flash via MPSL (trygt mens radioen går) for firmwareoppdatering
    static FLASH: StaticCell<Mutex<NoopRawMutex, dfu::Flash>> = StaticCell::new();
    let flash = FLASH.init(Mutex::new(nrf_mpsl::Flash::take(mpsl, p.NVMC)));
    let mut fw = dfu::Dfu::new(flash);

    // Navnet leses fra EEPROM av visningsoppgaven; BLE starter med det (eller standardnavnet).
    let _ = select(state::NAME_LOADED.wait(), Timer::after_secs(2)).await;
    ble::run(sdc, ble_address(), &mut fw).await;
}
