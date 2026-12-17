//! BLE GATT-server.
//!
//! * Current Time Service (0x1805 / 0x2A2B): les/skriv/notify. Nettsida
//!   skriver lokal tid hit ved tilkobling (automatisk på macOS, se
//!   `web/index.html`).
//! * CTS-klient: kobler en telefon til med en vanlig BLE-app (f.eks. nRF Connect eller LightBlue på
//!   iPhone) og har den selv en Current Time Service, ber klokka om sammenkobling (Just Works, uten
//!   bonding) og leser tiden derfra. Hoppes over hvis klienten skriver tiden selv (nettsida).
//! * Nixie-tjeneste (egendefinert): status (inngangsspenning, PD, HV) og
//!   innstillinger. Format i `nixie_core::protocol` og `docs/ble-protokoll.md`.

use core::sync::atomic::{AtomicBool, Ordering};

use embassy_futures::join::join;
use embassy_futures::select::{select, select3, select4, Either3};
use embassy_sync::blocking_mutex::raw::CriticalSectionRawMutex;
use embassy_sync::signal::Signal;
use embassy_time::{Duration, Ticker};
use nixie_core::display::manual_frame;
use nixie_core::protocol::{command, dfu, manual, name, Settings, SETTINGS_LEN, STATUS_LEN};
use nixie_core::time::{adjust_reason, from_cts, to_cts, CTS_LEN};
use trouble_host::prelude::*;
use bt_hci::cmd::le::{LeConnUpdate, LeReadLocalSupportedFeatures, LeSetDataLength, LeSetPhy};
use bt_hci::controller::{ControllerCmdAsync, ControllerCmdSync};

use crate::{dfu::Dfu, state};

/// GATT → lenkeoppgaven: en firmwareoppdatering starter, be om kort tilkoblingsintervall.
static FAST_LINK: Signal<CriticalSectionRawMutex, ()> = Signal::new();

/// Hva som skal skje etter at svaret på en skriving er sendt.
enum After {
    Nothing,
    Notify([u8; 6]),
    NotifyThenReset([u8; 6]),
    Reset,
}

const CONNECTIONS_MAX: usize = 1;
const L2CAP_CHANNELS_MAX: usize = 2; // signal + att

static NAME: static_cell::StaticCell<[u8; name::ADV_MAX]> = static_cell::StaticCell::new();

/// BLE-navnet: `Nixie <navn>` med navnet fra appen, ellers `Nixie-XXXX` (de to siste bytene av
/// adressen), så flere klokker kan skilles fra hverandre. Nettsida filtrerer på prefikset `Nixie`.
fn device_name(a: &[u8; 6]) -> &'static str {
    let (n, len) = state::get(&state::NAME);
    let buf = NAME.init([0; name::ADV_MAX]);
    let l = name::advertised(&n[..len], a, buf);
    core::str::from_utf8(&buf[..l]).unwrap_or("Nixie")
}

/// Klienten har skrevet tiden selv på denne tilkoblingen, så CTS-klienten trengs ikke.
static TIME_WRITTEN: AtomicBool = AtomicBool::new(false);

#[gatt_server]
struct Server {
    cts: CurrentTimeService,
    nixie: NixieService,
}

#[gatt_service(uuid = service::CURRENT_TIME)]
struct CurrentTimeService {
    #[characteristic(uuid = characteristic::CURRENT_TIME, read, write, notify)]
    current_time: [u8; CTS_LEN],
}

