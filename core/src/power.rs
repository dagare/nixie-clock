//! Strømlogikk: tolke USB PD-meldinger (Source_Capabilities, RDO), lage
//! sink-PDO-er for STUSB4500, velge spenning og avgjøre når høyspenningen
//! (170 V) får slås på.
//!
//! Krav: minst 12 V inn. Boosten til 170 V er dimensjonert for 12–20 V inn
//! (rørdriverne, TPIC6B595, får 5 V fra en LDO på VBUS).
//! Høyest mulig spenning foretrekkes: boosten får lavere pulsbredde og
//! mindre strøm inn, og alt på VBUS tåler 20 V.
//!
//! Alt her følger USB PD-standarden og er uavhengig av PD-brikken.

use crate::protocol::pdo_mask;

/// Fast spenning vi kan be om.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub enum VoltageRequest {
    V5,
    V9,
    V12,
    V15,
    V20,
}

impl VoltageRequest {
    pub const fn millivolts(self) -> u16 {
        match self {
            Self::V5 => 5_000,
            Self::V9 => 9_000,
            Self::V12 => 12_000,
            Self::V15 => 15_000,
            Self::V20 => 20_000,
        }
    }
}

/// Én fast spenning laderen tilbyr.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub struct FixedPdo {
    pub mv: u16,
    pub max_ma: u16,
}

/// Laderens Source_Capabilities.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub struct SourceCaps {
    /// Alle PDO-er i laderens rekkefølge (objektposisjon = indeks + 1).
    /// Ikke-faste PDO-er (PPS/AVS/batteri) har `mv == 0`.
    pub by_position: [FixedPdo; 7],
    pub count: usize,
    pub has_pps: bool,
}

impl SourceCaps {
    /// Faste PDO-er (hopper over PPS o.l.).
    pub fn fixed(&self) -> impl Iterator<Item = FixedPdo> + '_ {
        self.by_position[..self.count].iter().copied().filter(|p| p.mv != 0)
    }

    pub fn find(&self, mv: u16) -> Option<FixedPdo> {
        // Godta ±250 mV for å tåle avrunding.
        self.fixed().find(|p| p.mv.abs_diff(mv) <= 250)
    }

    /// PDO på objektposisjon `pos` (1-basert, som i RDO).
    pub fn at_position(&self, pos: u8) -> Option<FixedPdo> {
        let i = pos.checked_sub(1)? as usize;
        (i < self.count).then(|| self.by_position[i]).filter(|p| p.mv != 0)
    }

    /// Bitmaske til statuskarakteristikken.
    pub fn mask(&self) -> u8 {
        let mut m = 0;
        for (mv, bit) in [
            (5_000, pdo_mask::V5),
            (9_000, pdo_mask::V9),
            (12_000, pdo_mask::V12),
            (15_000, pdo_mask::V15),
            (20_000, pdo_mask::V20),
            (28_000, pdo_mask::V28),
        ] {
            if self.find(mv).is_some() {
                m |= bit;
            }
        }
        if self.has_pps {
            m |= pdo_mask::PPS;
        }
        m
    }
}

// ---------------------------------------------------------------------------
// USB PD-meldinger
// ---------------------------------------------------------------------------

/// Meldingstype for Source_Capabilities (datameldinger).
pub const MSG_SOURCE_CAPABILITIES: u8 = 1;

/// Felt i en PD-meldingsheader (16 bit).
pub fn header_msg_type(header: u16) -> u8 {
    (header & 0x1F) as u8
}

pub fn header_num_objects(header: u16) -> usize {
    ((header >> 12) & 0x7) as usize
}

/// Tolker dataobjektene i en Source_Capabilities-melding (4 byte per PDO,
/// little-endian).
pub fn parse_source_pdos(bytes: &[u8]) -> SourceCaps {
    let mut caps = SourceCaps::default();
    for chunk in bytes.chunks_exact(4).take(7) {
        let pdo = u32::from_le_bytes([chunk[0], chunk[1], chunk[2], chunk[3]]);
        caps.by_position[caps.count] = match pdo >> 30 {
            // Fast forsyning: spenning i bit 19..10 (50 mV), strøm i bit 9..0 (10 mA)
            0b00 => FixedPdo { mv: (((pdo >> 10) & 0x3FF) * 50) as u16, max_ma: ((pdo & 0x3FF) * 10) as u16 },
            // Augmented PDO (PPS/AVS)
            0b11 => {
                caps.has_pps = true;
                FixedPdo::default()
            }
            _ => FixedPdo::default(),
        };
        caps.count += 1;
    }
    caps
}

