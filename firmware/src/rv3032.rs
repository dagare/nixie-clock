//! Driver for Micro Crystal RV-3032-C7 (I2C-adresse 0x51).
//!
//! Registre fra RV-3032-C7 Application Manual (rev. 1.3):
//! * tid i 0x01–0x07 (samme BCD-koding som RV-3028, se `nixie_core::time`)
//! * Status 0x0D (PORF, VLF), Temperature LSBs 0x0E (EEbusy), Control 1 0x10 (EERD)
//! * EEADDR/EEDATA/EECMD 0x3D–0x3F, konfigurasjon (med RAM-speil) C0h–CAh, bruker-EEPROM CBh–EAh
//!
//! Backup: superkondensatoren på VBACKUP lades av den innebygde ladepumpen (TCM 3,0 V) gjennom
//! 2 kΩ (fra firmware 1.8, før 7 kΩ), med Level Switching Mode. Manualen krever at backup-byttet er slått av (BSM = 00) i
//! RAM-speilet mens EEPROM-en leses eller skrives; det gjør `with_ee`.

use embassy_time::Timer;
use embedded_hal_async::i2c::I2c;
use nixie_core::protocol::{name, Settings, SETTINGS_LEN, SETTINGS_LEN_V2, SETTINGS_LEN_V3};
use nixie_core::time::{from_rtc_regs, to_rtc_regs, DateTime};

pub const ADDR: u8 = 0x51;

mod reg {
    pub const SECONDS: u8 = 0x01;
    pub const STATUS: u8 = 0x0D;
    pub const TEMP_LSB: u8 = 0x0E;
    pub const CONTROL1: u8 = 0x10;
    pub const EEADDR: u8 = 0x3D;
    pub const EEDATA: u8 = 0x3E;
    pub const EECMD: u8 = 0x3F;
    /// EEPROM PMU (RAM-speil og EEPROM-adresse)
    pub const PMU: u8 = 0xC0;
}

mod bits {
    /// Status: Power On Reset Flag – tiden er ugyldig
    pub const PORF: u8 = 1 << 1;
    /// Status: Voltage Low Flag – tiden kan være ugyldig
    pub const VLF: u8 = 1 << 0;
    /// Temperature LSBs: EEPROM opptatt
    pub const EEBUSY: u8 = 1 << 2;
    /// Control 1: slå av automatisk EEPROM-refresh
    pub const EERD: u8 = 1 << 2;
    /// PMU: BSM-feltet (bit 5:4)
    pub const BSM_MASK: u8 = 0b11 << 4;
    /// PMU ønsket: NCLKE = 1 (CLKOUT av), BSM = 10 (LSM), TCR = 01 (2 kΩ: τ ≈ 7 min med 0,22 F), TCM = 10 (3,0 V)
    pub const PMU_WANT: u8 = (1 << 6) | (0b10 << 4) | (0b01 << 2) | 0b10;
}

mod cmd {
    pub const WRITE_ONE: u8 = 0x21;
    pub const READ_ONE: u8 = 0x22;
}

/// Bruker-EEPROM (CBh–EAh, 32 byte): [magi, innstillinger (`SETTINGS_LEN` byte), sjekksum] i
/// CBh–DAh, og navnet [lengde, `name::MAX_LEN` byte, sjekksum] i DBh–EAh.
const SETTINGS_MAGIC: u8 = 0xA5;
const SETTINGS_EE_ADDR: u8 = 0xCB;
const NAME_EE_ADDR: u8 = 0xDB;
const _: () = assert!(SETTINGS_EE_ADDR as usize + SETTINGS_LEN + 2 <= NAME_EE_ADDR as usize);
const _: () = assert!(NAME_EE_ADDR as usize + name::MAX_LEN + 2 == 0xEB);

pub struct Rv3032<I> {
    i2c: I,
}

impl<I: I2c> Rv3032<I> {
    pub fn new(i2c: I) -> Self {
        Self { i2c }
    }

    async fn read_reg(&mut self, r: u8) -> Result<u8, I::Error> {
        let mut b = [0];
        self.i2c.write_read(ADDR, &[r], &mut b).await?;
        Ok(b[0])
    }

    async fn write_reg(&mut self, r: u8, v: u8) -> Result<(), I::Error> {
        self.i2c.write(ADDR, &[r, v]).await
    }

    /// Leser tiden. `Ok(None)` betyr at RTC-en har mistet tiden (PORF/VLF satt
    /// eller ugyldige registre).
    pub async fn now(&mut self) -> Result<Option<DateTime>, I::Error> {
        let mut r = [0u8; 7];
        self.i2c.write_read(ADDR, &[reg::SECONDS], &mut r).await?;
        if self.read_reg(reg::STATUS).await? & (bits::PORF | bits::VLF) != 0 {
            return Ok(None);
        }
        Ok(from_rtc_regs(&r))
    }

    pub async fn set(&mut self, dt: &DateTime) -> Result<(), I::Error> {
        let regs = to_rtc_regs(dt);
        let mut buf = [0u8; 8];
        buf[0] = reg::SECONDS;
        buf[1..].copy_from_slice(&regs);
        self.i2c.write(ADDR, &buf).await?;
        // Nullstill PORF og VLF slik at tiden regnes som gyldig.
        let st = self.read_reg(reg::STATUS).await?;
        self.write_reg(reg::STATUS, st & !(bits::PORF | bits::VLF)).await
    }

    // ---------------------------------------------------------------- EEPROM

    async fn wait_ee(&mut self) -> Result<(), I::Error> {
        for _ in 0..50 {
            if self.read_reg(reg::TEMP_LSB).await? & bits::EEBUSY == 0 {
                return Ok(());
            }
            Timer::after_millis(2).await;
        }
        Ok(())
    }

