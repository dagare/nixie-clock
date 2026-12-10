//! Firmwareoppdatering med embassy-boot.
//!
//! * Over BLE (nettsida): ny firmware skrives side for side til DFU-partisjonen
//!   via `nrf_mpsl::Flash` (trygt mens radioen er aktiv), CRC32 kontrolleres,
//!   og bootloaderen bytter inn den nye versjonen ved neste oppstart.
//! * Over USB: `request_usb_dfu()` setter tilstanden `DfuDetach`, og
//!   bootloaderen starter i USB DFU-modus (`dfu-util`).
//!
//! Etter en vellykket oppstart kaller firmwaren `mark_booted()`. Uten det
//! ruller bootloaderen tilbake til forrige versjon.

use core::sync::atomic::{AtomicBool, Ordering};

use embassy_boot::{AlignedBuffer, FirmwareUpdater, FirmwareUpdaterConfig};
use embassy_embedded_hal::flash::partition::Partition;
use embassy_sync::blocking_mutex::raw::NoopRawMutex;
use embassy_sync::mutex::Mutex;
use nixie_core::protocol::{crc32_update, dfu};
use static_cell::StaticCell;

pub type Flash = nrf_mpsl::Flash<'static>;
type Part = Partition<'static, NoopRawMutex, Flash>;

/// Flash-side på nRF52840.
const PAGE: usize = 4096;

extern "C" {
    static __bootloader_dfu_start: u32;
    static __bootloader_dfu_end: u32;
}

fn dfu_start() -> u32 {
    unsafe { &__bootloader_dfu_start as *const u32 as u32 }
}

fn dfu_len() -> u32 {
    unsafe { (&__bootloader_dfu_end as *const u32 as u32) - dfu_start() }
}

/// Flash er minnetilordnet, så den kan leses direkte (også mens radioen går).
fn dfu_bytes(offset: u32, len: usize) -> &'static [u8] {
    unsafe { core::slice::from_raw_parts((dfu_start() + offset) as *const u8, len) }
}

fn page_blank(page: u32) -> bool {
    dfu_bytes(page * PAGE as u32, PAGE).iter().all(|&b| b == 0xFF)
}

#[repr(align(4))]
struct PageBuf([u8; PAGE]);

// Flash kan bare skrives i MPSL-timeslots mellom radiohendelsene, og hver operasjon venter på
// sin egen luke. Derfor (fra firmware 1.6):
// * DFU-partisjonen slettes på forhånd mens klokka annonserer (`erase_ahead`), ikke under
//   overføringen. En side sletter i ca. 9 luker à 10 ms.
// * Bitene samles i RAM og skrives én hel side (4 KiB) om gangen, i stedet for én luke per bit.
// * FINISH sjekker CRC-en på det som faktisk står i flash.
pub struct Dfu {
    up: FirmwareUpdater<'static, Part, Part>,
    flash: &'static Mutex<NoopRawMutex, Flash>,
    buf: &'static mut PageBuf,
    size: u32,
    next: u32,
    crc: u32,
    active: bool,
    /// Første side `erase_ahead` ikke har sjekket ennå.
    scan: u32,
    /// `mark_booted` lyktes, så den gamle firmwaren i DFU-partisjonen trengs ikke lenger.
    booted: bool,
}

impl Dfu {
    pub fn new(flash: &'static Mutex<NoopRawMutex, Flash>) -> Self {
        static ALIGNED: StaticCell<AlignedBuffer<4>> = StaticCell::new();
        static BUF: StaticCell<PageBuf> = StaticCell::new();
        let aligned = ALIGNED.init(AlignedBuffer([0; 4]));
        let config = FirmwareUpdaterConfig::from_linkerfile(flash, flash);
        Self {
            up: FirmwareUpdater::new(config, &mut aligned.0),
            flash,
            buf: BUF.init(PageBuf([0xFF; PAGE])),
            size: 0,
            next: 0,
            crc: 0xFFFF_FFFF,
            active: false,
            scan: 0,
            booted: false,
        }
    }

    pub fn received(&self) -> u32 {
        self.next
    }

    /// Bekreft at denne firmwaren startet riktig (ellers rulles den tilbake).
    pub async fn mark_booted(&mut self) {
        match self.up.mark_booted().await {
            Ok(()) => self.booted = true,
            Err(e) => defmt::warn!("[dfu] mark_booted feilet: {}", defmt::Debug2Format(&e)),
        }
    }