/// Request Data Object for fast PDO: objektposisjon (bit 30..28) og maks
/// strøm (bit 9..0, 10 mA).
pub fn parse_rdo(rdo: u32) -> (u8, u16) {
    (((rdo >> 28) & 0x7) as u8, ((rdo & 0x3FF) * 10) as u16)
}

/// Lager en fast sink-PDO (spenning i 50 mV, strøm i 10 mA). Flaggbitene i
/// PDO1 (dual role o.l.) settes ikke her – PDO1 skal ikke endres.
pub fn sink_pdo(mv: u16, ma: u16) -> u32 {
    (((mv as u32) / 50) << 10) | ((ma as u32) / 10)
}

/// Minste strøm vi krever av en PDO. Klokka trekker ca. 2,5 W
/// (≈ 0,2 A ved 12 V), så 0,5 A gir god margin.
pub const MIN_PDO_MA: u16 = 500;

/// Strøm vi ber om i sink-PDO-ene. Lavt krav gjør at flere ladere godtar
/// forespørselen.
pub const SINK_MA: u16 = 500;

/// Velger spenning: 20 V foretrekkes, deretter 15 V og 12 V. Returnerer
/// `None` hvis laderen ikke tilbyr noe ≥ 12 V – da forblir HV av.
pub fn choose_request(caps: &SourceCaps) -> Option<VoltageRequest> {
    [VoltageRequest::V20, VoltageRequest::V15, VoltageRequest::V12]
        .into_iter()
        .find(|v| caps.find(v.millivolts()).is_some_and(|p| p.max_ma >= MIN_PDO_MA))
}

// ---------------------------------------------------------------------------
// VBUS-måling
// ---------------------------------------------------------------------------

/// Spenningsdeler VBUS → AIN: 100 kΩ over 10 kΩ (faktor 11, 20 V → 1,82 V).
pub const VBUS_R_TOP: u32 = 100_000;
pub const VBUS_R_BOTTOM: u32 = 10_000;

/// SAADC med intern 0,6 V referanse og gain 1/6 gir 3,6 V fullt utslag.
/// `raw` er 12-bits resultat (0–4095); negative verdier klemmes til 0.
pub fn vbus_mv_from_adc(raw: i16) -> u16 {
    let raw = raw.max(0) as u32;
    let pin_mv = raw * 3_600 / 4_096;
    let mv = pin_mv * (VBUS_R_TOP + VBUS_R_BOTTOM) / VBUS_R_BOTTOM;
    mv.min(u16::MAX as u32) as u16
}

// ---------------------------------------------------------------------------
// Styring av høyspenning
// ---------------------------------------------------------------------------

/// Slå på HV når VBUS har vært over denne grensen i [`HV_ON_SAMPLES`]
/// målinger på rad. 12 V − 5 % toleranse − litt kabelfall.
pub const HV_ON_MV: u16 = 11_200;
/// Slå av HV umiddelbart under denne grensen (boosten er dimensjonert for
/// 12–20 V inn).
pub const HV_OFF_MV: u16 = 10_800;
/// Slå av HV ved overspenning (vi ber aldri om mer enn 20 V).
pub const HV_OVERVOLTAGE_MV: u16 = 22_000;
pub const HV_ON_SAMPLES: u8 = 5;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
#[cfg_attr(feature = "defmt", derive(defmt::Format))]
pub struct HvGate {
    on: bool,
    good: u8,
}

impl HvGate {
    pub const fn new() -> Self {
        Self { on: false, good: 0 }
    }

    pub fn is_on(&self) -> bool {
        self.on
    }

