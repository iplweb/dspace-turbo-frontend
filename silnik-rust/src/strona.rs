//! Strona rekordu z cache: `turbo.views.strona_rekordu` + `turbo.cache.cache_strony`
//! dla trafienia, razem z tym, co do odpowiedzi dokładają middleware.
//!
//! Silnik liczy klucz sam (przepis i części niezależne od żądania z kontekstu
//! Pythona, reszta z żądania i z bazy). Wszystko, czego nie umie odtworzyć
//! z pewnością, i każde chybienie idzie do Pythona (`None`).

use std::io::Read;
use std::net::SocketAddr;

use blake2::digest::{Update, VariableOutput};
use bytes::Bytes;
use hyper::body::Incoming;
use hyper::{Method, Request, Response};
use tracing::{debug, warn};
use uuid::Uuid;

use crate::django::{self, Kodowanie};
use crate::kontekst::Kontekst;
use crate::naglowki::{self, Naglowki};
use crate::odslony::Odslona;
use crate::wpis::{self, SUROWA};
use crate::{Stan, Tresc};

pub struct Trasa {
    identyfikator: String,
    rozszerzenie: Option<String>,
}

/// Adresy widoku strona_rekordu z turbo_site/urls.py:
/// items/<id>, items/<id>/full, entities/<typ>/<id>, entities/<typ>/<id>/full
/// (oraz <id>.<rozszerzenie>, gdy wtyczka nie ma takiego formatu).
pub fn trasa(sciezka: &str) -> Option<Trasa> {
    let czesci: Vec<&str> = sciezka.strip_prefix('/')?.split('/').collect();
    let (id, pelny) = match czesci.as_slice() {
        ["items", id] => (*id, false),
        ["items", id, "full"] => (*id, true),
        ["entities", typ, id] if !typ.is_empty() => (*id, false),
        ["entities", typ, id, "full"] if !typ.is_empty() => (*id, true),
        _ => return None,
    };
    if id.is_empty() {
        return None;
    }
    let rozszerzenie = if pelny {
        None
    } else {
        id.rsplit_once('.').and_then(|(przed, ext)| {
            (!przed.is_empty()
                && (1..=8).contains(&ext.len())
                && ext.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit()))
            .then(|| ext.to_string())
        })
    };
    Some(Trasa {
        identyfikator: id.to_string(),
        rozszerzenie,
    })
}

/// `uuid.UUID(tekst)` Pythona dla zwykłych postaci (z kreskami, bez, w {}).
fn jako_uuid(tekst: &str) -> Option<Uuid> {
    let t = tekst.replace("urn:", "").replace("uuid:", "");
    let t = t.trim_matches(|z| z == '{' || z == '}').replace('-', "");
    if t.len() != 32 || !t.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    Uuid::parse_str(&t).ok()
}

fn wzor_custom_url(t: &str) -> bool {
    !t.is_empty() && t.bytes().all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
}

pub async fn obsluz(
    stan: &Stan,
    klient: SocketAddr,
    req: &Request<Incoming>,
    t: &Trasa,
) -> Option<Response<Tresc>> {
    match trafienie(stan, klient, req, t).await {
        Ok(odp) => Some(odp),
        Err(powod) => {
            debug!("{} → Python: {powod}", req.uri());
            None
        }
    }
}

fn czesc_komunikatu(ctx: &Kontekst) -> String {
    let Some(k) = &ctx.komunikat else {
        return String::new();
    };
    if let Some(koniec) = k.odliczanie_do {
        let teraz = chrono::Utc::now();
        let sekundy = (koniec.timestamp_micros() - teraz.timestamp_micros()) as f64 / 1e6;
        if (sekundy / 60.0).floor() > 0.0 {
            return format!("{}:{}", k.wersja, teraz.format("%Y%m%d%H%M"));
        }
    }
    k.wersja.clone()
}

fn skrot(surowy: &str) -> String {
    let mut h = blake2::Blake2bVar::new(16).expect("16 B to poprawna długość BLAKE2b");
    h.update(surowy.as_bytes());
    let mut wynik = [0u8; 16];
    h.finalize_variable(&mut wynik).expect("bufor ma 16 B");
    hex::encode(wynik)
}

