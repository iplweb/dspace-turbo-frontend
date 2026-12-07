//! Przekazanie żądania do Turbo (gunicorn) bez zmian: strumień treści w obie
//! strony, te same nagłówki (bez hop-by-hop), X-Forwarded-For z adresem
//! klienta — Turbo za silnikiem działa z TURBO_UFAJ_X_FORWARDED_FOR=1, więc
//! odsłony z chybień mają ten sam IP co te, które silnik rejestruje sam.

use std::net::SocketAddr;

use http_body_util::BodyExt;
use hyper::body::Incoming;
use hyper::header::{self, HeaderName, HeaderValue};
use hyper::{Request, Response, Uri};
use hyper_util::client::legacy::Client;
use hyper_util::client::legacy::connect::HttpConnector;
use hyper_util::rt::TokioExecutor;
use tracing::warn;

use crate::{Konfiguracja, Tresc, naglowki};

const HOP_BY_HOP: &[&str] = &[
    "connection",
    "keep-alive",
    "proxy-connection",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
];

pub struct Proxy {
    klient: Client<HttpConnector, Incoming>,
    autorytet: hyper::http::uri::Authority,
}

impl Proxy {
    pub fn new(python: &str) -> Result<Self, String> {
        let uri: Uri = python.parse().map_err(|b| format!("TURBO_SILNIK_PYTHON: {b}"))?;
        if uri.scheme_str() != Some("http") {
            return Err("TURBO_SILNIK_PYTHON: tylko http://".into());
        }
        let autorytet = uri
            .authority()
            .cloned()
            .ok_or("TURBO_SILNIK_PYTHON bez hosta")?;
        let mut polaczenie = HttpConnector::new();
        polaczenie.set_nodelay(true);
        let klient = Client::builder(TokioExecutor::new())
            .pool_idle_timeout(std::time::Duration::from_secs(30))
            .build(polaczenie);
        Ok(Self {
            klient,
            autorytet,
        })
    }

    pub async fn przekaz(
        &self,
        req: Request<Incoming>,
        klient: SocketAddr,
        konf: &Konfiguracja,
    ) -> Response<Tresc> {
        let (mut czesci, tresc) = req.into_parts();
        let sciezka = czesci
            .uri
            .path_and_query()
            .map(|p| p.as_str().to_string())
            .unwrap_or_else(|| "/".into());
        let uri = match Uri::builder()
            .scheme("http")
            .authority(self.autorytet.clone())
            .path_and_query(sciezka.as_str())
            .build()
        {
            Ok(u) => u,
            Err(blad) => {
                warn!("proxy: zły adres {sciezka}: {blad}");
                return naglowki::pusta(400);
            }
        };
        czesci.uri = uri;
        usun_hop_by_hop(&mut czesci.headers);
        let ip = klient.ip().to_string();
        let ma_xff = czesci.headers.contains_key("x-forwarded-for");
        if !(konf.ufaj_xff && ma_xff) {
            // Bez zaufania do klienta jedynym źródłem IP jest gniazdo.
            match HeaderValue::from_str(&ip) {
                Ok(v) => {
                    czesci.headers.insert(HeaderName::from_static("x-forwarded-for"), v);
                }
                Err(blad) => warn!("proxy: IP {ip}: {blad}"),
            }
        }
        let zadanie = Request::from_parts(czesci, tresc);
        match self.klient.request(zadanie).await {
            Ok(odp) => {
                let (mut czesci, tresc) = odp.into_parts();
                usun_hop_by_hop(&mut czesci.headers);
                Response::from_parts(czesci, tresc.map_err(|b| Box::new(b) as _).boxed())
            }
            Err(blad) => {
                warn!("proxy: Turbo nie odpowiada ({sciezka}): {blad}");
                naglowki::pusta(502)
            }
        }
    }
}

fn usun_hop_by_hop(h: &mut hyper::HeaderMap) {
    // Nagłówki wymienione w Connection też są hop-by-hop.
    let wymienione: Vec<String> = h
        .get_all(header::CONNECTION)
        .iter()
        .filter_map(|v| v.to_str().ok())
        .flat_map(|v| v.split(','))
        .map(|n| n.trim().to_ascii_lowercase())
        .filter(|n| !n.is_empty())
        .collect();
    for n in HOP_BY_HOP.iter().copied().chain(wymienione.iter().map(String::as_str)) {
        h.remove(n);
    }
}
