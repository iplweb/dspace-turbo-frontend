//! Odpowiedniki fragmentów Django i Turbo, od których zależy klucz cache
//! i nagłówki odpowiedzi. Zasada: gdy wejście jest nietypowe i nie ma
//! pewności, że wynik byłby identyczny z Pythonem, funkcja zwraca `None`,
//! a silnik oddaje żądanie Pythonowi (to zawsze jest poprawne).

use std::collections::HashMap;
use std::sync::LazyLock;

use regex::Regex;

/// Nagłówek żądania jako tekst; `Err(())` = podany kilka razy albo nie-ASCII
/// (gunicorn skleja powtórzenia przecinkiem, Django dekoduje latin-1 —
/// takich żądań silnik nie zgaduje).
pub fn naglowek<'a>(h: &'a hyper::HeaderMap, nazwa: &str) -> Result<Option<&'a str>, ()> {
    let mut wartosci = h.get_all(nazwa).iter();
    let Some(pierwsza) = wartosci.next() else {
        return Ok(None);
    };
    if wartosci.next().is_some() {
        return Err(());
    }
    let tekst = pierwsza.to_str().map_err(|_| ())?;
    Ok(Some(tekst))
}

// --- ciasteczka (django.http.cookie.parse_cookie) ---------------------------

pub fn ciasteczka(naglowek: Option<&str>) -> Option<HashMap<String, String>> {
    let mut wynik = HashMap::new();
    let Some(tekst) = naglowek else {
        return Some(wynik);
    };
    for kawalek in tekst.split(';') {
        let (k, v) = match kawalek.split_once('=') {
            Some((k, v)) => (k, v),
            None => ("", kawalek),
        };
        let (k, v) = (k.trim(), v.trim());
        if k.is_empty() && v.is_empty() {
            continue;
        }
        // http.cookies._unquote: wartość w cudzysłowie z escape'ami — rzadkie.
        let v = if v.len() >= 2 && v.starts_with('"') && v.ends_with('"') {
            let srodek = &v[1..v.len() - 1];
            if srodek.contains('\\') {
                return None;
            }
            srodek
        } else {
            v
        };
        wynik.insert(k.to_string(), v.to_string());
    }
    Some(wynik)
}

// --- język (turbo/jezyk.py + parse_accept_lang_header) -----------------------

static JEZYK_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(
        r"([A-Za-z]{1,8}(?:-[A-Za-z0-9]{1,8})*|\*)(?:\s*;\s*q=(0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?))?(?:\s*,\s*|$)",
    )
    .expect("stałe wyrażenie")
});

/// `_parse_accept_lang_header`: lista (język, q) od najwyższego q;
/// błąd formatu = pusta lista (jak w Django).
fn jezyki_accept(tekst: &str) -> Vec<(String, f64)> {
    let tekst = tekst.to_lowercase();
    let mut wynik = Vec::new();
    let mut koniec = 0;
    for m in JEZYK_RE.captures_iter(&tekst) {
        let calosc = m.get(0).expect("grupa 0 zawsze jest");
        if calosc.start() != koniec {
            return Vec::new();
        }
        koniec = calosc.end();
        let q = match m.get(2) {
            Some(q) => match q.as_str().parse::<f64>() {
                Ok(q) => q,
                Err(_) => return Vec::new(),
            },
            None => 1.0,
        };
        wynik.push((m[1].to_string(), q));
    }
    if koniec != tekst.len() {
        return Vec::new();
    }
    // sort(reverse=True) w Pythonie jest stabilny.
    wynik.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));
    wynik
}

/// `parse_accept_lang_header` z limitem długości (LANGUAGE_CODE_MAX_LENGTH).
fn parse_accept_lang(tekst: &str) -> Option<Vec<(String, f64)>> {
    if !tekst.is_ascii() {
        return None; // len() w Pythonie liczy znaki, nie bajty
    }
    const MAKS: usize = 500;
    if tekst.len() <= MAKS {
        return Some(jezyki_accept(tekst));
    }
    match tekst[..MAKS].rfind(',') {
        Some(i) if i > 0 => Some(jezyki_accept(&tekst[..i])),
        _ => Some(Vec::new()),
    }
}

/// `_dopasuj`: (kod z TURBO_LANGUAGES, request.LANGUAGE_CODE) albo None.
fn dopasuj<'a>(kod: &str, wlaczone: &'a [(String, String)]) -> Option<&'a String> {
    let kod = kod.trim().trim_matches('"').to_lowercase().replace('_', "-");
    wlaczone.iter().find(|(w, _)| w.to_lowercase() == kod).map(|(_, j)| j)
}