// UUID-ene må være like `nixie_core::protocol::uuid` (sjekkes i `uuid_check`).
#[gatt_service(uuid = "8f1e0001-5a2b-4c3d-9e4f-6a7b8c9d0e1f")]
struct NixieService {
    #[characteristic(uuid = "8f1e0002-5a2b-4c3d-9e4f-6a7b8c9d0e1f", read, notify)]
    status: [u8; STATUS_LEN],
    #[characteristic(uuid = "8f1e0003-5a2b-4c3d-9e4f-6a7b8c9d0e1f", read, write)]
    settings: [u8; SETTINGS_LEN],
    #[characteristic(uuid = "8f1e0004-5a2b-4c3d-9e4f-6a7b8c9d0e1f", write)]
    control: [u8; 1],
    #[characteristic(uuid = "8f1e0005-5a2b-4c3d-9e4f-6a7b8c9d0e1f", write, notify)]
    dfu_ctrl: [u8; 8],
    #[characteristic(uuid = "8f1e0006-5a2b-4c3d-9e4f-6a7b8c9d0e1f", write, write_without_response, value = [0u8; 4 + dfu::MAX_CHUNK])]
    dfu_data: [u8; 4 + dfu::MAX_CHUNK],
    /// Manuell styring av rørene (se `protocol::manual`)
    #[characteristic(uuid = "8f1e0007-5a2b-4c3d-9e4f-6a7b8c9d0e1f", write)]
    display: [u8; manual::LEN],
    /// Navnet på klokka (se `protocol::name`). Skriving lagrer det og starter klokka på nytt.
    #[characteristic(uuid = "8f1e0008-5a2b-4c3d-9e4f-6a7b8c9d0e1f", read, write)]
    name: [u8; name::MAX_LEN],
}

#[allow(dead_code)]
const fn uuid_check() {
    use nixie_core::protocol::uuid;
    assert!(
        uuid::NIXIE_SERVICE.len() == 36
            && uuid::STATUS.len() == 36
            && uuid::SETTINGS.len() == 36
            && uuid::DISPLAY.len() == 36
            && uuid::CONTROL.len() == 36
            && uuid::DFU_CTRL.len() == 36
            && uuid::DFU_DATA.len() == 36
            && uuid::NAME.len() == 36
    );
}

/// Kjører BLE-stakken for alltid.
pub async fn run<C>(controller: C, address: [u8; 6], dfu: &mut Dfu)
where
    C: Controller
        + ControllerCmdSync<LeSetDataLength>
        + ControllerCmdSync<LeReadLocalSupportedFeatures>
        + ControllerCmdAsync<LeSetPhy>
        + ControllerCmdAsync<LeConnUpdate>,
{
    let name = device_name(&address);
    let address = Address::random(address);
    defmt::info!("BLE-adresse: {:?}, navn {}", address, name);

    let mut resources: HostResources<DefaultPacketPool, CONNECTIONS_MAX, L2CAP_CHANNELS_MAX> = HostResources::new();
    let stack = trouble_host::new(controller, &mut resources).set_random_address(address).build();
    let mut runner = stack.runner();
    let mut peripheral = stack.peripheral();

    let server = Server::new_with_config(GapConfig::Peripheral(PeripheralConfig {
        name,
        appearance: &appearance::CLOCK,
    }))
    .unwrap();

    // Vi kom hit: bekreft overfor bootloaderen at denne firmwaren virker.
    dfu.mark_booted().await;

    let _ = select(
        async {
            loop {
                if let Err(e) = runner.run().await {
                    defmt::error!("[ble] runner-feil: {:?}", defmt::Debug2Format(&e));
                }
            }
        },
        async {
            loop {
                // Mens klokka venter på tilkobling, slettes DFU-partisjonen på forhånd (bare
                // første gang etter en oppdatering er det noe å slette). Sletting pågår høyst én
                // side (ca. 0,1 s) etter at noen kobler til.
                let stop = AtomicBool::new(false);
                let (res, ()) = join(
                    async {
                        let r = advertise(&mut peripheral, &server, name).await;
                        stop.store(true, Ordering::Relaxed);
                        r
                    },
                    dfu.erase_ahead(&stop),
                )
                .await;
                match res {
                    Ok(conn) => {
                        refresh_values(&server);
                        TIME_WRITTEN.store(false, Ordering::Relaxed);
                        let _ = conn.raw().set_bondable(false);
                        FAST_LINK.reset();
                        let _ = select4(
                            gatt_events(&server, &conn, &mut *dfu),
                            notify_task(&server, &conn),
                            cts_client(&stack, conn.raw()),
                            link_task(&stack, conn.raw()),
                        )
                        .await;
                    }
                    Err(e) => defmt::error!("[adv] feil: {:?}", defmt::Debug2Format(&e)),
                }
            }
        },
    )
    .await;
}

