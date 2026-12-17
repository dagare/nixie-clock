//! Wi-Fi: the clock's own network (for setup, with a captive portal so the phone opens the page
//! by itself) and the home network (for NTP and for reaching the clock at http://nixie.local).

use std::net::{Ipv4Addr, UdpSocket};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use esp_idf_svc::eventloop::EspSystemEventLoop;
use esp_idf_svc::hal::modem::Modem;
use esp_idf_svc::mdns::EspMdns;
use esp_idf_svc::nvs::EspDefaultNvsPartition;
use esp_idf_svc::sntp::{EspSntp, SntpConf};
use esp_idf_svc::wifi::{
    AccessPointConfiguration, AuthMethod, BlockingWifi, ClientConfiguration, Configuration, EspWifi,
};
use serde::Serialize;

use crate::App;

pub type Wifi = Arc<Mutex<BlockingWifi<EspWifi<'static>>>>;

/// After this long without the home network, the clock's own network comes on.
const FALLBACK_AFTER: Duration = Duration::from_secs(60);
const RETRY_EVERY: Duration = Duration::from_secs(15);

#[derive(Clone, Debug, Default, Serialize)]
pub struct Status {
    pub sta_connected: bool,
    pub sta_ip: Option<Ipv4Addr>,
    pub rssi: Option<i8>,
    pub ap_on: bool,
    pub ap_ssid: String,
    pub ap_ip: Option<Ipv4Addr>,
    /// UTC seconds of the last NTP sync.
    pub ntp_last: Option<i64>,
    pub rtc_ok: bool,
    pub temp: Option<f32>,
    /// Measured 170 V rail in 0.1 V (divider on XIAO D0), 0 = not measured yet.
    pub hv_dv: u16,
    /// Measured 12 V input in mV (divider on XIAO D1), 0 = not connected.
    pub vin_mv: u16,
}

pub fn new_wifi(modem: Modem<'static>, sysloop: EspSystemEventLoop, nvs: EspDefaultNvsPartition) -> anyhow::Result<Wifi> {
    let esp = EspWifi::new(modem, sysloop.clone(), Some(nvs))?;
    offer_own_dns(esp_idf_svc::handle::RawHandle::handle(esp.ap_netif()));
    let wifi = BlockingWifi::wrap(esp, sysloop)?;
    Ok(Arc::new(Mutex::new(wifi)))
}

/// The clock's own network hands out the clock itself as DNS server (ESP-IDF's default is
/// 8.8.8.8, which a phone on this network cannot reach), so every name lands on the clock and the
/// phone shows its captive-portal sign-in page.
fn offer_own_dns(netif: *mut esp_idf_svc::sys::esp_netif_t) {
    use esp_idf_svc::sys::*;
    unsafe {
        esp_netif_dhcps_stop(netif);
        let mut dns: esp_netif_dns_info_t = core::mem::zeroed();
        dns.ip.u_addr.ip4.addr = u32::from_le_bytes([192, 168, 71, 1]);
        dns.ip.type_ = ESP_IPADDR_TYPE_V4 as _;
        esp_netif_set_dns_info(netif, esp_netif_dns_type_t_ESP_NETIF_DNS_MAIN, &mut dns);
        let mut offer: u8 = 1; // OFFER_DNS
        esp_netif_dhcps_option(
            netif,
            esp_netif_dhcp_option_mode_t_ESP_NETIF_OP_SET,
            esp_netif_dhcp_option_id_t_ESP_NETIF_DOMAIN_NAME_SERVER,
            &mut offer as *mut u8 as *mut _,
            1,
        );
        esp_netif_dhcps_start(netif);
    }
}

/// "Nixie-" and the last two bytes of the chip's access-point MAC (from eFuse, so it is known
/// before the Wi-Fi starts).
pub fn ap_ssid() -> String {
    let mut mac = [0u8; 6];
    unsafe { esp_idf_svc::sys::esp_read_mac(mac.as_mut_ptr(), esp_idf_svc::sys::esp_mac_type_t_ESP_MAC_WIFI_SOFTAP) };
    format!("Nixie-{:02X}{:02X}", mac[4], mac[5])
}

#[derive(Clone, PartialEq, Eq)]
struct Applied {
    ap_on: bool,
    ssid: String,
    pass: String,
    ap_pass: String,
}