/// `request.LANGUAGE_CODE` (jezyk_z_zadania + translation.get_language,
/// które zwraca kod małymi literami).
pub fn jezyk(
    ciasteczka: &HashMap<String, String>,
    accept_language: Option<&str>,
    wlaczone: &[(String, String)],
    domyslny: &str,
) -> Option<String> {
    if let Some(c) = ciasteczka.get("dsLanguage") {
        if let Some(j) = dopasuj(c, wlaczone) {
            return Some(j.clone());
        }
    }
    for (kod, _) in parse_accept_lang(accept_language.unwrap_or(""))? {
        if kod == "*" {
            continue;
        }
        let glowny = kod.split('-').next().unwrap_or("");
        if let Some(j) = dopasuj(&kod, wlaczone).or_else(|| dopasuj(glowny, wlaczone)) {
            return Some(j.clone());
        }
    }
    Some(domyslny.to_string())
}

// --- Host (HttpRequest.get_host, ALLOWED_HOSTS) ---------------------------------

static HOST_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"^([a-z0-9.-]+|\[[a-f0-9]*:[a-f0-9.:]+\])(?::([0-9]+))?$").expect("stałe wyrażenie")
});

/// Czy Django przyjmie ten Host (inaczej DisallowedHost → 400 od Pythona).
pub fn host_dozwolony(host: Option<&str>, dozwolone: &[String]) -> bool {
    let Some(host) = host else { return false };
    let host = host.to_lowercase();
    let Some(m) = HOST_RE.captures(&host) else { return false };
    let domena = m[1].trim_end_matches('.');
    if domena.is_empty() {
        return false;
    }
    dozwolone.iter().any(|w| {
        let w = w.to_lowercase();
        w == "*"
            || (w.starts_with('.') && (domena.ends_with(&w) || domena == &w[1..]))
            || w == domena
    })
}

// --- Accept-Encoding ---------------------------------------------------------

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Kodowanie {
    Br,
    Gzip,
    Brak,
}

/// `turbo.cache.akceptowane`; `None` dla wartości q, których float()
/// Pythona i Rust mogłyby odczytać różnie.
pub fn akceptowane(naglowek: Option<&str>) -> Option<Kodowanie> {
    let Some(tekst) = naglowek.filter(|t| !t.is_empty()) else {
        return Some(Kodowanie::Brak);
    };
    let mut jakosci: HashMap<String, f64> = HashMap::new();
    for czesc in tekst.to_lowercase().split(',') {
        let (nazwa, parametry) = czesc.split_once(';').unwrap_or((czesc, ""));
        let parametry = parametry.trim();
        let mut q = 1.0;
        if let Some(wartosc) = parametry.strip_prefix("q=") {
            let wartosc = wartosc.trim();
            if wartosc.contains('_') {
                return None;
            }
            q = wartosc.parse::<f64>().unwrap_or(0.0);
        }
        jakosci.insert(nazwa.trim().to_string(), q);
    }
    let gwiazdka = jakosci.get("*").copied().unwrap_or(0.0);
    if jakosci.get("br").copied().unwrap_or(gwiazdka) > 0.0 {
        return Some(Kodowanie::Br);
    }
    let gzip = jakosci
        .get("gzip")
        .or_else(|| jakosci.get("x-gzip"))
        .copied()
        .unwrap_or(gwiazdka);
    Some(if gzip > 0.0 {
        Kodowanie::Gzip
    } else {
        Kodowanie::Brak
    })
}

static GZIP_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"\bgzip\b").expect("stałe wyrażenie"));

/// `re_accepts_gzip` z GZipMiddleware.
pub fn gzip_middleware(naglowek: Option<&str>) -> bool {
    GZIP_RE.is_match(naglowek.unwrap_or(""))
}

// --- ETag (parse_etags, _if_none_match_passes) --------------------------------

/// Czy If-None-Match pasuje do ETagu (wtedy 304).
pub fn pasuje_if_none_match(naglowek: &str, etag: &str) -> bool {
    let etagi: Vec<&str> = if naglowek.trim() == "*" {
        vec!["*"]
    } else {
        naglowek
            .split(',')
            .map(str::trim)
            .filter(|e| {
                let e = e.strip_prefix("W/").unwrap_or(e);
                e.len() >= 2 && e.starts_with('"') && e.ends_with('"') && !e[1..e.len() - 1].contains('"')
            })
            .collect()
    };
    if etagi.is_empty() {
        return false;
    }
    if etagi == ["*"] {
        return true;
    }
    // str.strip("W/") zdejmuje znaki W i / z obu końców.
    let obetnij = |e: &str| e.trim_matches(|z| z == 'W' || z == '/').to_string();
    let cel = obetnij(etag);
    etagi.iter().any(|e| obetnij(e) == cel)
}