/// Skriver gjeldende verdier inn i GATT-tabellen før klienten leser.
fn refresh_values(server: &Server<'_>) {
    let _ = server.set(&server.nixie.status, &state::get(&state::STATUS).encode());
    let _ = server.set(&server.nixie.settings, &state::get(&state::SETTINGS).encode());
    let _ = server.set(&server.nixie.name, &state::get(&state::NAME).0);
    if let Some(now) = state::get(&state::NOW) {
        let _ = server.set(&server.cts.current_time, &to_cts(&now, 0));
    }
}

async fn advertise<'v, 's, C: Controller>(
    peripheral: &mut Peripheral<'v, C, DefaultPacketPool>,
    server: &'s Server<'v>,
    name: &str,
) -> Result<GattConnection<'v, 's, DefaultPacketPool>, BleHostError<C::Error>> {
    let mut adv = [0; 31];
    let len = AdStructure::encode_slice(
        &[
            AdStructure::Flags(LE_GENERAL_DISCOVERABLE | BR_EDR_NOT_SUPPORTED),
            // Current Time Service 0x1805
            AdStructure::IncompleteServiceUuids16(&[[0x05, 0x18]]),
            AdStructure::CompleteLocalName(name.as_bytes()),
        ],
        &mut adv[..],
    )?;
    let advertiser = peripheral
        .advertise(
            &Default::default(),
            Advertisement::ConnectableScannableUndirected { adv_data: &adv[..len], scan_data: &[] },
        )
        .await?;
    defmt::info!("[adv] annonserer");
    let conn = advertiser.accept().await?.with_attribute_server(server)?;
    defmt::info!("[adv] tilkoblet");
    Ok(conn)
}

