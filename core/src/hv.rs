//! Justering og måling av 170 V: PWM fra nRF (HV_PWM, P0.28) inn i tilbakekoblingen til LT3757, og
//! måledeleren 170V FEEDBACK (R12–R15) på AIN1.
//!
//! Tilbakekoblingen er en deler: R6–R9 (1108 kΩ) fra 170 V ned til FBX, og R10 (12 kΩ) parallelt
//! med R38 (100 kΩ), til sammen 10,7 kΩ, fra FBX til GND. PWM-en filtreres i to RC-ledd (R37/C18 og
//! R43/C29, 10 kΩ og 1 µF) til en likespenning Vc, som sender strøm gjennom R11 (56 kΩ) inn i FBX.
//! Filtermotstandene ligger i serie, så Ri er 76 kΩ effektivt. LT3757 holder FBX på 1,6 V, så
//!
//! ```text
//! Vut = 1,6 V + 1108k × (1,6 V / 10,7k + (1,6 V − Vc) / 76k)      Vc = 3,3 V × duty
//! ```
//!
//! Høy duty gir lav spenning: 0 % (pinnen lav) gir taket, ca. 190 V, og 100 % ca. 142 V. Taket er
//! satt av motstandene, ikke av fastvaren. HV_EN har pulldown, så boosten er av mens nRF er i reset.
//! Fastvaren starter på 100 % før HV_EN går høy og kjører duty ned mot målet ([`ramp`]). Målingen
//! på AIN1 justerer settpunktet innenfor ±[`TRIM_LIMIT_MV`] ([`correction_step`]), så en feil på
//! måledeleren aldri kan dra skinna langt fra modellen.

/// PWM-periode i tellerverdier: 16 MHz / 1000 = 16 kHz. De to RC-leddene (knekk ved 16 Hz) demper
/// PWM-en med flere hundre tusen ganger, så rippelen på skinna blir godt under 1 mV.
pub const PWM_TOP: u16 = 1000;
/// Standard settpunkt for skinna (appen kan endre det, se `protocol::HV_TARGET_DEFAULT_DV`).
pub const TARGET_MV: u32 = 160_000;
/// Laveste spenning fastvaren regulerer mot, like over gulvet på ca. 142 V (100 % duty). Under ca.
/// 150 V kan enkelte siffer i IN-14 la være å tenne eller flimre.
pub const MIN_MV: u32 = 145_000;
/// Høyeste spenning fastvaren ber om (taket i maskinvaren er ca. 190 V).
pub const MAX_MV: u32 = 185_000;
/// Største korreksjon fra den lukkede sløyfen i forhold til modellen.
pub const TRIM_LIMIT_MV: i32 = 10_000;
/// Største endring i duty per kall til [`ramp`] (myk start: ca. 2,4 V per trinn).
pub const RAMP_STEP: u16 = 50;

const R_TOP: i64 = 1_108_000; // R6–R9: 470k + 470k + 100k + 68k
const R10: i64 = 12_000;
const R38: i64 = 100_000; // parallelt med R10
const R_INJ: i64 = 56_000 + 10_000 + 10_000; // R11 + R43 + R37
const VFB_MV: i64 = 1_600;
const VDD_MV: i64 = 3_300;

/// Nominell utgangsspenning (mV) for en duty (0..=[`PWM_TOP`], andel høy). Toleransene (1 %
/// motstander, FBX ±1,5 %) gir noen volt avvik; det tar den lukkede sløyfen seg av.
pub fn hv_mv(duty: u16) -> u32 {
    // i µV, så avrundingen ikke gir ujevne trinn
    let (vfb, vc) = (VFB_MV * 1000, VDD_MV * 1000 * duty.min(PWM_TOP) as i64 / PWM_TOP as i64);
    ((vfb + R_TOP * vfb / R10 + R_TOP * vfb / R38 + R_TOP * (vfb - vc) / R_INJ) / 1000) as u32
}