// --- Accept (django.http.request.MediaType) ----------------------------------

#[derive(Debug, Clone)]
struct Typ {
    glowny: String,
    pod: String,
    q: f64,
}

impl Typ {
    fn specyficznosc(&self) -> u8 {
        if self.glowny == "*" {
            0
        } else if self.pod == "*" {
            1
        } else {
            2 // bez parametrów (inne parametry niż q → None wyżej)
        }
    }

    /// MediaType.match: `self` to typ oferowany (bez parametrów).
    fn pasuje(&self, inny: &Typ) -> bool {
        if self.glowny.is_empty() || self.pod.is_empty() || inny.glowny.is_empty() || inny.pod.is_empty() {
            return false;
        }
        for (a, b) in [(&self.glowny, &inny.glowny), (&self.pod, &inny.pod)] {
            if a != b && a != "*" && b != "*" {
                return false;
            }
        }
        true
    }
}

static Q_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^(0(\.[0-9]{0,3})?|1(\.0{0,3})?)$").expect("stałe wyrażenie"));

fn typ(tekst: &str) -> Option<Typ> {
    let (pelny, parametry) = match tekst.split_once(';') {
        Some((p, r)) => (p, Some(r)),
        None => (tekst, None),
    };
    let pelny = pelny.trim().to_lowercase();
    let mut q = 1.0;
    if let Some(parametry) = parametry {
        // Tylko „;q=liczba”; inne parametry i cudzysłowy parsuje email.Message
        // — takie Accept oddajemy Pythonowi.
        let mut czesci = parametry.split(';');
        let jedyny = czesci.next()?.trim();
        if czesci.next().is_some() {
            return None;
        }
        let (nazwa, wartosc) = jedyny.split_once('=')?;
        if !nazwa.trim().eq_ignore_ascii_case("q") {
            return None;
        }
        let wartosc = wartosc.trim();
        if !Q_RE.is_match(wartosc) {
            return None;
        }
        q = wartosc.parse().ok()?;
    }
    if pelny.contains(|z: char| z == '"' || z == '\\' || z.is_whitespace()) {
        return None;
    }
    let (glowny, pod) = pelny.split_once('/').unwrap_or((&pelny, ""));
    Some(Typ {
        glowny: glowny.to_string(),
        pod: pod.to_string(),
        q,
    })
}

/// Zaakceptowane typy z nagłówka Accept, jak `HttpRequest.accepted_types`.
pub struct Accept {
    wg_jakosci: Vec<Typ>,
    wg_pierwszenstwa: Vec<Typ>,
}

impl Accept {
    pub fn z_naglowka(naglowek: Option<&str>) -> Option<Self> {
        let tekst = naglowek.unwrap_or("*/*");
        if !tekst.is_ascii() {
            return None;
        }
        let mut typy = Vec::new();
        for kawalek in tekst.split(',') {
            if kawalek.trim().is_empty() {
                continue;
            }
            let t = typ(kawalek)?;
            if t.q != 0.0 {
                typy.push(t);
            }
        }
        let klucz = |t: &Typ| (t.q, t.specyficznosc());
        let mut wg_jakosci = typy.clone();
        wg_jakosci.sort_by(|a, b| klucz(b).partial_cmp(&klucz(a)).unwrap_or(std::cmp::Ordering::Equal));
        let mut wg_pierwszenstwa = wg_jakosci.clone();
        let klucz2 = |t: &Typ| (t.specyficznosc(), t.q);
        wg_pierwszenstwa
            .sort_by(|a, b| klucz2(b).partial_cmp(&klucz2(a)).unwrap_or(std::cmp::Ordering::Equal));
        Some(Self {
            wg_jakosci,
            wg_pierwszenstwa,
        })
    }

    /// Indeks w `wg_pierwszenstwa` typu, który najlepiej pasuje (accepted_type).
    fn zaakceptowany(&self, oferowany: &str) -> Option<usize> {
        let o = typ(oferowany)?;
        self.wg_pierwszenstwa.iter().position(|a| o.pasuje(a))
    }

    pub fn akceptuje(&self, oferowany: &str) -> bool {
        self.zaakceptowany(oferowany).is_some()
    }