async fn gatt_events<P: PacketPool>(server: &Server<'_>, conn: &GattConnection<'_, '_, P>, fw: &mut Dfu) {
    let cts = server.cts.current_time;
    let status = server.nixie.status;
    let settings = server.nixie.settings;
    let control = server.nixie.control;
    let dfu_ctrl = server.nixie.dfu_ctrl;
    let dfu_data = server.nixie.dfu_data;
    let display = server.nixie.display;
    let name_ch = server.nixie.name;
    // Sendt feilkvittering for skriving uten svar; senere biter ignoreres til offset stemmer igjen.
    let mut dfu_nak = false;
    loop {
        let mut after = After::Nothing;
        match conn.next().await {
            GattConnectionEvent::Disconnected { reason } => {
                defmt::info!("[gatt] frakoblet: {:?}", reason);
                // Manuell styring gjelder bare mens appen er tilkoblet.
                state::set(&state::MANUAL, None);
                return;
            }
            GattConnectionEvent::Gatt { event } => {
                let reply = match event {
                    GattEvent::Read(ev) => {
                        defmt::debug!("[gatt] les handle {}", ev.handle());
                        // Ferske verdier skrives inn i tabellen, og serveren svarer med dem.
                        // (ReadEvent::accept_unprocessed i trouble-host 0.8.0 svarer alltid med 0 byte.)
                        if ev.handle() == cts.handle {
                            let v = state::get(&state::NOW).map_or([0u8; CTS_LEN], |now| to_cts(&now, 0));
                            let _ = server.set(&cts, &v);
                        } else if ev.handle() == status.handle {
                            let _ = server.set(&status, &state::get(&state::STATUS).encode());
                        } else if ev.handle() == settings.handle {
                            let _ = server.set(&settings, &state::get(&state::SETTINGS).encode());
                        } else if ev.handle() == name_ch.handle {
                            let _ = server.set(&name_ch, &state::get(&state::NAME).0);
                        }
                        ev.accept()
                    }
                    GattEvent::Write(ev) => {
                        defmt::debug!("[gatt] skriv handle {}", ev.handle());
                        if ev.handle() == cts.handle {
                            match ev.with_data(|off, d| if off == 0 { from_cts(d) } else { None }) {
                                Some(dt) => {
                                    defmt::info!("[gatt] ny tid: {}", dt);
                                    TIME_WRITTEN.store(true, Ordering::Relaxed);
                                    state::SET_TIME.signal(dt);
                                    ev.accept()
                                }
                                None => ev.reject(AttErrorCode::VALUE_NOT_ALLOWED),
                            }
                        } else if ev.handle() == control.handle {
                            match ev.with_data(|off, d| (off == 0).then(|| d.first().copied()).flatten()) {
                                Some(command::ENTER_USB_DFU) => match fw.request_usb_dfu().await {
                                    Ok(()) => {
                                        defmt::warn!("[gatt] starter bootloaderen i USB DFU-modus");
                                        after = After::Reset;
                                        ev.accept()
                                    }
                                    Err(_) => ev.reject(AttErrorCode::UNLIKELY_ERROR),
                                },
                                Some(command::ACP_START) => {
                                    defmt::info!("[gatt] start ACP-runde");
                                    state::ACP_REQUEST.signal(true);
                                    ev.accept()
                                }
                                Some(command::ACP_STOP) => {
                                    defmt::info!("[gatt] stopp ACP-runde");
                                    state::ACP_REQUEST.signal(false);
                                    ev.accept()
                                }
                                Some(command::SHOW_DATE) => {
                                    state::DATE_REQUEST.signal(());
                                    ev.accept()
                                }
                                Some(command::SHOW_PI) => {
                                    defmt::info!("[gatt] π");
                                    state::PI_REQUEST.signal(());
                                    ev.accept()
                                }
                                _ => ev.reject(AttErrorCode::VALUE_NOT_ALLOWED),
                            }
                        } else if ev.handle() == dfu_data.handle {
                            // Skriving uten svar (firmware 1.5+, nettsida sender flere biter om gangen)
                            // kvitteres med notify på DFU_CTRL. Skriving med svar bruker ATT-svaret.
                            let no_rsp = matches!(ev.payload().incoming(), trouble_host::att::AttClient::Command(_));
                            let mut buf = [0u8; 4 + dfu::MAX_CHUNK];
                            let n = ev.with_data(|off, d| {
                                if off != 0 || d.len() < 5 || d.len() > buf.len() {
                                    return 0;
                                }
                                buf[..d.len()].copy_from_slice(d);
                                d.len()
                            });
                            let offset = u32::from_le_bytes([buf[0], buf[1], buf[2], buf[3]]);
                            let res = if n == 0 {
                                Err(dfu::ERR_SIZE)
                            } else if no_rsp && dfu_nak && offset != fw.received() {
                                Err(dfu::ERR_OFFSET) // allerede meldt; vent på at klienten spoler tilbake
                            } else {
                                fw.write(offset, &buf[4..n]).await
                            };
                            if no_rsp {
                                let rx = fw.received().to_le_bytes();
                                match res {
                                    Ok(()) => {
                                        dfu_nak = false;
                                        after = After::Notify([dfu::DATA, dfu::OK, rx[0], rx[1], rx[2], rx[3]]);
                                    }
                                    Err(e) if !dfu_nak => {
                                        dfu_nak = true;
                                        defmt::warn!("[dfu] bit på {} avvist ({}), venter på {}", offset, e, fw.received());
                                        after = After::Notify([dfu::DATA, e, rx[0], rx[1], rx[2], rx[3]]);
                                    }
                                    Err(_) => {}
                                }
                                ev.accept_unprocessed()
                            } else {
                                match res {
                                    Ok(()) => ev.accept_unprocessed(),
                                    // Feil rapporteres som ATT-feil, så nettsida stopper med en gang.
                                    Err(dfu::ERR_SIZE) => ev.reject(AttErrorCode::INVALID_ATTRIBUTE_VALUE_LENGTH),
                                    Err(_) => ev.reject(AttErrorCode::VALUE_NOT_ALLOWED),
                                }
                            }
                        } else if ev.handle() == dfu_ctrl.handle {
                            let mut cmd = [0u8; 5];
                            let n = ev.with_data(|off, d| {
                                let n = d.len().min(5);
                                if off == 0 {
                                    cmd[..n].copy_from_slice(&d[..n]);
                                }
                                if off == 0 { n } else { 0 }
                            });
                            let arg = u32::from_le_bytes([cmd[1], cmd[2], cmd[3], cmd[4]]);
                            let res = match (cmd[0], n) {
                                (dfu::START, 5) => {
                                    dfu_nak = false;
                                    FAST_LINK.signal(());
                                    fw.start(arg).await
                                }
                                (dfu::FINISH, 5) => fw.finish(arg).await,
                                (dfu::ABORT, _) => {
                                    fw.abort();
                                    Ok(())
                                }
                                _ => Err(dfu::ERR_STATE),
                            };
                            let rx = fw.received().to_le_bytes();
                            let status = match res {
                                Ok(()) => dfu::OK,
                                Err(e) => e,
                            };
                            let resp = [cmd[0], status, rx[0], rx[1], rx[2], rx[3]];
                            after = if cmd[0] == dfu::FINISH && status == dfu::OK {
                                After::NotifyThenReset(resp)
                            } else {
                                After::Notify(resp)
                            };
                            ev.accept_unprocessed()
                        } else if ev.handle() == display.handle {
                            match ev.with_data(|off, d| if off == 0 { manual_frame(d) } else { None }) {
                                Some(f) => {
                                    defmt::info!("[gatt] manuell visning: {}", f);
                                    state::set(&state::MANUAL, f);
                                    ev.accept()
                                }
                                None => ev.reject(AttErrorCode::VALUE_NOT_ALLOWED),
                            }
                        } else if ev.handle() == name_ch.handle {
                            match ev.with_data(|off, d| if off == 0 { name::parse(d) } else { None }) {
                                Some((n, len)) => {
                                    defmt::info!("[gatt] nytt navn: {=[u8]:a}", &n[..len]);
                                    state::set(&state::NAME, (n, len));
                                    state::NEW_NAME.signal((n, len));
                                    ev.accept()
                                }
                                None => ev.reject(AttErrorCode::VALUE_NOT_ALLOWED),
                            }
                        } else if ev.handle() == settings.handle {
                            match ev.with_data(|off, d| if off == 0 { Settings::decode(d) } else { None }) {
                                Some(s) => {
                                    defmt::info!("[gatt] nye innstillinger: {}", s);
                                    state::NEW_SETTINGS.signal(s);
                                    ev.accept()
                                }
                                None => ev.reject(AttErrorCode::VALUE_NOT_ALLOWED),
                            }
                        } else {
                            ev.accept()
                        }
                    }
                    other => other.accept(),
                };
                match reply {
                    Ok(r) => r.send().await,
                    Err(e) => defmt::warn!("[gatt] svarfeil: {:?}", e),
                }
                match after {
                    After::Nothing => {}
                    After::Notify(resp) | After::NotifyThenReset(resp) => {
                        let mut v = [0u8; 8];
                        v[..6].copy_from_slice(&resp);
                        let _ = dfu_ctrl.notify(conn, &v, false).await;
                    }
                    After::Reset => {}
                }
                if matches!(after, After::Reset | After::NotifyThenReset(_)) {
                    // La svaret nå fram før omstart. Bootloaderen tar over.
                    embassy_time::Timer::after_millis(300).await;
                    cortex_m::peripheral::SCB::sys_reset();
                }
            }
            _ => {}
        }
    }
}