/// Duty som gir nærmest `mv`, begrenset til [[`MIN_MV`], [`MAX_MV`]].
pub fn duty_for_mv(mv: u32) -> u16 {
    let mv = mv.clamp(MIN_MV, MAX_MV) as i64;
    // Vc = 1,6 V − (Vut − Vflyt) × Ri / 1108k, der Vflyt (Vc = 1,6 V) er hv_mv ved 1,6 V
    let flyt = (VFB_MV * 1000 + R_TOP * VFB_MV * 1000 / R10 + R_TOP * VFB_MV * 1000 / R38) / 1000;
    let vc = VFB_MV - (mv - flyt) * R_INJ / R_TOP;
    let d = (vc * PWM_TOP as i64 + VDD_MV / 2) / VDD_MV;
    let d = d.clamp(0, PWM_TOP as i64) as u16;
    // Avrundingen kan havne litt utenfor grensene: flytt ett trinn innover.
    if hv_mv(d) > MAX_MV as u32 {
        d + 1
    } else if hv_mv(d) < MIN_MV as u32 {
        d - 1
    } else {
        d
    }
}

/// Myk start: flytter `cur` mot `want` med høyst [`RAMP_STEP`].
pub fn ramp(cur: u16, want: u16) -> u16 {
    if cur > want {
        cur - (cur - want).min(RAMP_STEP)
    } else {
        cur + (want - cur).min(RAMP_STEP)
    }
}

// ---------------------------------------------------------------------------
// 170V FEEDBACK: måling av skinna (R12–R14 = 3 × 1 MΩ over R15 = 27 kΩ, 1 %) på AIN1 (P0.03)
// ---------------------------------------------------------------------------

/// Øvre del av måledeleren (R12–R14).
pub const SENSE_R_TOP: u32 = 3_000_000;
/// Nedre del av måledeleren (R15).
pub const SENSE_R_BOTTOM: u32 = 27_000;

/// Målt spenning på 170 V-skinna i millivolt. SAADC med intern 0,6 V referanse og gain 1/6
/// (3,6 V fullt utslag), 12 bit. Én LSB er ca. 0,1 V på skinna.
pub fn sense_mv_from_adc(raw: i16) -> u32 {
    let raw = raw.max(0) as u64;
    let pin_uv = raw * 3_600_000 / 4_096;
    (pin_uv * (SENSE_R_TOP + SENSE_R_BOTTOM) as u64 / SENSE_R_BOTTOM as u64 / 1_000) as u32
}

/// Målinger utenfor dette området brukes ikke til regulering (HV av, eller feil på måledeleren).
pub const SENSE_VALID_MV: core::ops::Range<u32> = 120_000..200_000;
/// Dødbånd rundt målet (ADC-en har ca. 0,1 V oppløsning på skinna).
pub const DEADBAND_MV: u32 = 200;
/// Største endring i korreksjonen per kall.
pub const CORR_STEP_MV: i32 = 1_000;

/// Ett reguleringstrinn (I-regulator): ny korreksjon (mV) av settpunktet ut fra målt spenning.
/// Halve avviket legges til per kall, høyst [`CORR_STEP_MV`], og korreksjonen holdes innenfor
/// ±[`TRIM_LIMIT_MV`]. Gjør ingenting hvis målingen ikke er troverdig.
/// Settpunktet til PWM-en er da `duty_for_mv(target + korreksjon)`.
pub fn correction_step(corr: i32, measured_mv: u32, target_mv: u32) -> i32 {
    if !SENSE_VALID_MV.contains(&measured_mv) || measured_mv.abs_diff(target_mv) <= DEADBAND_MV {
        return corr;
    }
    let err = target_mv as i32 - measured_mv as i32;
    (corr + (err / 2).clamp(-CORR_STEP_MV, CORR_STEP_MV)).clamp(-TRIM_LIMIT_MV, TRIM_LIMIT_MV)
}

