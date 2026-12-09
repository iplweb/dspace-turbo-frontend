//! Silnik przed DSpace Turbo (prototyp).
//!
//! Sam obsługuje to, co gorące i proste: trafienia w cache stron rekordów
//! (te same bajty, które zapisał Python) i Signposting z bazy. Wszystko inne,
//! także chybienia cache, przekazuje bez zmian do Turbo (gunicorn).
//! Architektura i kontrakt klucza: README.md.

mod baza;
mod django;
mod kontekst;
mod magazyn;
mod naglowki;
mod odslony;
mod proxy;
mod signposting;
mod strona;
mod wpis;

use std::convert::Infallible;
use std::net::SocketAddr;
use std::sync::Arc;

use bytes::Bytes;
use http_body_util::combinators::BoxBody;
use hyper::body::Incoming;
use hyper::server::conn::http1;
use hyper::service::service_fn;
use hyper::{Request, Response};
use hyper_util::rt::TokioIo;
use tokio::net::TcpListener;
use tracing::{error, info, warn};

/// Treść odpowiedzi: bajty z pamięci albo strumień od Pythona/REST-u.
pub type Tresc = BoxBody<Bytes, Box<dyn std::error::Error + Send + Sync>>;

/// Ustawienia silnika ze zmiennych środowiskowych (te same .env co Turbo).
pub struct Konfiguracja {
    pub adres: SocketAddr,
    /// Turbo (gunicorn) za silnikiem, np. http://127.0.0.1:8351
    pub python: String,
    /// Czy ufać X-Forwarded-For od klienta (silnik za Caddy).
    pub ufaj_xff: bool,
    pub rest_url: String,
    pub cache_url: String,
    pub kontekst_co_s: u64,
}

fn env(nazwa: &str, domyslna: &str) -> String {
    std::env::var(nazwa).unwrap_or_else(|_| domyslna.to_string())
}

impl Konfiguracja {
    fn z_env() -> Result<Self, String> {
        let adres = env("TURBO_SILNIK_ADRES", "127.0.0.1:8350")
            .parse()
            .map_err(|b| format!("TURBO_SILNIK_ADRES: {b}"))?;
        Ok(Self {
            adres,
            python: env("TURBO_SILNIK_PYTHON", "http://127.0.0.1:8351")
                .trim_end_matches('/')
                .to_string(),
            ufaj_xff: env("TURBO_SILNIK_UFAJ_XFF", "0") == "1",
            rest_url: env("DSPACE_REST_URL", "http://backend:8080/server")
                .trim_end_matches('/')
                .to_string(),
            cache_url: env("TURBO_CACHE_URL", ""),
            kontekst_co_s: env("TURBO_SILNIK_KONTEKST_CO", "5")
                .parse()
                .map_err(|b| format!("TURBO_SILNIK_KONTEKST_CO: {b}"))?,
        })
    }
}

/// Wspólny stan wszystkich połączeń.
pub struct Stan {
    pub konf: Konfiguracja,
    pub kontekst: kontekst::Zrodlo,
    pub baza: baza::Baza,
    pub magazyn: Option<magazyn::Magazyn>,
    pub proxy: proxy::Proxy,
    pub odslony: odslony::Odslony,
    pub rest: reqwest::Client,
}

async fn obsluz(
    stan: Arc<Stan>,
    klient: SocketAddr,
    req: Request<Incoming>,
) -> Result<Response<Tresc>, Infallible> {
    let sciezka = req.uri().path().to_string();
    if wewnetrzna(&sciezka) {
        // /__turbo__/silnik/* (przepis klucza: SQL, hosty, ustawienia) jest tylko dla
        // silnika, który pyta gunicorna wprost; z zewnątrz 404, jak w deploy/nginx.
        return Ok(naglowki::pusta(404));
    }
    // Kolejność jak w turbo_site/urls.py: strony rekordów, potem Signposting.
    if let Some(trasa) = strona::trasa(&sciezka) {
        if let Some(odp) = strona::obsluz(&stan, klient, &req, &trasa).await {
            return Ok(odp);
        }
    } else if let Some(ctx) = stan.kontekst.biezacy() {
        if signposting::moja(&ctx, &sciezka) {
            return Ok(signposting::obsluz(&stan, &ctx, req, klient).await);
        }
    }
    Ok(stan.proxy.przekaz(req, klient, &stan.konf).await)
}