/// Henter tiden fra telefonens Current Time Service (iPhone har en). Venter først litt, slik at
/// nettsida rekker å skrive tiden selv. Leses den ikke uten kryptering, ber klokka om
/// sammenkobling (iPhonen viser «Koble til?») og prøver igjen. Returnerer aldri, så tilkoblingen
/// styres av `gatt_events`.
async fn cts_client<C: Controller, P: PacketPool>(stack: &Stack<'_, C, P>, conn: &Connection<'_, P>) {
    embassy_time::Timer::after_secs(3).await;
    if !TIME_WRITTEN.load(Ordering::Relaxed) {
        match GattClient::<C, P, 4>::new(stack, conn).await {
            Ok(client) => {
                let _ = select(client.task(), async {
                    match read_peer_time(&client, conn).await {
                        Some(dt) if !TIME_WRITTEN.load(Ordering::Relaxed) => {
                            defmt::info!("[cts] tid fra telefonen: {}", dt);
                            state::SET_TIME.signal(dt);
                        }
                        Some(_) => {}
                        None => defmt::info!("[cts] telefonen har ingen lesbar Current Time Service"),
                    }
                })
                .await;
            }
            Err(e) => defmt::warn!("[cts] klient: {:?}", defmt::Debug2Format(&e)),
        }
    }
    core::future::pending::<()>().await
}