    /// `get_preferred_type`.
    pub fn preferowany<'a>(&self, oferowane: &[&'a str]) -> Option<&'a str> {
        if oferowane.is_empty() || self.wg_jakosci.is_empty() {
            return None;
        }
        let mut najlepszy: Option<(usize, &'a str)> = None;
        for o in oferowane {
            let Some(i) = self.zaakceptowany(o) else {
                continue;
            };
            let a = &self.wg_pierwszenstwa[i];
            // accepted_types.index(a): pierwszy równy element (dataclass-owo:
            // MediaType nie ma __eq__, więc to tożsamość obiektu — ten sam
            // obiekt jest w obu listach, szukamy go po pozycji).
            let pozycja = self
                .wg_jakosci
                .iter()
                .position(|t| std::ptr::eq(t, a) || (t.glowny == a.glowny && t.pod == a.pod && t.q == a.q))
                .unwrap_or(usize::MAX);
            if najlepszy.is_none_or(|(p, _)| pozycja < p) {
                najlepszy = Some((pozycja, o));
            }
        }
        najlepszy.map(|(_, o)| o)
    }
}

// --- adres (request.get_full_path) ----------------------------------------------

/// Ścieżka i query, gdy `get_full_path()` Django da dokładnie ten sam tekst
/// (escape_uri_path i iri_to_uri nic nie zmieniają). Inaczej `None`.
pub fn pelny_adres(sciezka: &str, query: Option<&str>) -> Option<String> {
    let bezpieczny_w_sciezce = |z: char| z.is_ascii_alphanumeric() || "/:@&+$,-_.!~*'()".contains(z);
    if !sciezka.chars().all(bezpieczny_w_sciezce) {
        return None;
    }
    match query {
        None | Some("") => Some(sciezka.to_string()),
        Some(q) => {
            let bezpieczny_w_query =
                |z: char| z.is_ascii_alphanumeric() || "-._~/#%[]=:;$&()+,!?*@'".contains(z);
            if !q.chars().all(bezpieczny_w_query) {
                return None;
            }
            Some(format!("{sciezka}?{q}"))
        }
    }
}

#[cfg(test)]
mod testy {
    use super::*;

    #[test]
    fn jezyki() {
        let w = vec![("en".to_string(), "en".to_string()), ("pl".to_string(), "pl".to_string())];
        let c = HashMap::new();
        assert_eq!(jezyk(&c, Some("pl-PL,pl;q=0.9,en;q=0.8"), &w, "en").as_deref(), Some("pl"));
        assert_eq!(jezyk(&c, Some("de, en;q=0.5"), &w, "en").as_deref(), Some("en"));
        assert_eq!(jezyk(&c, Some("de;q=0.9, pl;q=1"), &w, "en").as_deref(), Some("pl"));
        assert_eq!(jezyk(&c, Some("pl;;"), &w, "en").as_deref(), Some("en"));
        let mut c = HashMap::new();
        c.insert("dsLanguage".to_string(), "\"PL\"".to_string());
        assert_eq!(jezyk(&c, Some("en"), &w, "en").as_deref(), Some("pl"));
    }

    #[test]
    fn hosty() {
        let d = vec!["localhost".to_string(), ".example.org".to_string()];
        assert!(host_dozwolony(Some("localhost:8350"), &d));
        assert!(host_dozwolony(Some("a.example.org"), &d));
        assert!(host_dozwolony(Some("example.org"), &d));
        assert!(!host_dozwolony(Some("evil.com"), &d));
        assert!(!host_dozwolony(None, &d));
    }

    #[test]
    fn kodowania() {
        assert_eq!(akceptowane(Some("gzip, deflate, br, zstd")), Some(Kodowanie::Br));
        assert_eq!(akceptowane(Some("gzip;q=0, br;q=0")), Some(Kodowanie::Brak));
        assert_eq!(akceptowane(Some("*")), Some(Kodowanie::Br));
        assert_eq!(akceptowane(Some("x-gzip")), Some(Kodowanie::Gzip));
        assert_eq!(akceptowane(None), Some(Kodowanie::Brak));
    }

    #[test]
    fn etagi() {
        assert!(pasuje_if_none_match("\"abc\"", "\"abc\""));
        assert!(pasuje_if_none_match("W/\"abc\"", "\"abc\""));
        assert!(pasuje_if_none_match("*", "\"abc\""));
        assert!(!pasuje_if_none_match("\"x\", junk", "\"abc\""));
    }

    #[test]
    fn accept() {
        let a = Accept::z_naglowka(Some("application/linkset+json")).unwrap();
        assert!(!a.akceptuje("application/linkset"));
        let a = Accept::z_naglowka(None).unwrap();
        assert!(a.akceptuje("application/linkset"));
        assert_eq!(a.preferowany(&["application/json", "application/hal+json"]), Some("application/json"));
        let a = Accept::z_naglowka(Some("application/hal+json, application/json;q=0.5")).unwrap();
        assert_eq!(a.preferowany(&["application/json", "application/hal+json"]), Some("application/hal+json"));
    }
}