async fn trafienie(
    stan: &Stan,
    klient: SocketAddr,
    req: &Request<Incoming>,
    t: &Trasa,
) -> Result<Response<Tresc>, &'static str> {
    let head = match *req.method() {
        Method::GET => false,
        Method::HEAD => true,
        _ => return Err("metoda"),
    };
    let ctx = stan.kontekst.biezacy().ok_or("brak kontekstu")?;
    if !ctx.cache || !ctx.przepis_znany {
        return Err("cache wyłączony albo nieznany przepis");
    }
    let magazyn = stan.magazyn.as_ref().ok_or("cache w procesie Pythona")?;
    if t.rozszerzenie.as_ref().is_some_and(|r| ctx.formaty_rekordu.contains_key(r)) {
        return Err("format wtyczki");
    }
    let h = req.headers();
    let n = |nazwa: &str| django::naglowek(h, nazwa).map_err(|_| "nagłówek powtórzony albo nie-ASCII");
    // Warunki, przy których Django odpowiada 412 — rzadkie, zostają w Pythonie.
    if n("if-match")?.is_some() || n("if-unmodified-since")?.is_some() {
        return Err("If-Match/If-Unmodified-Since");
    }
    let adres = django::pelny_adres(req.uri().path(), req.uri().query()).ok_or("adres ze znakami do escape'owania")?;
    let ciastka = django::ciasteczka(n("cookie")?).ok_or("ciasteczko w cudzysłowie z escape'ami")?;
    // motyw_dla: zestaw z ciasteczka turboTheme (TURBO_THEME_PICKER), gdy istnieje.
    let wyglad = ctx
        .zestawy
        .as_ref()
        .and_then(|z| ciastka.get("turboTheme").and_then(|n| z.get(n)))
        .unwrap_or(&ctx.wyglad);
    if !ctx.publiczny_url && !django::host_dozwolony(n("host")?, &ctx.dozwolone_hosty) {
        return Err("Host spoza ALLOWED_HOSTS (Django: 400)");
    }
    if !ctx.formaty_rekordu.is_empty() {
        let accept = django::Accept::z_naglowka(n("accept")?).ok_or("nietypowy Accept")?;
        let mut typy: Vec<&str> = vec!["text/html"];
        typy.extend(ctx.formaty_rekordu.values().map(String::as_str));
        if accept.preferowany(&typy).is_some_and(|w| w != "text/html") {
            return Err("Accept wybiera format wtyczki");
        }
    }
    let jezyk = django::jezyk(&ciastka, n("accept-language")?, &ctx.jezyki, &ctx.jezyk_domyslny)
        .ok_or("nietypowy Accept-Language")?;
    let ae = n("accept-encoding")?;
    let kodowanie = django::akceptowane(ae).ok_or("nietypowe q w Accept-Encoding")?;
    if kodowanie == Kodowanie::Brak && django::gzip_middleware(ae) {
        // Np. "gzip;q=0": cache daje treść bez kompresji, a GZipMiddleware ją kompresuje.
        return Err("gzip odrzucony przez q, ale widoczny dla GZipMiddleware");
    }
    let hx = n("hx-request")?.unwrap_or("").to_string();
    let if_none_match = n("if-none-match")?.map(str::to_string);
    let sec_purpose = n("sec-purpose")?.unwrap_or("").to_string();
    let agent = n("user-agent")?.unwrap_or("").to_string();
    let referer = n("referer")?.unwrap_or("").to_string();
    let xff = n("x-forwarded-for")?.map(str::to_string);

    let uuid = match jako_uuid(&t.identyfikator) {
        Some(u) => u,
        None if wzor_custom_url(&t.identyfikator) => stan
            .baza
            .po_custom_url(&ctx.po_custom_url, &t.identyfikator)
            .await
            .map_err(|b| {
                warn!("custom URL {}: {b}", t.identyfikator);
                "błąd bazy"
            })?
            .ok_or("nie ma takiego rekordu")?,
        None => return Err("identyfikator"),
    };
    let odcisk = stan
        .baza
        .odcisk(&ctx.odcisk, &uuid)
        .await
        .map_err(|b| {
            warn!("odcisk {uuid}: {b}");
            "błąd bazy"
        })?
        .ok_or("nie ma takiego rekordu")?;

    let tryb = match ciastka.get("dsColorScheme").map(String::as_str) {
        Some(t @ ("light" | "dark")) if wyglad.przelacznik => t,
        _ => "",
    };
    let data = chrono::Utc::now().with_timezone(&ctx.strefa).format("%Y-%m-%d").to_string();
    let mut czesci = Vec::with_capacity(ctx.przepis.len());
    for nazwa in &ctx.przepis {
        czesci.push(match nazwa.as_str() {
            "widok" => ctx.widok_rekordu.clone(),
            "adres" => adres.clone(),
            "jezyk" => jezyk.clone(),
            "hx" => hx.clone(),
            "wersja_wygladu" => ctx.wersja_wygladu.clone(),
            "czcionki" => ctx.fonty.clone(),
            "wyglad" => format!("{}:{tryb}", wyglad.wersja),
            "komunikat" => czesc_komunikatu(&ctx),
            "data" => data.clone(),
            "odcisk" => odcisk.clone(),
            _ => return Err("nieznana część klucza"),
        });
    }
    let skrot = skrot(&czesci.join("|"));
    let klucz = format!("turbo:strona:{skrot}");
    let etag = format!("\"{skrot}\"");

    let dane = magazyn
        .pobierz(&klucz)
        .await
        .map_err(|b| {
            warn!("cache {klucz}: {b}");
            "błąd magazynu"
        })?
        .ok_or("chybienie")?;
    let wpis = wpis::odczytaj(dane).ok_or("wpis w innym formacie")?;
    if wpis.status != 200 {
        return Err("wpis nie 200");
    }
    let formaty = !ctx.formaty_rekordu.is_empty();

    // Odsłona jak w strona_rekordu: GET (także 304 — Angular liczy każde
    // wyświetlenie, również z pamięci przeglądarki), nie z wyprzedzeniem,
    // cel zapisany przy stronie. Rejestrowana dopiero, gdy silnik na pewno
    // odpowiada sam — inaczej Python policzyłby ją drugi raz.
    let odslona = cel_odslony(wpis.odslona.as_deref(), head, ctx.statystyki, &sec_purpose).map(|cel| {
        let ip = match xff.filter(|x| stan.konf.ufaj_xff && !x.is_empty()) {
            Some(x) => x.split(',').next().unwrap_or("").trim().to_string(),
            None => klient.ip().to_string(),
        };
        Odslona {
            cel: cel.to_string(),
            typ: "item",
            ip,
            agent,
            referer,
        }
    });

    // 304: get_conditional_response przed kompresją (mocny ETag, Vary widoku).
    if if_none_match.is_some_and(|inm| django::pasuje_if_none_match(&inm, &etag)) {
        let mut m = Naglowki::default();
        for nazwa in ["Cache-Control", "Content-Location", "Date", "ETag", "Expires", "Last-Modified", "Vary"] {
            if let Some(w) = wpis.naglowki.get(nazwa) {
                m.ustaw(nazwa, w);
            }
        }
        if formaty {
            m.dopisz_vary(&["Accept"]);
        }
        m.ustaw("Content-Length", "0");
        m.middleware_jezyk(&jezyk);
        m.middleware_security(&ctx.naglowki_bezpieczenstwa);
        if let Some(o) = odslona {
            stan.odslony.zarejestruj(o);
        }
        return Ok(naglowki::odpowiedz(304, &m, Bytes::new(), true));
    }

    let mut m = wpis.naglowki.clone();
    let kodowanie = if wpis.flagi & SUROWA != 0 { Kodowanie::Brak } else { kodowanie };
    let tresc = match kodowanie {
        Kodowanie::Br | Kodowanie::Gzip => {
            let (tresc, nazwa) = if kodowanie == Kodowanie::Br {
                (wpis.br.clone(), "br")
            } else {
                (wpis.gzip.clone(), "gzip")
            };
            m.dopisz_vary(&["Accept-Encoding"]);
            m.ustaw("ETag", format!("W/{etag}"));
            m.ustaw("Content-Encoding", nazwa);
            tresc
        }
        Kodowanie::Brak if wpis.flagi & SUROWA != 0 => wpis.gzip.clone(),
        Kodowanie::Brak => {
            let mut surowa = Vec::new();
            flate2::read::GzDecoder::new(&wpis.gzip[..])
                .read_to_end(&mut surowa)
                .map_err(|b| {
                    warn!("wpis {klucz}: zły gzip: {b}");
                    "zły gzip we wpisie"
                })?;
            Bytes::from(surowa)
        }
    };
    m.ustaw("X-Turbo-Cache", "hit");
    if formaty {
        m.dopisz_vary(&["Accept"]);
    }
    // CommonMiddleware, JezykMiddleware, GZipMiddleware, SecurityMiddleware.
    m.ustaw("Content-Length", tresc.len().to_string());
    m.middleware_jezyk(&jezyk);
    if tresc.len() >= 200 && !m.ma("Content-Encoding") {
        m.dopisz_vary(&["Accept-Encoding"]);
    }
    m.middleware_security(&ctx.naglowki_bezpieczenstwa);

    if let Some(o) = odslona {
        stan.odslony.zarejestruj(o);
    }
    Ok(naglowki::odpowiedz(200, &m, tresc, head))
}

