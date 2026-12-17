//! The clock's web page and its small JSON API.

use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use esp_idf_svc::http::server::{Configuration, EspHttpConnection, EspHttpServer, Request};
use esp_idf_svc::http::Method;
use esp_idf_svc::io::Write;
use esp_idf_svc::ota::EspOta;
use serde_json::{json, Value};

use crate::display::Frame;
use crate::net::Wifi;
use crate::view::Show;
use crate::{clock, App, VERSION};

const INDEX: &str = include_str!("../web/index.html");
const ICON: &str = include_str!("../web/icon.svg");

type Req<'a, 'b> = Request<&'a mut EspHttpConnection<'b>>;

fn content_len(req: &Req) -> usize {
    req.header("Content-Length").and_then(|v| v.trim().parse().ok()).unwrap_or(0)
}

fn read_body(req: &mut Req, max: usize) -> anyhow::Result<Vec<u8>> {
    let len = content_len(req);
    anyhow::ensure!(len <= max, "body too large");
    let mut buf = vec![0u8; len];
    let mut got = 0;
    while got < len {
        let n = req.read(&mut buf[got..])?;
        anyhow::ensure!(n > 0, "body cut short");
        got += n;
    }
    Ok(buf)
}

fn send_json(req: Req, v: &Value) -> anyhow::Result<()> {
    let body = v.to_string();
    let mut resp = req.into_response(200, None, &[("Content-Type", "application/json"), ("Cache-Control", "no-store")])?;
    resp.write_all(body.as_bytes())?;
    Ok(())
}

fn send_err(req: Req, code: u16, msg: &str) -> anyhow::Result<()> {
    let mut resp = req.into_response(code, None, &[("Content-Type", "application/json")])?;
    resp.write_all(json!({ "error": msg }).to_string().as_bytes())?;
    Ok(())
}

fn state(app: &App) -> Value {
    let (epoch, _) = clock::now();
    let l = clock::local(epoch);
    json!({
        "version": VERSION,
        "epoch": epoch,
        "time_set": clock::is_set(),
        "local": format!("{:04}-{:02}-{:02} {:02}:{:02}:{:02}", l.year, l.month, l.day, l.hour, l.minute, l.second),
        "uptime": app.boot.elapsed().as_secs(),
        "tubes": app.frame.digits,
        "dots": app.frame.dots,
        "level": app.level,
        "status": app.status,
    })
}