/// Settpunktet (mV) for modellen: mål pluss korreksjon, begrenset til [`MIN_MV`]..[`MAX_MV`].
pub fn setpoint_mv(target_mv: u32, corr: i32) -> u32 {
    (target_mv as i64 + corr as i64).clamp(MIN_MV as i64, MAX_MV as i64) as u32
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sense_scale() {
        // 170 V gir 1,516 V på pinnen = raw 1725
        let raw = (1_516_350u64 * 4_096 / 3_600_000) as i16;
        assert!(sense_mv_from_adc(raw).abs_diff(170_000) < 150, "{}", sense_mv_from_adc(raw));
        assert_eq!(sense_mv_from_adc(-3), 0);
    }

    #[test]
    fn range_is_safe() {
        // 0 % (pinnen lav) er taket og må holde seg godt under 250 V (C16), også med toleranser.
        assert!(hv_mv(0).abs_diff(190_400) < 500, "{}", hv_mv(0));
        assert!(hv_mv(0) * 103 / 100 < 200_000);
        // 100 % er bunnen, under tennspenningen.
        assert!(hv_mv(PWM_TOP).abs_diff(142_300) < 500, "{}", hv_mv(PWM_TOP));
        // Flytende pinne (Vc ≈ 1,6 V) gir ca. 167 V.
        assert!(hv_mv(PWM_TOP * 16 / 33).abs_diff(167_100) < 500, "{}", hv_mv(PWM_TOP * 16 / 33));
    }

    #[test]
    fn monotonic_and_fine() {
        for d in 0..PWM_TOP {
            let (a, b) = (hv_mv(d), hv_mv(d + 1));
            assert!(a > b);
            assert!(a - b < 60, "trinn {} mV", a - b);
        }
    }

    #[test]
    fn duty_inverse() {
        for mv in (MIN_MV..=MAX_MV).step_by(1_000) {
            let d = duty_for_mv(mv);
            assert!(hv_mv(d).abs_diff(mv) < 100, "{} → {} → {}", mv, d, hv_mv(d));
        }
        assert!(hv_mv(duty_for_mv(300_000)) <= MAX_MV);
        assert!(hv_mv(duty_for_mv(0)) >= MIN_MV);
        assert!(hv_mv(duty_for_mv(TARGET_MV)).abs_diff(TARGET_MV) < 100);
    }

    #[test]
    fn ramp_is_soft() {
        assert_eq!(ramp(PWM_TOP, 420), PWM_TOP - RAMP_STEP);
        assert_eq!(ramp(440, 420), 420);
        assert_eq!(ramp(300, 420), 350);
        assert_eq!(ramp(420, 420), 420);
        // fra start til 170 V tar under 20 trinn (4 s med 200 ms per trinn)
        let mut d = PWM_TOP;
        let want = duty_for_mv(TARGET_MV);
        let mut n = 0;
        while d != want {
            d = ramp(d, want);
            n += 1;
        }
        assert!(n < 20, "{}", n);
    }

    #[test]
    fn correction_regulates() {
        // for høy spenning: settpunktet ned, for lav: opp
        assert_eq!(correction_step(0, 172_000, 170_000), -1_000);
        assert_eq!(correction_step(0, 169_000, 170_000), 500);
        assert_eq!(correction_step(300, 170_100, 170_000), 300);
        // ugyldig måling: ingen endring
        assert_eq!(correction_step(700, 5_000, 170_000), 700);
        assert_eq!(correction_step(700, 250_000, 170_000), 700);
        // aldri mer enn ±TRIM_LIMIT_MV
        let mut c = 0;
        for _ in 0..100 {
            c = correction_step(c, 121_000, 170_000);
        }
        assert_eq!(c, TRIM_LIMIT_MV);
        assert_eq!(setpoint_mv(170_000, c), 180_000);
        assert_eq!(setpoint_mv(MAX_MV, TRIM_LIMIT_MV), MAX_MV);
        assert_eq!(setpoint_mv(MIN_MV, -TRIM_LIMIT_MV), MIN_MV);
    }

    #[test]
    fn loop_converges_with_offset() {
        // Skinna står 4 V over modellen (toleranser): sløyfen finner korreksjonen.
        let mut c = 0;
        for _ in 0..30 {
            let actual = hv_mv(duty_for_mv(setpoint_mv(TARGET_MV, c))) + 4_000;
            c = correction_step(c, actual, TARGET_MV);
        }
        let actual = hv_mv(duty_for_mv(setpoint_mv(TARGET_MV, c))) + 4_000;
        assert!(actual.abs_diff(TARGET_MV) <= DEADBAND_MV + 100, "{}", actual);
    }
}