/// Czy ścieżka prowadzi do wewnętrznych adresów silnika (`/__turbo__/silnik/…`),
/// także zapisana inaczej: `%XX` (Django dekoduje ścieżkę przed dopasowaniem),
/// podwójne ukośniki.
fn wewnetrzna(sciezka: &str) -> bool {
    let bajty = sciezka.as_bytes();
    let mut zdekodowana = Vec::with_capacity(bajty.len());
    let mut i = 0;
    while i < bajty.len() {
        let hex = |b: u8| (b as char).to_digit(16);
        if bajty[i] == b'%'
            && i + 2 < bajty.len()
            && let (Some(h), Some(l)) = (hex(bajty[i + 1]), hex(bajty[i + 2]))
        {
            zdekodowana.push((h * 16 + l) as u8);
            i += 3;
            continue;
        }
        if bajty[i] == b'/' && zdekodowana.last() == Some(&b'/') {
            i += 1;
            continue;
        }
        zdekodowana.push(bajty[i]);
        i += 1;
    }
    let s = String::from_utf8_lossy(&zdekodowana).to_ascii_lowercase();
    s == "/__turbo__/silnik" || s.starts_with("/__turbo__/silnik/")
}

#[cfg(test)]
mod testy {
    use super::wewnetrzna;

    #[test]
    fn adresy_wewnetrzne_silnika() {
        assert!(wewnetrzna("/__turbo__/silnik/przepis"));
        assert!(wewnetrzna("/__turbo__/silnik/przepis/"));
        assert!(wewnetrzna("//__turbo__//silnik/przepis"));
        assert!(wewnetrzna("/__turbo__/silnik/%70rzepis"));
        assert!(wewnetrzna("/%5F%5Fturbo%5F%5F/silnik/przepis"));
        assert!(wewnetrzna("/__turbo__/silnik"));
        assert!(!wewnetrzna("/__turbo__/podpowiedzi"));
        assert!(!wewnetrzna("/items/abc"));
        assert!(!wewnetrzna("/__turbo__/silniki"));
        assert!(!wewnetrzna("/%"));
        assert!(!wewnetrzna("/%4"));
    }
}

#[tokio::main]
async fn main() {
    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_env("TURBO_SILNIK_LOG")
                .unwrap_or_else(|_| tracing_subscriber::EnvFilter::new("info")),
        )
        .init();
    if let Err(blad) = uruchom().await {
        error!("silnik nie wystartował: {blad}");
        std::process::exit(1);
    }
}

async fn uruchom() -> Result<(), String> {
    let konf = Konfiguracja::z_env()?;
    let baza = baza::Baza::z_env()?;
    let magazyn = if konf.cache_url.is_empty() {
        warn!("TURBO_CACHE_URL puste: cache stron Pythona jest w procesie, silnik tylko przekazuje");
        None
    } else {
        Some(magazyn::Magazyn::polacz(&konf.cache_url).await?)
    };
    let rest = reqwest::Client::builder()
        .timeout(std::time::Duration::from_secs(3))
        .connect_timeout(std::time::Duration::from_secs(1))
        .pool_idle_timeout(std::time::Duration::from_secs(60))
        .build()
        .map_err(|b| format!("klient REST: {b}"))?;
    let stan = Arc::new(Stan {
        kontekst: kontekst::Zrodlo::new(),
        odslony: odslony::Odslony::uruchom(rest.clone(), konf.rest_url.clone()),
        proxy: proxy::Proxy::new(&konf.python)?,
        baza,
        magazyn,
        rest,
        konf,
    });
    kontekst::uruchom_odswiezanie(stan.clone());

    let nasluch = TcpListener::bind(stan.konf.adres)
        .await
        .map_err(|b| format!("bind {}: {b}", stan.konf.adres))?;
    info!(
        "silnik na http://{}, Python: {}",
        stan.konf.adres, stan.konf.python
    );
    loop {
        let (gniazdo, klient) = match nasluch.accept().await {
            Ok(x) => x,
            Err(blad) => {
                warn!("accept: {blad}");
                continue;
            }
        };
        if let Err(blad) = gniazdo.set_nodelay(true) {
            warn!("TCP_NODELAY: {blad}");
        }
        let stan = stan.clone();
        tokio::spawn(async move {
            let usluga = service_fn(move |req| obsluz(stan.clone(), klient, req));
            if let Err(blad) = http1::Builder::new()
                .serve_connection(TokioIo::new(gniazdo), usluga)
                .await
            {
                // Zerwane połączenie klienta to nie błąd silnika.
                tracing::debug!("połączenie {klient}: {blad}");
            }
        });
    }
}