pub fn start(app: Arc<Mutex<App>>, wifi: Wifi) -> anyhow::Result<EspHttpServer<'static>> {
    let mut server = EspHttpServer::new(&Configuration {
        stack_size: 12 * 1024,
        max_uri_handlers: 24,
        uri_match_wildcard: true,
        lru_purge_enable: true,
        ..Default::default()
    })?;

    server.fn_handler("/", Method::Get, |req| -> anyhow::Result<()> {
        log::debug!("http: GET / (Host {:?})", req.header("Host"));
        let mut resp = req.into_response(
            200,
            None,
            &[("Content-Type", "text/html; charset=utf-8"), ("Cache-Control", "no-cache")],
        )?;
        resp.write_all(INDEX.as_bytes())?;
        Ok(())
    })?;
    server.fn_handler("/icon.svg", Method::Get, |req| -> anyhow::Result<()> {
        let mut resp = req.into_response(200, None, &[("Content-Type", "image/svg+xml"), ("Cache-Control", "max-age=86400")])?;
        resp.write_all(ICON.as_bytes())?;
        Ok(())
    })?;

    let a = app.clone();
    server.fn_handler("/api/state", Method::Get, move |req| -> anyhow::Result<()> {
        let v = state(&a.lock().unwrap());
        send_json(req, &v)
    })?;

    let a = app.clone();
    server.fn_handler("/api/settings", Method::Get, move |req| -> anyhow::Result<()> {
        let v = a.lock().unwrap().settings.public();
        send_json(req, &v)
    })?;

    let a = app.clone();
    server.fn_handler("/api/settings", Method::Post, move |mut req| -> anyhow::Result<()> {
        let body = read_body(&mut req, 4096)?;
        let patch: Value = match serde_json::from_slice(&body) {
            Ok(v) => v,
            Err(e) => return send_err(req, 400, &e.to_string()),
        };
        let mut app = a.lock().unwrap();
        match app.settings.merge(&patch) {
            Ok(s) => {
                app.settings = s;
                app.save = true;
                let v = app.settings.public();
                drop(app);
                send_json(req, &v)
            }
            Err(e) => {
                drop(app);
                send_err(req, 400, &e.to_string())
            }
        }
    })?;

    let a = app.clone();
    server.fn_handler("/api/time", Method::Post, move |mut req| -> anyhow::Result<()> {
        let body: Value = serde_json::from_slice(&read_body(&mut req, 256)?)?;
        let Some(ms) = body["epoch_ms"].as_i64() else { return send_err(req, 400, "epoch_ms missing") };
        clock::set_now(ms / 1000, (ms % 1000) as u16);
        if let Some(rtc) = crate::RTC.lock().unwrap().as_mut() {
            rtc.write(ms / 1000)?;
        }
        log::info!("time set from the web page");
        let v = state(&a.lock().unwrap());
        send_json(req, &v)
    })?;

    let w = wifi.clone();
    server.fn_handler("/api/scan", Method::Get, move |req| -> anyhow::Result<()> {
        let list = match w.lock().unwrap().scan() {
            Ok(l) => l,
            Err(e) => return send_err(req, 500, &format!("scan failed: {e}")),
        };
        let mut seen = std::collections::HashMap::<String, (i8, bool)>::new();
        for ap in list {
            let ssid = ap.ssid.to_string();
            if ssid.is_empty() {
                continue;
            }
            let open = matches!(ap.auth_method, None | Some(esp_idf_svc::wifi::AuthMethod::None));
            let e = seen.entry(ssid).or_insert((ap.signal_strength, !open));
            e.0 = e.0.max(ap.signal_strength);
        }
        let mut v: Vec<_> = seen.into_iter().collect();
        v.sort_by(|a, b| b.1 .0.cmp(&a.1 .0));
        let v: Vec<Value> = v.into_iter().map(|(s, (r, sec))| json!({"ssid": s, "rssi": r, "secure": sec})).collect();
        send_json(req, &Value::Array(v))
    })?;

    let a = app.clone();
    server.fn_handler("/api/wifi", Method::Post, move |mut req| -> anyhow::Result<()> {
        let body: Value = serde_json::from_slice(&read_body(&mut req, 512)?)?;
        let ssid = body["ssid"].as_str().unwrap_or("").to_string();
        let pass = body["password"].as_str().unwrap_or("").to_string();
        if ssid.len() > 32 || pass.len() > 64 || (!pass.is_empty() && pass.len() < 8) {
            return send_err(req, 400, "the network name is at most 32 characters, the password 8–64");
        }
        let mut app = a.lock().unwrap();
        app.settings.wifi_ssid = ssid;
        app.settings.wifi_pass = pass;
        app.save = true;
        drop(app);
        send_json(req, &json!({ "ok": true }))
    })?;

    let a = app.clone();
    server.fn_handler("/api/show", Method::Post, move |mut req| -> anyhow::Result<()> {
        let body: Value = serde_json::from_slice(&read_body(&mut req, 256)?)?;
        let mut app = a.lock().unwrap();
        let ip = app.status.sta_ip.or(app.status.ap_ip).map(|i| i.octets()).unwrap_or([0; 4]);
        app.show = match body["what"].as_str() {
            Some("test") => Some(Show::Test { since: Instant::now() }),
            Some("info") => Some(Show::Info { since: Instant::now(), temp: app.status.temp, ip }),
            Some("number") => {
                let n = body["value"].as_u64().unwrap_or(0).min(9999) as u16;
                let digits = [n / 1000, n / 100 % 10, n / 10 % 10, n % 10].map(|d| Some(d as u8));
                Some(Show::Number { frame: Frame { digits, dots: 0 }, until: Instant::now() + Duration::from_secs(5) })
            }
            _ => None,
        };
        drop(app);
        send_json(req, &json!({ "ok": true }))
    })?;

    server.fn_handler("/api/reboot", Method::Post, |req| -> anyhow::Result<()> {
        send_json(req, &json!({ "ok": true }))?;
        std::thread::spawn(|| {
            std::thread::sleep(Duration::from_millis(500));
            esp_idf_svc::hal::reset::restart();
        });
        Ok(())
    })?;

    server.fn_handler("/api/ota", Method::Post, |mut req| -> anyhow::Result<()> {
        let len = content_len(&req);
        if len < 64 * 1024 {
            return send_err(req, 400, "that does not look like a firmware file");
        }
        let mut ota = EspOta::new()?;
        let mut update = ota.initiate_update()?;
        let mut buf = vec![0u8; 4096];
        let mut got = 0;
        let mut first = true;
        while got < len {
            let n = req.read(&mut buf)?;
            if n == 0 {
                break;
            }
            if first {
                first = false;
                if buf[0] != 0xE9 {
                    update.abort()?;
                    return send_err(req, 400, "not an ESP32 app image (.bin from espflash save-image)");
                }
            }
            update.write_all(&buf[..n])?;
            got += n;
        }
        if got < len {
            update.abort()?;
            return send_err(req, 400, "upload cut short");
        }
        update.complete()?;
        log::info!("ota: {got} bytes written, restarting");
        send_json(req, &json!({ "ok": true, "bytes": got }))?;
        std::thread::spawn(|| {
            std::thread::sleep(Duration::from_millis(800));
            esp_idf_svc::hal::reset::restart();
        });
        Ok(())
    })?;

    // Everything else: the captive portal. Phones probing for internet access get sent to the
    // setup page; anything else on the clock's own addresses goes to the start page.
    let a = app.clone();
    server.fn_handler("/*", Method::Get, move |req| -> anyhow::Result<()> {
        let host = req.header("Host").unwrap_or("").to_ascii_lowercase();
        log::debug!("http: GET {} (Host {host:?})", req.uri());
        let (ap_ip, hostname) = {
            let a = a.lock().unwrap();
            (a.status.ap_ip, a.settings.hostname.clone())
        };
        let ours = host.is_empty()
            || host.starts_with(&hostname)
            || a.lock().unwrap().status.sta_ip.map(|ip| host.starts_with(&ip.to_string())).unwrap_or(false)
            || ap_ip.map(|ip| host.starts_with(&ip.to_string())).unwrap_or(false);
        let location = match (ours, ap_ip) {
            (false, Some(ip)) => format!("http://{ip}/"),
            _ => "/".to_string(),
        };
        let mut resp = req.into_response(302, Some("Found"), &[("Location", &location), ("Cache-Control", "no-store")])?;
        resp.write_all(b"")?;
        Ok(())
    })?;

    Ok(server)
}