/// Cel odsłony do zarejestrowania (`strona_rekordu`: GET, 200 albo 304, nie
/// z wyprzedzeniem); `None` = bez odsłony. Cel ze spacją to kontener
/// (`uuid typ`), którego strony silnik nie serwuje.
fn cel_odslony<'a>(cel: Option<&'a str>, head: bool, statystyki: bool, sec_purpose: &str) -> Option<&'a str> {
    cel.filter(|c| !head && statystyki && !sec_purpose.contains("prefetch") && !c.contains(' '))
}

#[cfg(test)]
mod testy {
    use super::*;

    #[test]
    fn odslony() {
        // Ta sama decyzja dla 200 i 304 (Python: status_code in (200, 304)).
        assert_eq!(cel_odslony(Some("u"), false, true, ""), Some("u"));
        assert_eq!(cel_odslony(Some("u"), true, true, ""), None, "HEAD");
        assert_eq!(cel_odslony(Some("u"), false, false, ""), None, "statystyki wyłączone");
        assert_eq!(cel_odslony(Some("u"), false, true, "prefetch;prerender"), None);
        assert_eq!(cel_odslony(Some("u community"), false, true, ""), None);
        assert_eq!(cel_odslony(None, false, true, ""), None);
    }

    #[test]
    fn trasy() {
        assert!(trasa("/items/abc").is_some());
        assert!(trasa("/items/abc/full").is_some());
        assert!(trasa("/entities/publication/abc").is_some());
        assert!(trasa("/entities/publication/abc/full").is_some());
        assert!(trasa("/items/abc/versions").is_none());
        assert!(trasa("/items//full").is_none());
        assert!(trasa("/search").is_none());
        assert_eq!(trasa("/items/abc.md").unwrap().rozszerzenie.as_deref(), Some("md"));
    }

    #[test]
    fn klucz() {
        // hashlib.blake2b(b"abc", digest_size=16).hexdigest()
        assert_eq!(skrot("abc"), "cf4ab791c62b8d2b2109c90275287816");
    }

    #[test]
    fn uuidy() {
        let u = "0157eef4-2dc8-4ddd-8124-94cdabc15f6e";
        assert_eq!(jako_uuid(u).unwrap().to_string(), u);
        assert_eq!(jako_uuid(&u.replace('-', "")).unwrap().to_string(), u);
        assert!(jako_uuid("moj-custom-url").is_none());
    }
}
