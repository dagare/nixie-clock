//! Driver for ST STUSB4500 (USB PD-sink) over I2C, adresse 0x28
//! (ADDR0 = ADDR1 = GND).
//!
//! Registeradresser fra STs referansedriver (github.com/usb-c/STUSB4500) og
//! datablad DS12499.
//!
//! STUSB4500 forhandler selv ut fra sine sink-PDO-er (PDO3 har høyest
//! prioritet). Firmware skriver sink-PDO-ene i RAM ved oppstart og sender
//! soft reset. Laderen svarer da med Source_Capabilities, som vi leser fra
//! RX-bufferet når ALERT går lav. STUSB4500 lar bare den meldingen ligge ca.
//! 3 ms før neste melding overskriver den, så lesingen må skje raskt.

use embedded_hal_async::i2c::I2c;
use nixie_core::power::{header_msg_type, header_num_objects, parse_source_pdos, SourceCaps, MSG_SOURCE_CAPABILITIES};

pub const ADDR: u8 = 0x28;

mod reg {
    pub const ALERT_STATUS_1: u8 = 0x0B;
    pub const ALERT_STATUS_MASK: u8 = 0x0C;
    pub const PORT_STATUS_TRANS: u8 = 0x0D;
    pub const PORT_STATUS: u8 = 0x0E;
    pub const PRT_STATUS: u8 = 0x16;
    pub const PD_COMMAND_CTRL: u8 = 0x1A;
    pub const DEVICE_ID: u8 = 0x2F;
    /// RX_BYTE_CNT (0x30), RX_HEADER (0x31–0x32), RX_DATA_OBJ (0x33–)
    pub const RX_BYTE_CNT: u8 = 0x30;
    pub const TX_HEADER_LOW: u8 = 0x51;
    pub const DPM_PDO_NUMB: u8 = 0x70;
    pub const DPM_SNK_PDO2: u8 = 0x89;
    pub const RDO_REG_STATUS: u8 = 0x91;
}

mod bits {
    /// ALERT_STATUS_1: protokollmelding (PRT_STATUS) endret
    pub const AL_PRT: u8 = 1 << 1;
    /// ALERT_STATUS_1: CC-deteksjon (til-/frakobling) endret
    pub const AL_CC: u8 = 1 << 6;
    /// PRT_STATUS: melding mottatt
    pub const MSG_RECEIVED: u8 = 1 << 2;
    /// PORT_STATUS: lader tilkoblet
    pub const ATTACHED: u8 = 1 << 0;
}

/// Hendelser fra én ALERT-runde.
#[derive(Default)]
pub struct AlertEvent {
    pub caps: Option<SourceCaps>,
    pub attach_changed: bool,
}

pub struct Stusb4500<I> {
    i2c: I,
}

impl<I: I2c> Stusb4500<I> {
    pub fn new(i2c: I) -> Self {
        Self { i2c }
    }

    async fn read(&mut self, r: u8, buf: &mut [u8]) -> Result<(), I::Error> {
        self.i2c.write_read(ADDR, &[r], buf).await
    }

    async fn read8(&mut self, r: u8) -> Result<u8, I::Error> {
        let mut b = [0];
        self.read(r, &mut b).await?;
        Ok(b[0])
    }

    async fn write8(&mut self, r: u8, v: u8) -> Result<(), I::Error> {
        self.i2c.write(ADDR, &[r, v]).await
    }

    /// Leser enhets-ID, nullstiller gamle alarmer og slår på alarm for
    /// protokollmeldinger og til-/frakobling.
    pub async fn init(&mut self) -> Result<u8, I::Error> {
        let id = self.read8(reg::DEVICE_ID).await?;
        // Les (og dermed nullstill) alle alarm- og overgangsregistre, slik STs driver gjør.
        for r in reg::ALERT_STATUS_1..=reg::ALERT_STATUS_1 + 12 {
            self.read8(r).await?;
        }
        self.write8(reg::ALERT_STATUS_MASK, !(bits::AL_PRT | bits::AL_CC)).await?;
        Ok(id)
    }

    pub async fn attached(&mut self) -> Result<bool, I::Error> {
        Ok(self.read8(reg::PORT_STATUS).await? & bits::ATTACHED != 0)
    }

    /// Setter sink-PDO 2 og 3 (PDO1 = 5 V er påbudt og står urørt).
    /// STUSB4500 velger den høyeste PDO-en laderen kan levere, med PDO3 først.
    pub async fn set_sink_pdos(&mut self, pdos: &[u32]) -> Result<(), I::Error> {
        let n = pdos.len().min(2);
        let mut buf = [0u8; 1 + 8];
        buf[0] = reg::DPM_SNK_PDO2;
        for (i, p) in pdos[..n].iter().enumerate() {
            buf[1 + i * 4..5 + i * 4].copy_from_slice(&p.to_le_bytes());
        }
        self.i2c.write(ADDR, &buf[..1 + n * 4]).await?;
        self.write8(reg::DPM_PDO_NUMB, 1 + n as u8).await
    }

    /// Ber STUSB4500 sende Soft_Reset, slik at laderen sender
    /// Source_Capabilities på nytt og ny forhandling starter.
    pub async fn soft_reset(&mut self) -> Result<(), I::Error> {
        self.write8(reg::TX_HEADER_LOW, 0x0D).await?;
        self.write8(reg::PD_COMMAND_CTRL, 0x26).await
    }

    /// Gjeldende Request Data Object (0 = ingen PD-kontrakt).
    pub async fn rdo(&mut self) -> Result<u32, I::Error> {
        let mut b = [0u8; 4];
        self.read(reg::RDO_REG_STATUS, &mut b).await?;
        Ok(u32::from_le_bytes(b))
    }

    /// Kalles når ALERT er lav. Leser og nullstiller alarmen, og henter
    /// Source_Capabilities hvis det er den som ble mottatt.
    pub async fn service_alert(&mut self) -> Result<AlertEvent, I::Error> {
        let mut ev = AlertEvent::default();
        let mut al = [0u8; 2];
        self.read(reg::ALERT_STATUS_1, &mut al).await?;
        let status = al[0] & !al[1];

        if status & bits::AL_PRT != 0 && self.read8(reg::PRT_STATUS).await? & bits::MSG_RECEIVED != 0 {
            // Én burst: RX_BYTE_CNT, RX_HEADER (2) og opptil 7 dataobjekter
            let mut rx = [0u8; 3 + 28];
            self.read(reg::RX_BYTE_CNT, &mut rx).await?;
            let header = u16::from_le_bytes([rx[1], rx[2]]);
            let n = header_num_objects(header);
            if header_msg_type(header) == MSG_SOURCE_CAPABILITIES && n > 0 && rx[0] as usize == n * 4 {
                ev.caps = Some(parse_source_pdos(&rx[3..3 + n * 4]));
            }
        }
        if status & bits::AL_CC != 0 {
            let mut t = [0u8; 2];
            self.read(reg::PORT_STATUS_TRANS, &mut t).await?;
            ev.attach_changed = t[0] & 1 != 0;
        }
        Ok(ev)
    }
}