fn configuration(a: &Applied, ap_ssid: &str) -> Configuration {
    let client = ClientConfiguration {
        ssid: a.ssid.as_str().try_into().unwrap_or_default(),
        password: a.pass.as_str().try_into().unwrap_or_default(),
        auth_method: if a.pass.is_empty() { AuthMethod::None } else { AuthMethod::WPA2Personal },
        ..Default::default()
    };
    if a.ap_on {
        let ap = AccessPointConfiguration {
            ssid: ap_ssid.try_into().unwrap_or_default(),
            password: a.ap_pass.as_str().try_into().unwrap_or_default(),
            auth_method: if a.ap_pass.is_empty() { AuthMethod::None } else { AuthMethod::WPA2Personal },
            channel: 6,
            max_connections: 4,
            ..Default::default()
        };
        // Mixed even without a home network, so that scanning works.
        Configuration::Mixed(client, ap)
    } else {
        Configuration::Client(client)
    }
}

/// Runs forever on the calling thread: keeps the Wi-Fi in the wanted state, NTP and the RTC.
pub fn run(app: Arc<Mutex<App>>, wifi: Wifi) -> anyhow::Result<()> {
    let ap_ssid = ap_ssid();
    app.lock().unwrap().status.ap_ssid = ap_ssid.clone();

    let mut mdns = EspMdns::take()?;
    let mut host = String::new();
    let mut sntp: Option<(String, EspSntp<'static>)> = None;
    let synced = Arc::new(Mutex::new(false));

    let mut applied: Option<Applied> = None;
    let mut last_up = Instant::now();
    let mut last_try = Instant::now() - RETRY_EVERY;
    let mut last_rtc_write: Option<Instant> = None;

    loop {
        let (s, setup) = {
            let a = app.lock().unwrap();
            (a.settings.clone(), a.setup_until.map(|t| t > Instant::now()).unwrap_or(false))
        };
        let has_home = !s.wifi_ssid.is_empty();

        let connected = {
            let w = wifi.lock().unwrap();
            w.is_connected().unwrap_or(false)
                && w.wifi().sta_netif().get_ip_info().map(|i| !i.ip.is_unspecified()).unwrap_or(false)
        };
        if connected {
            last_up = Instant::now();
        }
        let ap_on = !has_home || s.ap_always || setup || last_up.elapsed() > FALLBACK_AFTER;
        let want = Applied { ap_on, ssid: s.wifi_ssid.clone(), pass: s.wifi_pass.clone(), ap_pass: s.ap_pass.clone() };

        if applied.as_ref() != Some(&want) {
            log::info!("wifi: own network {}, home network '{}'", if ap_on { "on" } else { "off" }, want.ssid);
            let mut w = wifi.lock().unwrap();
            let home_changed = applied.as_ref().map(|a| a.ssid != want.ssid || a.pass != want.pass).unwrap_or(true);
            if home_changed && w.is_started().unwrap_or(false) {
                let _ = w.wifi_mut().disconnect();
            }
            w.set_configuration(&configuration(&want, &ap_ssid))?;
            if !w.is_started().unwrap_or(false) {
                w.wifi_mut().start()?;
            }
            if home_changed {
                last_try = Instant::now() - RETRY_EVERY;
                last_up = Instant::now();
            }
            applied = Some(want);
        }

        if has_home && !connected && last_try.elapsed() >= RETRY_EVERY {
            last_try = Instant::now();
            let mut w = wifi.lock().unwrap();
            let _ = w.wifi_mut().disconnect();
            if let Err(e) = w.wifi_mut().connect() {
                log::warn!("wifi: connect failed: {e}");
            }
        }

        if host != s.hostname {
            host = s.hostname.clone();
            mdns.set_hostname(&host)?;
            mdns.set_instance_name("Nixie clock")?;
            let _ = mdns.remove_service("_http", "_tcp");
            mdns.add_service(Some("Nixie clock"), "_http", "_tcp", 80, &[("path", "/")])?;
            log::info!("mdns: http://{host}.local");
        }

        if sntp.as_ref().map(|(srv, _)| srv != &s.ntp_server).unwrap_or(true) {
            let server: &'static str = Box::leak(s.ntp_server.clone().into_boxed_str());
            let mut conf = SntpConf::default();
            conf.servers[0] = server;
            let flag = synced.clone();
            drop(sntp.take()); // only one SNTP instance at a time
            let sn = EspSntp::new_with_callback(&conf, move |_| *flag.lock().unwrap() = true)?;
            sntp = Some((s.ntp_server.clone(), sn));
        }

        // A fresh NTP time goes to the RTC (at most once an hour).
        let fresh = std::mem::take(&mut *synced.lock().unwrap());
        if fresh {
            let (epoch, _) = crate::clock::now();
            app.lock().unwrap().status.ntp_last = Some(epoch);
            if last_rtc_write.map(|t| t.elapsed() > Duration::from_secs(3600)).unwrap_or(true) {
                if let Some(rtc) = crate::RTC.lock().unwrap().as_mut() {
                    match rtc.write(epoch) {
                        Ok(()) => log::info!("rtc: set from NTP"),
                        Err(e) => log::warn!("rtc: write failed: {e}"),
                    }
                }
                last_rtc_write = Some(Instant::now());
            }
        }

        {
            let w = wifi.lock().unwrap();
            let sta_ip = w.wifi().sta_netif().get_ip_info().ok().map(|i| i.ip).filter(|ip| !ip.is_unspecified());
            let ap_ip = w.wifi().ap_netif().get_ip_info().ok().map(|i| i.ip);
            let rssi = if connected {
                let mut info: esp_idf_svc::sys::wifi_ap_record_t = unsafe { core::mem::zeroed() };
                (unsafe { esp_idf_svc::sys::esp_wifi_sta_get_ap_info(&mut info) } == 0).then_some(info.rssi)
            } else {
                None
            };
            let mut a = app.lock().unwrap();
            a.status.sta_connected = connected;
            a.status.sta_ip = if connected { sta_ip } else { None };
            a.status.rssi = rssi;
            a.status.ap_on = ap_on;
            a.status.ap_ip = if ap_on { ap_ip } else { None };
        }

        std::thread::sleep(Duration::from_millis(500));
    }
}

/// Answers every DNS question with the clock's own address, so that a phone on the clock's
/// network finds the setup page whatever it asks for (this is what opens the captive-portal
/// sheet on iOS).
pub fn dns_server(app: Arc<Mutex<App>>) {
    let sock = loop {
        match UdpSocket::bind("0.0.0.0:53") {
            Ok(s) => break s,
            Err(e) => {
                log::warn!("dns: bind failed ({e}), retrying");
                std::thread::sleep(Duration::from_secs(2));
            }
        }
    };
    let mut buf = [0u8; 512];
    loop {
        let Ok((n, peer)) = sock.recv_from(&mut buf) else { continue };
        let ip = app.lock().unwrap().status.ap_ip.unwrap_or(Ipv4Addr::new(192, 168, 71, 1));
        log::debug!("dns: query from {peer}");
        if let Some(reply) = dns_reply(&buf[..n], ip) {
            let _ = sock.send_to(&reply, peer);
        }
    }
}

fn dns_reply(q: &[u8], ip: Ipv4Addr) -> Option<Vec<u8>> {
    if q.len() < 12 || q[2] & 0x80 != 0 || u16::from_be_bytes([q[4], q[5]]) != 1 {
        return None;
    }
    // Find the end of the (single) question.
    let mut i = 12;
    while i < q.len() && q[i] != 0 {
        i += q[i] as usize + 1;
    }
    let end = i + 5;
    if end > q.len() {
        return None;
    }
    let qtype = u16::from_be_bytes([q[i + 1], q[i + 2]]);
    let mut r = Vec::with_capacity(end + 16);
    r.extend_from_slice(&q[..2]);
    r.extend_from_slice(&[0x81, 0x80, 0, 1, 0, if qtype == 1 { 1 } else { 0 }, 0, 0, 0, 0]);
    r.extend_from_slice(&q[12..end]);
    if qtype == 1 {
        r.extend_from_slice(&[0xc0, 0x0c, 0, 1, 0, 1, 0, 0, 0, 60, 0, 4]);
        r.extend_from_slice(&ip.octets());
    }
    Some(r)
}
