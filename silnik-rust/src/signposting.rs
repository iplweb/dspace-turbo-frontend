//! `/signposting/*` jak turbo/views_signposting.py + turbo/signposting.py:
//! `links|linksets|linksets/json/<uuid>` rekordu publicznego z bazy (to samo
//! zapytanie SQL_ZESTAWU), wszystko inne do REST-u DSpace'a z tymi samymi
//! regułami (metoda, Origin, Accept, plik w kilku pakietach).

use std::io::Write;
use std::net::SocketAddr;
use std::sync::LazyLock;

use bytes::Bytes;
use http_body_util::{BodyExt, Empty, StreamBody};
use hyper::body::{Frame, Incoming};
use hyper::{Method, Request, Response};
use regex::Regex;
use serde_json::{Map, Value, json};
use tracing::warn;
use uuid::Uuid;

use crate::baza::WierszZestawu;
use crate::django::{self, Accept};
use crate::kontekst::{Kontekst, Signposting};
use crate::naglowki::{self, Naglowki};
use crate::{Stan, Tresc};

const WZOR_ORCID: &str = "http://orcid.org/";
const ABOUT_PAGE: &str = "https://schema.org/AboutPage";
const TYP_DOMYSLNY: &str = "https://schema.org/CreativeWork";
const POLA_ZESTAWU: &[&str] = &[
    "author",
    "item",
    "collection",
    "type",
    "license",
    "linkset",
    "describes",
    "describedby",
];

/// Nagłówki odpowiedzi REST-u przekazywane czytelnikowi (NAGLOWKI_REST).
const NAGLOWKI_REST: &[&str] = &[
    "Content-Type",
    "Cache-Control",
    "Expires",
    "Pragma",
    "ETag",
    "Last-Modified",
    "Content-Language",
    "Content-Disposition",
    "Allow",
    "Vary",
    "Access-Control-Allow-Origin",
    "Access-Control-Allow-Credentials",
    "Access-Control-Allow-Methods",
    "Access-Control-Allow-Headers",
    "Access-Control-Expose-Headers",
    "Access-Control-Max-Age",
];
const NAGLOWKI_ZADANIA: &[&str] = &["Origin", "Access-Control-Request-Method", "Access-Control-Request-Headers"];

static UUID_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(
        r"^/(links|linksets)/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})(/json)?$",
    )
    .expect("stałe wyrażenie")
});

#[derive(Clone, Copy, PartialEq)]
enum Widok {
    Linki,
    Zestaw,
    ZestawJson,
}

impl Widok {
    fn typ(self) -> &'static str {
        match self {
            Widok::Linki => "application/json",
            Widok::Zestaw => "application/linkset",
            Widok::ZestawJson => "application/linkset+json",
        }
    }
}

/// Czy adres należy do Signpostingu (`^{ścieżka}(?:/.*)?$`).
pub fn moja(ctx: &Kontekst, sciezka: &str) -> bool {
    let p = &ctx.signposting.sciezka;
    sciezka
        .strip_prefix('/')
        .and_then(|s| s.strip_prefix(p.as_str()))
        .is_some_and(|reszta| reszta.is_empty() || reszta.starts_with('/'))
}

#[derive(Clone)]
struct Link {
    href: String,
    rel: &'static str,
    typ: Option<String>,
    profil: Option<String>,
}

fn link(href: String, rel: &'static str, typ: Option<&str>) -> Link {
    Link {
        href,
        rel,
        typ: typ.map(str::to_string),
        profil: None,
    }
}

fn niepusty(t: Option<&str>) -> bool {
    t.is_some_and(|t| !t.trim().is_empty())
}

fn typ_schema_org(s: &Signposting, typ: &str) -> String {
    let w = s.mapa_typow.get(typ).map(String::as_str).unwrap_or(TYP_DOMYSLNY);
    if w.trim().is_empty() { typ.to_string() } else { w.to_string() }
}

fn adresy_zestawu(s: &Signposting, uuid: &str) -> Vec<Link> {
    let zestaw = format!("{}/{}/linksets/{uuid}", s.ui, s.sciezka);
    vec![
        link(zestaw.clone(), "linkset", Some("application/linkset")),
        link(zestaw + "/json", "linkset", Some("application/linkset+json")),
    ]
}

