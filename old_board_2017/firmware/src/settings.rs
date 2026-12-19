//! Settings, kept as JSON in NVS.

use esp_idf_svc::nvs::{EspNvs, NvsDefault};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Dots {
    Off,
    Blink,
    On,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Transition {
    None,
    Slot,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    /// IANA name shown in the web page, and the POSIX rule the clock uses.
    pub tz_name: String,
    pub tz: String,
    pub hour12: bool,
    pub leading_zero: bool,
    pub dots: Dots,
    /// 1–10; 10 = full.
    pub brightness: u8,
    pub night_enabled: bool,
    /// Minutes after midnight.
    pub night_start: u16,
    pub night_end: u16,
    /// 0 = tubes off at night, 1–10 = dimmed.
    pub night_brightness: u8,
    /// Show the date every n minutes (0 = never).
    pub date_every: u8,
    /// Run all digits through every hour to keep the cathodes clean.
    pub cathode_care: bool,
    pub transition: Transition,
    /// Swap the tube order, should NX4 turn out to be the leftmost.
    pub reverse_tubes: bool,
    /// The driver signals pass one inverter (74HCT04 on the perfboard or in the U13 place). Off for
    /// a board where they reach the drivers unchanged.
    pub invert_signals: bool,
    pub wifi_ssid: String,
    pub wifi_pass: String,
    /// Keep the clock's own network on even when it is on the home network.
    pub ap_always: bool,
    /// Password for the clock's own network; empty = open.
    pub ap_pass: String,
    pub hostname: String,
    pub ntp_server: String,
    /// The clock's name, up to `NAME_MAX` bytes. Over Bluetooth it shows up as "Nixie <name>";
    /// empty gives the default "Nixie-XXXX".
    pub name: String,
}

/// Longest name in bytes, as on the nRF52840 clock (docs/ble-protokoll.md).
pub const NAME_MAX: usize = 14;

/// Trims the name and cuts it to `NAME_MAX` bytes on a character boundary, without control characters.
pub fn clean_name(name: &str) -> String {
    let mut out = String::new();
    for c in name.trim().chars().filter(|c| !c.is_control()) {
        if out.len() + c.len_utf8() > NAME_MAX {
            break;
        }
        out.push(c);
    }
    out.trim_end().to_string()
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            tz_name: "Europe/Oslo".into(),
            tz: "CET-1CEST,M3.5.0,M10.5.0/3".into(),
            hour12: false,
            leading_zero: true,
            dots: Dots::Blink,
            brightness: 10,
            night_enabled: false,
            night_start: 23 * 60,
            night_end: 6 * 60 + 30,
            night_brightness: 3,
            date_every: 0,
            cathode_care: true,
            transition: Transition::Slot,
            reverse_tubes: false,
            invert_signals: true,
            wifi_ssid: String::new(),
            wifi_pass: String::new(),
            ap_always: false,
            ap_pass: String::new(),
            hostname: "nixie".into(),
            ntp_server: "pool.ntp.org".into(),
            name: String::new(),
        }
    }
}

impl Settings {
    pub fn clamp(&mut self) {
        self.brightness = self.brightness.clamp(1, 10);
        self.night_brightness = self.night_brightness.min(10);
        self.night_start %= 1440;
        self.night_end %= 1440;
        let host: String = self
            .hostname
            .chars()
            .filter(|c| c.is_ascii_alphanumeric() || *c == '-')
            .take(32)
            .collect::<String>()
            .to_ascii_lowercase();
        self.hostname = if host.is_empty() { "nixie".into() } else { host };
        if self.ap_pass.len() < 8 {
            self.ap_pass.clear(); // WPA2 needs at least 8 characters; shorter means open
        }
        self.ap_pass.truncate(63);
        self.name = clean_name(&self.name);
    }

    /// The settings as the web page sees them: no passwords, just whether they are set.
    pub fn public(&self) -> serde_json::Value {
        let mut v = serde_json::to_value(self).unwrap_or_default();
        if let Some(o) = v.as_object_mut() {
            o.remove("wifi_pass");
            o.remove("ap_pass");
            o.insert("wifi_has_pass".into(), (!self.wifi_pass.is_empty()).into());
            o.insert("ap_has_pass".into(), (!self.ap_pass.is_empty()).into());
        }
        v
    }

    /// Applies the fields present in `patch` (from the web page). Wi-Fi credentials go through
    /// their own call.
    pub fn merge(&self, patch: &serde_json::Value) -> anyhow::Result<Settings> {
        let mut v = serde_json::to_value(self)?;
        if let (Some(o), Some(p)) = (v.as_object_mut(), patch.as_object()) {
            for (k, val) in p {
                if k == "wifi_ssid" || k == "wifi_pass" {
                    continue;
                }
                if k == "ap_pass" && val.as_str().map(|s| s == "********").unwrap_or(false) {
                    continue;
                }
                o.insert(k.clone(), val.clone());
            }
        }
        let mut s: Settings = serde_json::from_value(v)?;
        s.clamp();
        Ok(s)
    }
}

const KEY: &str = "settings";

pub fn load(nvs: &EspNvs<NvsDefault>) -> Settings {
    let mut buf = vec![0u8; 2048];
    match nvs.get_str(KEY, &mut buf) {
        Ok(Some(s)) => serde_json::from_str(s).unwrap_or_else(|e| {
            log::warn!("settings unreadable ({e}), using defaults");
            Settings::default()
        }),
        _ => Settings::default(),
    }
}

pub fn save(nvs: &mut EspNvs<NvsDefault>, s: &Settings) -> anyhow::Result<()> {
    nvs.set_str(KEY, &serde_json::to_string(s)?)?;
    Ok(())
}
