//! Delt tilstand mellom oppgavene (BLE, visning, strøm).

use core::cell::Cell;

use embassy_sync::blocking_mutex::raw::CriticalSectionRawMutex;
use embassy_sync::blocking_mutex::Mutex;
use embassy_sync::signal::Signal;
use nixie_core::display::Frame;
use nixie_core::protocol::{name, Settings, Status, HV_TARGET_DEFAULT_DV, PWM_HZ_DEFAULT, TZ_DEFAULT_Q};
use nixie_core::time::DateTime;

type M = CriticalSectionRawMutex;

/// Gjeldende innstillinger (eies av visningsoppgaven, speiles hit).
pub static SETTINGS: Mutex<M, Cell<Settings>> = Mutex::new(Cell::new(Settings {
    brightness: 80,
    flags: 0,
    night_start: 0,
    night_end: 0,
    night_brightness: 0,
    acp_interval_min: 15,
    hv_target_dv: HV_TARGET_DEFAULT_DV,
    tz_q: TZ_DEFAULT_Q,
    date_interval_min: 0,
    pwm_hz: PWM_HZ_DEFAULT,
}));

/// BLE → visning: manuelt bilde fra appen (`None` = vanlig klokke). Nullstilles ved frakobling.
pub static MANUAL: Mutex<M, Cell<Option<Frame>>> = Mutex::new(Cell::new(None));

/// Siste kjente tid fra RTC (`None` = ugyldig/ikke stilt).
pub static NOW: Mutex<M, Cell<Option<DateTime>>> = Mutex::new(Cell::new(None));

/// Siste status (oppdateres av strøm- og visningsoppgaven).
pub static STATUS: Mutex<M, Cell<Status>> = Mutex::new(Cell::new(Status {
    vbus_mv: 0,
    pd_mv: 0,
    pd_max_ma: 0,
    pdo_mask: 0,
    flags: 0,
    protocol: 0,
    brightness: 0,
    hv_dv: 0,
}));

/// BLE → visning: still RTC til denne tiden.
pub static SET_TIME: Signal<M, DateTime> = Signal::new();

/// Navnet på klokka (bytes, lengde), lest fra EEPROM ved oppstart. Tomt = `Nixie-XXXX`.
pub static NAME: Mutex<M, Cell<([u8; name::MAX_LEN], usize)>> = Mutex::new(Cell::new(([0; name::MAX_LEN], 0)));

/// Visning → main: navnet er lest fra EEPROM, BLE kan starte.
pub static NAME_LOADED: Signal<M, ()> = Signal::new();

/// BLE → visning: lagre nytt navn i EEPROM og start på nytt, så BLE-navnet endres.
pub static NEW_NAME: Signal<M, ([u8; name::MAX_LEN], usize)> = Signal::new();

/// BLE → visning: nye innstillinger.
pub static NEW_SETTINGS: Signal<M, Settings> = Signal::new();

/// BLE → visning: start (`true`) eller stopp (`false`) en lang ACP-runde nå.
pub static ACP_REQUEST: Signal<M, bool> = Signal::new();

/// BLE → visning: vis datoen nå.
pub static DATE_REQUEST: Signal<M, ()> = Signal::new();

/// BLE → visning: vis π (påskeegg).
pub static PI_REQUEST: Signal<M, ()> = Signal::new();

/// Status endret – BLE sender notify.
pub static STATUS_CHANGED: Signal<M, ()> = Signal::new();

/// Visning → strøm: rørene er helt mørke (nattmodus 0 %), slå av HV.
pub static DISPLAY_DARK: Mutex<M, Cell<bool>> = Mutex::new(Cell::new(false));

pub fn get<T: Copy>(m: &Mutex<M, Cell<T>>) -> T {
    m.lock(|c| c.get())
}

pub fn set<T: Copy>(m: &Mutex<M, Cell<T>>, v: T) {
    m.lock(|c| c.set(v))
}

/// Oppdaterer status med `f` og varsler BLE hvis noe endret seg.
pub fn update_status(f: impl FnOnce(&mut Status)) {
    let changed = STATUS.lock(|c| {
        let old = c.get();
        let mut new = old;
        f(&mut new);
        c.set(new);
        // Ikke spam notify for små ADC-variasjoner.
        new.flags != old.flags
            || new.pd_mv != old.pd_mv
            || new.pdo_mask != old.pdo_mask
            || new.brightness != old.brightness
            || new.protocol != old.protocol
            || new.vbus_mv.abs_diff(old.vbus_mv) > 150
            || new.hv_dv.abs_diff(old.hv_dv) > 5
    });
    if changed {
        STATUS_CHANGED.signal(());
    }
}