fn adres_describedby(s: &Signposting, uuid: &str) -> String {
    format!("{}/{}/describedby/{uuid}", s.ui, s.sciezka)
}

/// `signposting.linki`.
fn linki(s: &Signposting, uuid: &str, d: &WierszZestawu, limit: bool) -> Vec<Link> {
    let linkset = adresy_zestawu(s, uuid);
    if limit && d.pliki.len() >= s.limit_plikow {
        return linkset;
    }
    let mut w = Vec::new();
    if let Some(orcid) = d.orcid.as_deref().filter(|o| !o.trim().is_empty()) {
        w.push(link(format!("{WZOR_ORCID}{orcid}"), "author", None));
    }
    for plik in &d.pliki {
        let (u, mime) = plik.split_once(' ').unwrap_or((plik, ""));
        w.push(link(format!("{}/bitstreams/{u}/download", s.ui), "item", Some(mime)));
    }
    w.push(Link {
        href: adres_describedby(s, uuid),
        rel: "describedby",
        typ: Some(s.describedby_mime.clone()),
        profil: (!s.describedby_profil.is_empty()).then(|| s.describedby_profil.clone()),
    });
    if let Some(id) = &d.identyfikator {
        w.push(link(id.clone(), "cite-as", None));
    }
    if let Some(l) = d.licencja.as_deref().filter(|l| !l.trim().is_empty()) {
        w.push(link(l.to_string(), "license", None));
    }
    w.extend(linkset);
    w.push(link(ABOUT_PAGE.into(), "type", None));
    if let Some(t) = d.typ.as_deref().filter(|t| !t.trim().is_empty()) {
        w.push(link(typ_schema_org(s, t), "type", None));
    }
    w
}

/// `signposting.zestawy`.
fn zestawy(s: &Signposting, uuid: &str, d: &WierszZestawu) -> Vec<(String, Vec<Link>)> {
    let adres = match d.typ_encji.as_deref().filter(|t| !t.trim().is_empty()) {
        Some(t) => format!("{}/entities/{}/{uuid}", s.ui, t.to_lowercase()),
        None => format!("{}/items/{uuid}", s.ui),
    };
    let mut wynik = vec![(adres.clone(), linki(s, uuid, d, false))];
    for plik in d.pliki_json.as_array().map(Vec::as_slice).unwrap_or(&[]) {
        if !plik.get("metadane").and_then(Value::as_bool).unwrap_or(false) {
            continue;
        }
        let mut l = adresy_zestawu(s, uuid);
        l.push(link(adres.clone(), "collection", Some("text/html")));
        if let Some(t) = plik.get("typ").and_then(Value::as_str).filter(|t| !t.trim().is_empty()) {
            l.push(link(typ_schema_org(s, t), "type", None));
        }
        let u = plik.get("uuid").and_then(Value::as_str).unwrap_or("");
        wynik.push((format!("{}/bitstreams/{u}/download", s.ui), l));
    }
    wynik.push((
        adres_describedby(s, uuid),
        vec![link(adres, "describes", Some("text/html"))],
    ));
    wynik
}

fn jako_linkset(z: &[(String, Vec<Link>)]) -> String {
    let mut czesci = Vec::new();
    for (kotwica, linki) in z {
        for l in linki {
            let mut t = if niepusty(Some(&l.href)) { format!("<{}> ", l.href) } else { String::new() };
            t += &format!("; rel=\"{}\" ", l.rel);
            if let Some(typ) = l.typ.as_deref().filter(|t| niepusty(Some(t))) {
                t += &format!("; type=\"{typ}\" ");
            }
            if niepusty(Some(kotwica)) {
                t += &format!("; anchor=\"{kotwica}\" ");
            }
            if let Some(p) = l.profil.as_deref().filter(|p| niepusty(Some(p))) {
                t += &format!("; profile=\"{p}\" ");
            }
            czesci.push(t);
        }
    }
    czesci.join(", ")
}