    /// Mates med hver ny VBUS-måling. Returnerer om HV skal være på.
    pub fn update(&mut self, vbus_mv: u16) -> bool {
        if !(HV_OFF_MV..HV_OVERVOLTAGE_MV).contains(&vbus_mv) {
            self.on = false;
            self.good = 0;
        } else if vbus_mv >= HV_ON_MV {
            self.good = self.good.saturating_add(1);
            if self.good >= HV_ON_SAMPLES {
                self.on = true;
            }
        } else {
            // Mellom av- og på-grensen: behold tilstanden (hysterese),
            // men nullstill tellinga mot «på».
            self.good = 0;
        }
        self.on
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fixed(mv: u32, ma: u32) -> u32 {
        ((mv / 50) << 10) | (ma / 10)
    }

    fn bytes(pdos: &[u32]) -> ([u8; 28], usize) {
        let mut raw = [0u8; 28];
        for (i, p) in pdos.iter().enumerate() {
            raw[i * 4..i * 4 + 4].copy_from_slice(&p.to_le_bytes());
        }
        (raw, pdos.len() * 4)
    }

    fn caps(pdos: &[u32]) -> SourceCaps {
        let (raw, n) = bytes(pdos);
        parse_source_pdos(&raw[..n])
    }

    #[test]
    fn header_fields() {
        // Source_Capabilities med 4 objekter, PD 3.0, revisjonsbit o.l. satt
        let h: u16 = (4 << 12) | (0b10 << 6) | 0x01;
        assert_eq!(header_msg_type(h), MSG_SOURCE_CAPABILITIES);
        assert_eq!(header_num_objects(h), 4);
    }

    #[test]
    fn parse_typical_charger() {
        let c = caps(&[fixed(5_000, 3_000), fixed(9_000, 3_000), fixed(15_000, 2_000), fixed(20_000, 1_500)]);
        assert_eq!(c.count, 4);
        assert_eq!(c.at_position(3), Some(FixedPdo { mv: 15_000, max_ma: 2_000 }));
        assert_eq!(c.mask(), pdo_mask::V5 | pdo_mask::V9 | pdo_mask::V15 | pdo_mask::V20);
        // 20 V finnes → 20 V velges
        assert_eq!(choose_request(&c), Some(VoltageRequest::V20));
    }

    #[test]
    fn prefers_20v() {
        let c = caps(&[fixed(5_000, 3_000), fixed(9_000, 3_000), fixed(12_000, 3_000), fixed(20_000, 3_250)]);
        assert_eq!(choose_request(&c), Some(VoltageRequest::V20));
    }

    #[test]
    fn falls_back_to_15v_then_12v() {
        let c = caps(&[fixed(5_000, 3_000), fixed(12_000, 3_000), fixed(15_000, 3_000)]);
        assert_eq!(choose_request(&c), Some(VoltageRequest::V15));
        let c = caps(&[fixed(5_000, 3_000), fixed(9_000, 3_000), fixed(12_000, 1_500)]);
        assert_eq!(choose_request(&c), Some(VoltageRequest::V12));
        // 20 V med for lite strøm hoppes over
        let c = caps(&[fixed(5_000, 3_000), fixed(12_000, 3_000), fixed(20_000, 300)]);
        assert_eq!(choose_request(&c), Some(VoltageRequest::V12));
    }

    #[test]
    fn weak_charger_rejected() {
        assert_eq!(choose_request(&caps(&[fixed(5_000, 3_000), fixed(9_000, 2_000)])), None);
        // 12 V med for lite strøm avvises også
        assert_eq!(choose_request(&caps(&[fixed(5_000, 3_000), fixed(12_000, 300)])), None);
    }

    #[test]
    fn pps_keeps_positions() {
        let pps = (0b11u32 << 30) | 1;
        let c = caps(&[fixed(5_000, 3_000), pps, fixed(20_000, 3_000)]);
        assert!(c.has_pps);
        assert_eq!(c.count, 3);
        assert_eq!(c.at_position(2), None);
        assert_eq!(c.at_position(3).unwrap().mv, 20_000);
        assert_eq!(c.at_position(0), None);
        assert_eq!(c.at_position(4), None);
        assert_eq!(c.mask() & pdo_mask::PPS, pdo_mask::PPS);
    }

    #[test]
    fn rdo_and_sink_pdo() {
        // Objektposisjon 3, operasjons-/maksstrøm 0,5 A
        let rdo = (3u32 << 28) | (50 << 10) | 50;
        assert_eq!(parse_rdo(rdo), (3, 500));
        assert_eq!(sink_pdo(12_000, 500), (240 << 10) | 50);
        assert_eq!(sink_pdo(20_000, 1_500), (400 << 10) | 150);
    }

    #[test]
    fn adc_conversion() {
        // 12 V / 11 = 1,0909 V → raw = 1,0909/3,6*4096 ≈ 1241
        let mv = vbus_mv_from_adc(1241);
        assert!(mv.abs_diff(12_000) < 50, "{mv}");
        assert_eq!(vbus_mv_from_adc(-5), 0);
    }

    #[test]
    fn hv_gate_hysteresis() {
        let mut g = HvGate::new();
        for _ in 0..HV_ON_SAMPLES - 1 {
            assert!(!g.update(12_000));
        }
        assert!(g.update(12_000));
        // Litt fall: blir stående på
        assert!(g.update(11_000));
        // Under grensen: av med en gang
        assert!(!g.update(10_700));
        // Mellomområdet slår ikke på igjen
        for _ in 0..10 {
            assert!(!g.update(11_000));
        }
        // 5 V-lader: aldri på
        let mut g = HvGate::new();
        for _ in 0..20 {
            assert!(!g.update(5_100));
        }
        // Overspenning
        let mut g = HvGate::new();
        for _ in 0..10 {
            g.update(20_000);
        }
        assert!(g.is_on());
        assert!(!g.update(23_000));
    }
}