    /// EEPROM-tilgang: automatisk refresh av (EERD = 1) og backup-byttet av (BSM = 00 i
    /// RAM-speilet) mens `f` kjører; begge settes tilbake etterpå.
    async fn with_ee<R>(&mut self, f: impl AsyncFnOnce(&mut Self) -> Result<R, I::Error>) -> Result<R, I::Error> {
        let c1 = self.read_reg(reg::CONTROL1).await?;
        self.write_reg(reg::CONTROL1, c1 | bits::EERD).await?;
        self.wait_ee().await?;
        let pmu = self.read_reg(reg::PMU).await?;
        self.write_reg(reg::PMU, pmu & !bits::BSM_MASK).await?;
        let r = f(self).await;
        self.write_reg(reg::PMU, pmu).await?;
        self.write_reg(reg::CONTROL1, c1 & !bits::EERD).await?;
        r
    }

    async fn ee_cmd(&mut self, c: u8) -> Result<(), I::Error> {
        self.write_reg(reg::EECMD, c).await?;
        self.wait_ee().await
    }

    async fn ee_read(&mut self, addr: u8) -> Result<u8, I::Error> {
        self.write_reg(reg::EEADDR, addr).await?;
        self.ee_cmd(cmd::READ_ONE).await?;
        self.read_reg(reg::EEDATA).await
    }

    async fn ee_write(&mut self, addr: u8, v: u8) -> Result<(), I::Error> {
        if self.ee_read(addr).await? == v {
            return Ok(()); // spar EEPROM-sykluser
        }
        self.write_reg(reg::EEADDR, addr).await?;
        self.write_reg(reg::EEDATA, v).await?;
        self.ee_cmd(cmd::WRITE_ONE).await
    }

    /// Slår på trickle-lading av superkondensatoren (ladepumpe 3,0 V, 2 kΩ), Level Switching
    /// Mode og slår av CLKOUT. Skrives bare til EEPROM hvis verdien må endres; RAM-speilet
    /// settes alltid, så innstillingen gjelder med en gang.
    pub async fn configure_backup(&mut self) -> Result<(), I::Error> {
        let ee = self.with_ee(async |s| s.ee_read(reg::PMU).await).await?;
        if ee != bits::PMU_WANT {
            self.with_ee(async |s| s.ee_write(reg::PMU, bits::PMU_WANT).await).await?;
        }
        if self.read_reg(reg::PMU).await? != bits::PMU_WANT {
            self.write_reg(reg::PMU, bits::PMU_WANT).await?;
        }
        Ok(())
    }

    pub async fn load_settings(&mut self) -> Result<Option<Settings>, I::Error> {
        self.with_ee(async |s| {
            let mut buf = [0u8; SETTINGS_LEN + 2];
            for (i, b) in buf.iter_mut().enumerate() {
                *b = s.ee_read(SETTINGS_EE_ADDR + i as u8).await?;
            }
            if buf[0] != SETTINGS_MAGIC {
                return Ok(None);
            }
            // Nyeste format først, deretter 12 byte (uten PWM-frekvens) og 10 byte (uten tidssone).
            Ok([SETTINGS_LEN, SETTINGS_LEN_V3, SETTINGS_LEN_V2].into_iter().find_map(|len| {
                let body = &buf[1..=len];
                (checksum(body) == buf[len + 1]).then(|| Settings::decode(body)).flatten()
            }))
        })
        .await
    }

    pub async fn store_settings(&mut self, settings: &Settings) -> Result<(), I::Error> {
        let body = settings.encode();
        self.with_ee(async |s| {
            s.ee_write(SETTINGS_EE_ADDR, SETTINGS_MAGIC).await?;
            for (i, b) in body.iter().enumerate() {
                s.ee_write(SETTINGS_EE_ADDR + 1 + i as u8, *b).await?;
            }
            s.ee_write(SETTINGS_EE_ADDR + 1 + SETTINGS_LEN as u8, checksum(&body)).await
        })
        .await
    }
}

impl<I: I2c> Rv3032<I> {
    /// Navnet fra EEPROM, eller tomt (standardnavn) hvis det mangler eller er ugyldig.
    pub async fn load_name(&mut self) -> Result<([u8; name::MAX_LEN], usize), I::Error> {
        self.with_ee(async |s| {
            let mut buf = [0u8; name::MAX_LEN + 2];
            for (i, b) in buf.iter_mut().enumerate() {
                *b = s.ee_read(NAME_EE_ADDR + i as u8).await?;
            }
            let len = buf[0] as usize;
            let body = &buf[..=name::MAX_LEN];
            Ok((len <= name::MAX_LEN && checksum(body) == buf[name::MAX_LEN + 1])
                .then(|| name::parse(&buf[1..=len]))
                .flatten()
                .unwrap_or(([0; name::MAX_LEN], 0)))
        })
        .await
    }

    pub async fn store_name(&mut self, n: &[u8; name::MAX_LEN], len: usize) -> Result<(), I::Error> {
        let mut body = [0u8; name::MAX_LEN + 1];
        body[0] = len as u8;
        body[1..].copy_from_slice(n);
        self.with_ee(async |s| {
            for (i, b) in body.iter().enumerate() {
                s.ee_write(NAME_EE_ADDR + i as u8, *b).await?;
            }
            s.ee_write(NAME_EE_ADDR + body.len() as u8, checksum(&body)).await
        })
        .await
    }
}

fn checksum(b: &[u8]) -> u8 {
    b.iter().fold(0x5Au8, |a, x| a.rotate_left(1) ^ x)
}