fn jako_linkset_json(z: &[(String, Vec<Link>)]) -> String {
    let relacje = |linki: &[Link], rel: &str| -> Vec<Value> {
        linki
            .iter()
            .filter(|l| l.rel == rel)
            .map(|l| {
                let mut m = Map::new();
                m.insert("href".into(), Value::String(l.href.clone()));
                if let Some(t) = &l.typ {
                    m.insert("type".into(), Value::String(t.clone()));
                }
                Value::Object(m)
            })
            .collect()
    };
    let mut wynik = Vec::new();
    for (kotwica, linki) in z {
        let mut m = Map::new();
        for rel in POLA_ZESTAWU {
            let lista = relacje(linki, rel);
            if !lista.is_empty() {
                m.insert((*rel).into(), Value::Array(lista));
            }
        }
        if !linki.is_empty() {
            m.insert("anchor".into(), Value::String(kotwica.clone()));
        }
        let lista = relacje(linki, "cite-as");
        if !lista.is_empty() {
            m.insert("cite-as".into(), Value::Array(lista));
        }
        wynik.push(Value::Object(m));
    }
    json!({"linkset": wynik, "uniqueType": "core.linkset"}).to_string()
}

fn jako_links_json(linki: &[Link]) -> String {
    let lista: Vec<Value> = linki
        .iter()
        .map(|l| {
            let mut m = Map::new();
            if !l.href.is_empty() {
                m.insert("href".into(), Value::String(l.href.clone()));
            }
            m.insert("rel".into(), Value::String(l.rel.into()));
            if let Some(t) = l.typ.as_deref().filter(|t| !t.is_empty()) {
                m.insert("type".into(), Value::String(t.into()));
            }
            if let Some(p) = l.profil.as_deref().filter(|p| !p.is_empty()) {
                m.insert("profile".into(), Value::String(p.into()));
            }
            let typ = l.typ.as_deref().unwrap_or("null");
            m.insert("uniqueType".into(), Value::String(format!("core.{typ}")));
            Value::Object(m)
        })
        .collect();
    Value::Array(lista).to_string()
}

/// GZipMiddleware.compress_string: gzip -6, mtime 0, losowa nazwa pliku
/// (0–99 bajtów „a”, ochrona przed BREACH).
fn gzip_django(tresc: &[u8]) -> Result<Vec<u8>, std::io::Error> {
    let losowe = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.subsec_nanos())
        .unwrap_or(0)
        % 100;
    // GzBuilder sam dokłada NUL po nazwie.
    let nazwa = vec![b'a'; losowe as usize];
    let mut e = flate2::GzBuilder::new()
        .mtime(0)
        .filename(nazwa)
        .write(Vec::new(), flate2::Compression::new(6));
    e.write_all(tresc)?;
    e.finish()
}

fn naglowek_ae(req_ae: Option<&str>) -> bool {
    django::gzip_middleware(req_ae)
}

/// Odpowiedź Turbo złożona z bazy: HttpResponse + middleware.
fn z_bazy(ctx: &Kontekst, tresc: String, typ: &str, jezyk: &str, ae: Option<&str>, head: bool) -> Response<Tresc> {
    let mut n = Naglowki::default();
    // headers=BEZ_CACHE, potem content_type.
    n.ustaw("Cache-Control", "no-cache, no-store, max-age=0, must-revalidate");
    n.ustaw("Pragma", "no-cache");
    n.ustaw("Expires", "0");
    n.ustaw("Content-Type", format!("{typ};charset=UTF-8"));
    let mut tresc = Bytes::from(tresc);
    n.ustaw("Content-Length", tresc.len().to_string());
    n.middleware_jezyk(jezyk);
    if tresc.len() >= 200 {
        n.dopisz_vary(&["Accept-Encoding"]);
        if naglowek_ae(ae) {
            match gzip_django(&tresc) {
                Ok(g) if g.len() < tresc.len() => {
                    tresc = Bytes::from(g);
                    n.ustaw("Content-Length", tresc.len().to_string());
                    n.ustaw("Content-Encoding", "gzip");
                }
                Ok(_) => {}
                Err(blad) => warn!("gzip: {blad}"),
            }
        }
    }
    n.middleware_security(&ctx.naglowki_bezpieczenstwa);
    naglowki::odpowiedz(200, &n, tresc, head)
}

