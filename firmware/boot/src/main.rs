//! Bootloader for nixie-klokka (embassy-boot + USB DFU).
//!
//! * A/B-oppdatering med tilbakerulling: ny firmware ligger i DFU-partisjonen
//!   og byttes inn ved oppstart. Hvis den nye firmwaren ikke kaller
//!   `mark_booted()` (f.eks. fordi den henger og watchdogen slår til), rulles
//!   den tilbake ved neste oppstart.
//! * USB DFU (dfu-util) over USB-C. Bootloaderen går i DFU-modus når:
//!   - appen har bedt om det (tilstand `DfuDetach`, «USB-oppdatering» på nettsida),
//!   - reset-knappen (SW1) trykkes to ganger innen 0,5 s, eller
//!   - det ikke finnes noen gyldig app.
//! * Watchdog (5 s) startes rett før appen kjøres. Appen må mate den.
//!
//! Partisjoner: se memory.x (må være lik firmware/memory-boot.x).

#![no_std]
#![no_main]

use core::cell::RefCell;
use core::mem::MaybeUninit;

use cortex_m_rt::{entry, exception};
use embassy_boot::{AlignedBuffer, BlockingFirmwareUpdater, BootLoader, BootLoaderConfig, FirmwareUpdaterConfig, State};
use embassy_nrf::nvmc::{Nvmc, PAGE_SIZE};
use embassy_nrf::usb::vbus_detect::HardwareVbusDetect;
use embassy_nrf::usb::Driver;
use embassy_nrf::wdt::{self, HaltConfig, SleepConfig, Watchdog};
use embassy_nrf::{bind_interrupts, pac, peripherals, usb};
use embassy_sync::blocking_mutex::raw::NoopRawMutex;
use embassy_sync::blocking_mutex::Mutex;
use embassy_usb::Builder;
use embassy_usb_dfu::consts::DfuAttributes;
use embassy_usb_dfu::{new_state, usb_dfu, Reset};

bind_interrupts!(struct Irqs {
    USBD => usb::InterruptHandler<peripherals::USBD>;
    CLOCK_POWER => usb::vbus_detect::InterruptHandler;
});

/// pid.codes test-VID/PID – kun til eget bruk (samme som tidligere UF2-oppsett).
const USB_VID: u16 = 0x1209;
const USB_PID: u16 = 0x0001;

/// Dobbelttrykk på reset: magisk verdi i RAM som overlever en pin-reset.
const DBL_RESET_MAGIC: u32 = 0x4E49_5845; // «NIXE»
#[unsafe(link_section = ".uninit.DBL_RESET")]
static mut DBL_RESET: MaybeUninit<u32> = MaybeUninit::uninit();

extern "C" {
    static __bootloader_active_start: u32;
}

struct ResetImmediate;

impl Reset for ResetImmediate {
    fn sys_reset(&self) {
        cortex_m::peripheral::SCB::sys_reset()
    }
}

/// Sant hvis reset-knappen ble trykket to ganger innen ca. 0,5 s.
fn double_reset() -> bool {
    let reas = pac::POWER.resetreas().read();
    let pin_reset = reas.resetpin();
    pac::POWER.resetreas().write_value(reas); // nullstill (skriv 1 for å slette)
    let p = core::ptr::addr_of_mut!(DBL_RESET) as *mut u32;
    unsafe {
        if pin_reset && p.read_volatile() == DBL_RESET_MAGIC {
            p.write_volatile(0);
            return true;
        }
        p.write_volatile(DBL_RESET_MAGIC);
        cortex_m::asm::delay(64_000_000 / 2); // 0,5 s ved 64 MHz
        p.write_volatile(0);
    }
    false
}

fn app_valid(start: u32) -> bool {
    // Første ord er stakkpekeren: må peke inn i RAM.
    let sp = unsafe { (start as *const u32).read_volatile() };
    (0x2000_0000..=0x2004_0000).contains(&sp)
}

#[entry]
fn main() -> ! {
    let p = embassy_nrf::init(Default::default());

    let flash = Mutex::<NoopRawMutex, _>::new(RefCell::new(Nvmc::new(p.NVMC)));
    let config = BootLoaderConfig::from_linkerfile_blocking(&flash, &flash, &flash);
    let active_start = unsafe { &__bootloader_active_start as *const u32 as u32 };

    let mut buf = AlignedBuffer([0u8; PAGE_SIZE]);
    let mut boot = BootLoader::new(config);
    let state = boot.prepare_boot(buf.as_mut()).unwrap_or(State::Boot);

    let dfu = state == State::DfuDetach || double_reset() || !app_valid(active_start);
    if dfu {
        run_usb_dfu(p.USBD, &flash);
    }

    // Watchdog for appen: henger den før mark_booted(), rulles den tilbake.
    let mut wdt_config = wdt::Config::default();
    wdt_config.timeout_ticks = 32768 * 5;
    wdt_config.action_during_sleep = SleepConfig::Run;
    wdt_config.action_during_debug_halt = HaltConfig::Pause;
    if let Ok((_wdt, [_handle])) = Watchdog::try_new(p.WDT, wdt_config) {
        core::mem::forget(_handle);
    }

    unsafe {
        let mut cp = cortex_m::Peripherals::steal();
        cp.SCB.invalidate_icache();
        cp.SCB.vtor.write(active_start);
        cortex_m::asm::bootload(active_start as *const u32)
    }
}

/// USB DFU: dfu-util skriver ny firmware til DFU-partisjonen; etter siste blokk
/// merkes den som oppdatert og enheten starter på nytt (bytte skjer da).
fn run_usb_dfu(usbd: embassy_nrf::Peri<'static, peripherals::USBD>, flash: &Mutex<NoopRawMutex, RefCell<Nvmc<'_>>>) -> ! {
    let driver = Driver::new(usbd, Irqs, HardwareVbusDetect::new(Irqs));
    let mut config = embassy_usb::Config::new(USB_VID, USB_PID);
    config.manufacturer = Some("dagare");
    config.product = Some("Nixie-klokke DFU");
    config.serial_number = Some("nixie-boot");

    let fw_config = FirmwareUpdaterConfig::from_linkerfile_blocking(flash, flash);
    let mut aligned = AlignedBuffer([0u8; 4]);
    let updater = BlockingFirmwareUpdater::new(fw_config, &mut aligned.0[..]);

    let mut config_descriptor = [0; 256];
    let mut bos_descriptor = [0; 256];
    let mut control_buf = [0; 4096];
    let mut state = new_state::<_, _, _, 4096>(updater, DfuAttributes::CAN_DOWNLOAD, ResetImmediate);

    let mut builder = Builder::new(driver, config, &mut config_descriptor, &mut bos_descriptor, &mut [], &mut control_buf);
    usb_dfu(&mut builder, &mut state, |_| {});
    let mut dev = builder.build();
    embassy_futures::block_on(dev.run())
}

#[unsafe(no_mangle)]
#[cfg_attr(target_os = "none", unsafe(link_section = ".HardFault.user"))]
unsafe extern "C" fn HardFault() {
    cortex_m::peripheral::SCB::sys_reset();
}

#[exception]
unsafe fn DefaultHandler(_: i16) -> ! {
    cortex_m::peripheral::SCB::sys_reset();
}

#[panic_handler]
fn panic(_info: &core::panic::PanicInfo) -> ! {
    cortex_m::peripheral::SCB::sys_reset();
}
