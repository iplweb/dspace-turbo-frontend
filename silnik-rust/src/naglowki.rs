//! Nagłówki odpowiedzi jak `HttpResponse.headers` w Django (kolejność wstawiania,
//! nazwy bez względu na wielkość liter) i to, co dokładają middleware Turbo
//! (turbo_site/settings.py: MIDDLEWARE) do każdej odpowiedzi.

use bytes::Bytes;
use http_body_util::{BodyExt, Empty, Full};
use hyper::Response;
use hyper::header::{HeaderName, HeaderValue};
use tracing::error;

use crate::Tresc;

#[derive(Default, Clone, Debug)]
pub struct Naglowki(pub Vec<(String, String)>);

impl Naglowki {
    pub fn get(&self, nazwa: &str) -> Option<&str> {
        self.0
            .iter()
            .find(|(n, _)| n.eq_ignore_ascii_case(nazwa))
            .map(|(_, w)| w.as_str())
    }

    pub fn ma(&self, nazwa: &str) -> bool {
        self.get(nazwa).is_some()
    }

    /// `response[nazwa] = wartosc`: zamiana w miejscu albo na końcu.
    pub fn ustaw(&mut self, nazwa: &str, wartosc: impl Into<String>) {
        let wartosc = wartosc.into();
        match self.0.iter_mut().find(|(n, _)| n.eq_ignore_ascii_case(nazwa)) {
            Some(para) => para.1 = wartosc,
            None => self.0.push((nazwa.to_string(), wartosc)),
        }
    }

    pub fn domyslnie(&mut self, nazwa: &str, wartosc: impl Into<String>) {
        if !self.ma(nazwa) {
            self.ustaw(nazwa, wartosc);
        }
    }

    /// `django.utils.cache.patch_vary_headers`.
    pub fn dopisz_vary(&mut self, nowe: &[&str]) {
        let mut vary: Vec<String> = match self.get("Vary") {
            Some(v) => v.split(',').map(|x| x.trim().to_string()).collect(),
            None => Vec::new(),
        };
        let istniejace: Vec<String> = vary.iter().map(|x| x.to_lowercase()).collect();
        for n in nowe {
            if !istniejace.contains(&n.to_lowercase()) {
                vary.push(n.to_string());
            }
        }
        if vary.iter().any(|x| x == "*") {
            self.ustaw("Vary", "*");
        } else {
            self.ustaw("Vary", vary.join(", "));
        }
    }

    /// JezykMiddleware i SecurityMiddleware (ustawienia domyślne Django),
    /// w kolejności, w jakiej przechodzi przez nie odpowiedź.
    pub fn middleware_jezyk(&mut self, jezyk: &str) {
        self.dopisz_vary(&["Cookie", "Accept-Language"]);
        self.domyslnie("Content-Language", jezyk);
    }

    /// Nagłówki SecurityMiddleware policzone przez Pythona (przepis).
    pub fn middleware_security(&mut self, naglowki: &[(String, String)]) {
        for (n, w) in naglowki {
            self.domyslnie(n, w.as_str());
        }
    }
}

/// Odpowiedź z nagłówkami Django i treścią (bez treści dla HEAD).
pub fn odpowiedz(status: u16, naglowki: &Naglowki, tresc: Bytes, head: bool) -> Response<Tresc> {
    let cialo: Tresc = if head {
        Empty::new().map_err(|n| match n {}).boxed()
    } else {
        Full::new(tresc).map_err(|n| match n {}).boxed()
    };
    zbuduj(status, naglowki, cialo)
}

pub fn zbuduj(status: u16, naglowki: &Naglowki, cialo: Tresc) -> Response<Tresc> {
    let mut odp = Response::new(cialo);
    *odp.status_mut() = hyper::StatusCode::from_u16(status).unwrap_or(hyper::StatusCode::BAD_GATEWAY);
    let h = odp.headers_mut();
    for (n, w) in &naglowki.0 {
        match (HeaderName::from_bytes(n.as_bytes()), HeaderValue::from_str(w)) {
            (Ok(n), Ok(w)) => {
                h.append(n, w);
            }
            _ => error!("nagłówek {n:?} z niedozwolonymi znakami pominięty"),
        }
    }
    odp
}

/// Pusta odpowiedź z samym statusem (błąd silnika).
pub fn pusta(status: u16) -> Response<Tresc> {
    let mut n = Naglowki::default();
    n.ustaw("Content-Length", "0");
    zbuduj(status, &n, Empty::new().map_err(|n| match n {}).boxed())
}