pub async fn obsluz(stan: &Stan, ctx: &Kontekst, req: Request<Incoming>, klient: SocketAddr) -> Response<Tresc> {
    match przygotuj(stan, ctx, &req).await {
        Ok(Decyzja::Odpowiedz(o)) => o,
        Ok(Decyzja::Rest(jezyk)) => do_rest(stan, ctx, req, &jezyk).await,
        Err(powod) => {
            tracing::debug!("{} → Python: {powod}", req.uri());
            stan.proxy.przekaz(req, klient, &stan.konf).await
        }
    }
}

enum Decyzja {
    Odpowiedz(Response<Tresc>),
    /// Do REST-u, z językiem żądania (Content-Language, Vary).
    Rest(String),
}

async fn przygotuj(stan: &Stan, ctx: &Kontekst, req: &Request<Incoming>) -> Result<Decyzja, &'static str> {
    let s = &ctx.signposting;
    let sciezka = req.uri().path();
    if sciezka.contains('%') {
        return Err("adres z %");
    }
    let h = req.headers();
    let n = |nazwa: &str| django::naglowek(h, nazwa).map_err(|_| "nagłówek powtórzony albo nie-ASCII");
    if !ctx.publiczny_url && !django::host_dozwolony(n("host")?, &ctx.dozwolone_hosty) {
        return Err("Host spoza ALLOWED_HOSTS (Django: 400)");
    }
    let ciastka = django::ciasteczka(n("cookie")?).ok_or("ciasteczko z escape'ami")?;
    let jezyk = django::jezyk(&ciastka, n("accept-language")?, &ctx.jezyki, &ctx.jezyk_domyslny)
        .ok_or("nietypowy Accept-Language")?;
    let reszta = &sciezka[1 + s.sciezka.len()..];
    let Some(m) = UUID_RE.captures(reszta) else {
        return Ok(Decyzja::Rest(jezyk));
    };
    let widok = match (&m[1], m.get(3).is_some()) {
        ("links", false) => Widok::Linki,
        ("linksets", false) => Widok::Zestaw,
        ("linksets", true) => Widok::ZestawJson,
        _ => return Ok(Decyzja::Rest(jezyk)),
    };
    let head = match *req.method() {
        Method::GET => false,
        Method::HEAD => true,
        _ => return Ok(Decyzja::Rest(jezyk)),
    };
    let accept = Accept::z_naglowka(n("accept")?).ok_or("nietypowy Accept")?;
    let pasuje = match widok {
        Widok::Linki => accept.preferowany(&["application/json", "application/hal+json"]) == Some("application/json"),
        w => accept.akceptuje(w.typ()),
    };
    if !pasuje || s.tryb != "baza" || n("origin")?.is_some() {
        return Ok(Decyzja::Rest(jezyk));
    }
    let uuid = Uuid::parse_str(&m[2]).map_err(|_| "uuid")?;
    let dane = stan
        .baza
        .zestaw(&ctx.signposting_zestaw, &uuid, &s.pola, &s.relacja)
        .await
        .map_err(|b| {
            warn!("Signposting {uuid}: {b}");
            "błąd bazy"
        })?;
    let Some(dane) = dane.filter(|d| d.odkrywalny && d.stan == "publiczny") else {
        return Ok(Decyzja::Rest(jezyk));
    };
    if widok != Widok::Linki
        && stan
            .baza
            .plik_w_kilku_pakietach(&ctx.plik_w_kilku_pakietach, &uuid)
            .await
            .map_err(|b| {
                warn!("Signposting {uuid}: {b}");
                "błąd bazy"
            })?
    {
        return Ok(Decyzja::Rest(jezyk));
    }
    let u = uuid.to_string();
    let tresc = match widok {
        Widok::Linki => jako_links_json(&linki(s, &u, &dane, true)),
        Widok::Zestaw => jako_linkset(&zestawy(s, &u, &dane)),
        Widok::ZestawJson => jako_linkset_json(&zestawy(s, &u, &dane)),
    };
    Ok(Decyzja::Odpowiedz(z_bazy(ctx, tresc, widok.typ(), &jezyk, n("accept-encoding")?, head)))
}