/// Raskere lenke: lange radiopakker og 2M PHY med en gang, og kort tilkoblingsintervall
/// (7,5–15 ms) når en firmwareoppdatering starter. Telefonen bestemmer til slutt selv.
async fn link_task<C, P: PacketPool>(stack: &Stack<'_, C, P>, conn: &Connection<'_, P>)
where
    C: Controller
        + ControllerCmdSync<LeSetDataLength>
        + ControllerCmdSync<LeReadLocalSupportedFeatures>
        + ControllerCmdAsync<LeSetPhy>
        + ControllerCmdAsync<LeConnUpdate>,
{
    if let Err(e) = conn.update_data_length(stack, 251, 2120).await {
        defmt::warn!("[link] datalengde: {:?}", defmt::Debug2Format(&e));
    }
    if let Err(e) = conn.set_phy(stack, PhyKind::Le2M).await {
        defmt::warn!("[link] 2M PHY: {:?}", defmt::Debug2Format(&e));
    }
    loop {
        FAST_LINK.wait().await;
        let params = RequestedConnParams {
            min_connection_interval: Duration::from_micros(7_500),
            max_connection_interval: Duration::from_millis(15),
            max_latency: 0,
            min_event_length: Duration::from_micros(0),
            max_event_length: Duration::from_micros(0),
            supervision_timeout: Duration::from_secs(4),
        };
        match conn.update_connection_params(stack, &params).await {
            Ok(()) => defmt::info!("[link] ba om kort tilkoblingsintervall"),
            Err(e) => defmt::warn!("[link] tilkoblingsintervall: {:?}", defmt::Debug2Format(&e)),
        }
    }
}

async fn read_peer_time<C: Controller, P: PacketPool>(
    client: &GattClient<'_, C, P, 4>,
    conn: &Connection<'_, P>,
) -> Option<nixie_core::time::DateTime> {
    let services = client.services_by_uuid(&Uuid::new_short(service::CURRENT_TIME.into())).await.ok()?;
    let svc = services.first()?;
    let ch: Characteristic<[u8; CTS_LEN]> =
        client.characteristic_by_uuid(svc, &Uuid::new_short(characteristic::CURRENT_TIME.into())).await.ok()?;
    let mut buf = [0u8; CTS_LEN];
    if client.read_characteristic(&ch, &mut buf).await.is_err() {
        // iPhonen krever kryptering: be om sammenkobling og vent på den (brukeren må trykke).
        defmt::info!("[cts] ber om sammenkobling");
        conn.request_security().ok()?;
        let mut tries = 0;
        while matches!(conn.security_level(), Ok(SecurityLevel::NoEncryption)) {
            tries += 1;
            if tries > 150 {
                return None; // 30 s
            }
            embassy_time::Timer::after_millis(200).await;
        }
        client.read_characteristic(&ch, &mut buf).await.ok()?;
    }
    from_cts(&buf)
}

/// Sender status-notify ved endring, og CTS-notify hvert minutt.
async fn notify_task<P: PacketPool>(server: &Server<'_>, conn: &GattConnection<'_, '_, P>) {
    let mut minute = Ticker::every(Duration::from_secs(60));
    let mut last_settings = state::get(&state::SETTINGS);
    loop {
        match select3(state::STATUS_CHANGED.wait(), minute.next(), embassy_time::Timer::after_secs(1)).await {
            Either3::First(()) => {
                let st = state::get(&state::STATUS).encode();
                if server.nixie.status.notify(conn, &st, false).await.is_err() {
                    return;
                }
            }
            Either3::Second(()) => {
                if let Some(now) = state::get(&state::NOW) {
                    if server.cts.current_time.notify(conn, &to_cts(&now, adjust_reason::EXTERNAL_REFERENCE), false).await.is_err() {
                        return;
                    }
                }
            }
            Either3::Third(()) => {
                // Hold lese-verdien for innstillinger synkron (f.eks. etter innlasting fra EEPROM).
                let s = state::get(&state::SETTINGS);
                if s != last_settings {
                    let _ = server.set(&server.nixie.settings, &s.encode());
                    last_settings = s;
                }
            }
        }
    }
}
