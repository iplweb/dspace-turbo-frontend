//! Odsłony do statystyk DSpace'a (viewevents) — jak `turbo.rest.zarejestruj_odslone`:
//! w tle, kolejka do 500 odsłon, dwa wątki wysyłki, token XSRF z ciasteczka
//! DSPACE-XSRF-COOKIE (GET /api), przy 403 jedna ponowna próba z nowym tokenem.

use std::collections::BTreeMap;
use std::sync::Arc;

use tokio::sync::{Mutex, mpsc};
use tracing::warn;

const CIASTECZKO: &str = "DSPACE-XSRF-COOKIE";

pub struct Odslona {
    pub cel: String,
    pub typ: &'static str,
    pub ip: String,
    pub agent: String,
    pub referer: String,
}

pub struct Odslony {
    kolejka: mpsc::Sender<Odslona>,
}

/// Ciasteczka klienta REST (httpx trzyma je w słoiku i odsyła z każdym żądaniem).
struct Sloik {
    ciasteczka: BTreeMap<String, String>,
}

impl Sloik {
    fn zapamietaj(&mut self, odp: &reqwest::Response) {
        for v in odp.headers().get_all(reqwest::header::SET_COOKIE) {
            let Ok(v) = v.to_str() else { continue };
            let para = v.split(';').next().unwrap_or("");
            if let Some((n, w)) = para.split_once('=') {
                self.ciasteczka.insert(n.trim().to_string(), w.trim().to_string());
            }
        }
    }

    fn naglowek(&self) -> String {
        self.ciasteczka
            .iter()
            .map(|(n, w)| format!("{n}={w}"))
            .collect::<Vec<_>>()
            .join("; ")
    }
}

struct Wysylka {
    rest: reqwest::Client,
    rest_url: String,
    sloik: Mutex<Sloik>,
}

impl Wysylka {
    async fn token(&self, odswiez: bool) -> Result<String, reqwest::Error> {
        let mut s = self.sloik.lock().await;
        if odswiez {
            s.ciasteczka.clear();
        }
        if !s.ciasteczka.contains_key(CIASTECZKO) {
            let mut z = self.rest.get(format!("{}/api", self.rest_url));
            if !s.ciasteczka.is_empty() {
                z = z.header("Cookie", s.naglowek());
            }
            let odp = z.send().await?;
            s.zapamietaj(&odp);
        }
        Ok(s.ciasteczka.get(CIASTECZKO).cloned().unwrap_or_default())
    }

    async fn wyslij(&self, o: &Odslona) -> Result<reqwest::StatusCode, reqwest::Error> {
        let mut status = reqwest::StatusCode::FORBIDDEN;
        for proba in 0..2 {
            let token = self.token(proba > 0).await?;
            let ciasteczka = self.sloik.lock().await.naglowek();
            let odp = self
                .rest
                .post(format!("{}/api/statistics/viewevents", self.rest_url))
                .json(&serde_json::json!({"targetId": o.cel, "targetType": o.typ}))
                .header("X-XSRF-TOKEN", token)
                .header("X-Forwarded-For", &o.ip)
                .header("User-Agent", &o.agent)
                .header("Referer", &o.referer)
                .header("Cookie", ciasteczka)
                .send()
                .await?;
            self.sloik.lock().await.zapamietaj(&odp);
            status = odp.status();
            if status != reqwest::StatusCode::FORBIDDEN {
                break;
            }
        }
        Ok(status)
    }
}

impl Odslony {
    pub fn uruchom(rest: reqwest::Client, rest_url: String) -> Self {
        let (kolejka, odbior) = mpsc::channel::<Odslona>(500);
        let odbior = Arc::new(Mutex::new(odbior));
        let wysylka = Arc::new(Wysylka {
            rest,
            rest_url,
            sloik: Mutex::new(Sloik {
                ciasteczka: BTreeMap::new(),
            }),
        });
        // Dwa „wątki” wysyłki jak ThreadPoolExecutor(max_workers=2).
        for _ in 0..2 {
            let odbior = odbior.clone();
            let wysylka = wysylka.clone();
            tokio::spawn(async move {
                loop {
                    let o = { odbior.lock().await.recv().await };
                    let Some(o) = o else { return };
                    match wysylka.wyslij(&o).await {
                        Ok(s) if s.as_u16() >= 300 => {
                            warn!("viewevents {} {}: HTTP {}", o.typ, o.cel, s.as_u16())
                        }
                        Ok(_) => {}
                        Err(blad) => warn!("viewevents {} {} nie wysłane: {blad}", o.typ, o.cel),
                    }
                }
            });
        }
        Self { kolejka }
    }

    pub fn zarejestruj(&self, o: Odslona) {
        if let Err(mpsc::error::TrySendError::Full(o)) = self.kolejka.try_send(o) {
            warn!("Kolejka viewevents pełna, odsłona {} pominięta", o.cel);
        }
    }
}