    /// Sletter DFU-partisjonen side for side, så neste oppdatering slipper å vente på det.
    /// Kalles bare etter `mark_booted` (da trengs ikke den gamle firmwaren for tilbakerulling) og
    /// mens ingen er tilkoblet. Stopper mellom to sider når `stop` settes, og fortsetter der
    /// neste gang.
    pub async fn erase_ahead(&mut self, stop: &AtomicBool) {
        if !self.booted {
            return; // kan trengs for tilbakerulling
        }
        let pages = dfu_len() / PAGE as u32;
        let mut erased = 0;
        while self.scan < pages && !stop.load(Ordering::Relaxed) {
            if !page_blank(self.scan) {
                if let Err(e) = self.erase_page(self.scan).await {
                    defmt::warn!("[dfu] sletting feilet: {}", e);
                    return;
                }
                erased += 1;
            }
            self.scan += 1;
        }
        if erased > 0 {
            defmt::info!("[dfu] slettet {} sider på forhånd", erased);
        }
    }

    async fn erase_page(&mut self, page: u32) -> Result<(), u8> {
        let a = dfu_start() + page * PAGE as u32;
        self.flash.lock().await.erase(a, a + PAGE as u32).await.map_err(|_| dfu::ERR_FLASH)
    }

    /// Skriver bufferen til side `page` (`len` byte, rundet opp til hele ord).
    async fn flush(&mut self, page: u32, len: usize) -> Result<(), u8> {
        if !page_blank(page) {
            // Ikke slettet på forhånd (f.eks. en avbrutt overføring uten frakobling).
            self.erase_page(page).await?;
        }
        let len = len.div_ceil(4) * 4;
        let a = dfu_start() + page * PAGE as u32;
        let r = self.flash.lock().await.write(a, &self.buf.0[..len]).await.map_err(|_| dfu::ERR_FLASH);
        self.buf.0.fill(0xFF);
        r
    }

    pub async fn start(&mut self, size: u32) -> Result<(), u8> {
        if size == 0 || size > dfu_len() {
            return Err(dfu::ERR_SIZE);
        }
        // Siden kan bli skrevet nå, så erase_ahead må sjekke den på nytt neste gang.
        self.scan = 0;
        self.size = size;
        self.next = 0;
        self.crc = 0xFFFF_FFFF;
        self.buf.0.fill(0xFF);
        self.active = true;
        defmt::info!("[dfu] start, {} byte", size);
        Ok(())
    }

    /// Tar imot neste bit. `offset` må være lik antall mottatte byte (sekvensielt).
    pub async fn write(&mut self, offset: u32, data: &[u8]) -> Result<(), u8> {
        if !self.active {
            return Err(dfu::ERR_STATE);
        }
        if offset != self.next || data.len() > dfu::MAX_CHUNK || offset + data.len() as u32 > self.size {
            return Err(dfu::ERR_OFFSET);
        }
        if offset % 4 != 0 {
            return Err(dfu::ERR_OFFSET);
        }
        let mut rest = data;
        while !rest.is_empty() {
            let pos = self.next as usize % PAGE;
            let n = rest.len().min(PAGE - pos);
            self.buf.0[pos..pos + n].copy_from_slice(&rest[..n]);
            self.next += n as u32;
            rest = &rest[n..];
            if self.next as usize % PAGE == 0 {
                let page = self.next / PAGE as u32 - 1;
                if let Err(e) = self.flush(page, PAGE).await {
                    self.active = false;
                    return Err(e);
                }
            }
        }
        self.crc = crc32_update(self.crc, data);
        Ok(())
    }

    /// Skriver siste side, kontrollerer lengde og CRC32 (også av det som står i flash) og merker
    /// oppdateringen. Kalleren starter så på nytt.
    pub async fn finish(&mut self, crc: u32) -> Result<(), u8> {
        if !self.active || self.next != self.size {
            return Err(dfu::ERR_STATE);
        }
        self.active = false;
        if !self.crc != crc {
            defmt::warn!("[dfu] CRC stemmer ikke: {:08x} ≠ {:08x}", !self.crc, crc);
            return Err(dfu::ERR_CRC);
        }
        let tail = self.next as usize % PAGE;
        if tail != 0 {
            self.flush(self.next / PAGE as u32, tail).await?;
        }
        let stored = !crc32_update(0xFFFF_FFFF, dfu_bytes(0, self.size as usize));
        if stored != crc {
            defmt::warn!("[dfu] CRC i flash stemmer ikke: {:08x} ≠ {:08x}", stored, crc);
            return Err(dfu::ERR_FLASH);
        }
        self.up.mark_updated().await.map_err(|_| dfu::ERR_FLASH)?;
        defmt::info!("[dfu] ferdig, starter på nytt for å bytte firmware");
        Ok(())
    }

    pub fn abort(&mut self) {
        self.active = false;
    }

    /// Be bootloaderen starte i USB DFU-modus ved neste oppstart.
    pub async fn request_usb_dfu(&mut self) -> Result<(), u8> {
        self.up.mark_dfu().await.map_err(|_| dfu::ERR_FLASH)
    }
}