/// `views_signposting.do_rest`: anonimowe żądanie do REST-u, odpowiedź jako
/// StreamingHttpResponse przez middleware (bez Content-Length, gzip strumienia).
async fn do_rest(stan: &Stan, ctx: &Kontekst, req: Request<Incoming>, jezyk: &str) -> Response<Tresc> {
    let head = req.method() == Method::HEAD;
    let ae = req.headers().get("accept-encoding").and_then(|v| v.to_str().ok()).map(str::to_string);
    let sciezka = req.uri().path_and_query().map(|p| p.as_str().to_string()).unwrap_or_default();
    let metoda = match reqwest::Method::from_bytes(req.method().as_str().as_bytes()) {
        Ok(m) => m,
        Err(_) => return naglowki::pusta(400),
    };
    let mut z = stan.rest.request(metoda, format!("{}{sciezka}", stan.konf.rest_url));
    let accept = req.headers().get("accept").cloned();
    z = z.header("Accept", accept.unwrap_or(hyper::header::HeaderValue::from_static("*/*")));
    for nazwa in NAGLOWKI_ZADANIA {
        if let Some(v) = req.headers().get(*nazwa) {
            z = z.header(*nazwa, v.clone());
        }
    }
    let cialo = match req.into_body().collect().await {
        Ok(c) => c.to_bytes(),
        Err(blad) => {
            warn!("Signposting {sciezka}: treść żądania: {blad}");
            return naglowki::pusta(400);
        }
    };
    if !cialo.is_empty() {
        z = z.body(cialo);
    }
    let wynik = async {
        let odp = z.send().await?;
        let status = odp.status().as_u16();
        let naglowki_rest = odp.headers().clone();
        let tresc = odp.bytes().await?;
        Ok::<_, reqwest::Error>((status, naglowki_rest, tresc))
    }
    .await;
    let (status, hr, tresc) = match wynik {
        Ok(w) => w,
        Err(blad) => {
            warn!("Signposting {sciezka}: REST niedostępny: {blad}");
            // HttpResponse(status=502) przez middleware.
            let mut n = Naglowki::default();
            n.ustaw("Content-Type", "text/html; charset=utf-8");
            n.ustaw("Content-Length", "0");
            n.middleware_jezyk(jezyk);
            n.middleware_security(&ctx.naglowki_bezpieczenstwa);
            return naglowki::odpowiedz(502, &n, Bytes::new(), head);
        }
    };
    let mut n = Naglowki::default();
    if hr.contains_key("content-type") {
        n.ustaw("Content-Type", "text/html; charset=utf-8");
    }
    for nazwa in NAGLOWKI_REST {
        // httpx skleja powtórzone nagłówki (DSpace wysyła trzy Vary) przecinkiem.
        let wartosci: Vec<&str> = hr.get_all(*nazwa).iter().filter_map(|v| v.to_str().ok()).collect();
        if !wartosci.is_empty() {
            n.ustaw(nazwa, wartosci.join(", "));
        }
    }
    n.middleware_jezyk(jezyk);
    n.dopisz_vary(&["Accept-Encoding"]);
    let mut tresc = tresc;
    if django::gzip_middleware(ae.as_deref()) {
        match gzip_django(&tresc) {
            Ok(g) => tresc = Bytes::from(g),
            Err(blad) => {
                warn!("gzip: {blad}");
                return naglowki::pusta(500);
            }
        }
        if let Some(e) = n.get("ETag").filter(|e| e.starts_with('"')).map(str::to_string) {
            n.ustaw("ETag", format!("W/{e}"));
        }
        n.ustaw("Content-Encoding", "gzip");
    }
    n.middleware_security(&ctx.naglowki_bezpieczenstwa);
    // Strumień bez długości: hyper wyśle go kawałkami, jak gunicorn.
    let cialo: Tresc = if head {
        Empty::new().map_err(|n| match n {}).boxed()
    } else {
        let strumien = futures_strumien(tresc);
        StreamBody::new(strumien).boxed()
    };
    naglowki::zbuduj(status, &n, cialo)
}

type Kawalek = Result<Frame<Bytes>, Box<dyn std::error::Error + Send + Sync>>;

fn futures_strumien(tresc: Bytes) -> impl futures_core::Stream<Item = Kawalek> + Send + Sync + 'static {
    tokio_stream::once(Ok(Frame::data(tresc)))
}
