//! Kontekst („przepis”) od Pythona: `GET /__turbo__/silnik/przepis`
//! (turbo/silnik.py; ten sam kontrakt co silnik-go, plus kilka pól tylko dla
//! silnik-rust: `przepis`, `sql`, `formaty_rekordu`, `signposting.pola/relacja`).
//!
//! Silnik pobiera go co `TURBO_SILNIK_KONTEKST_CO` sekund w tle. Kontekst
//! starszy niż `MAKS_WIEK` (Python nie odpowiada) albo z nieznaną wersją
//! kontraktu = silnik nie serwuje nic sam, wszystko idzie do Pythona.

use std::collections::HashMap;
use std::sync::{Arc, RwLock};
use std::time::{Duration, Instant};

use serde::Deserialize;
use tracing::{info, warn};

use crate::Stan;

pub const KONTRAKT: u32 = 1;
const MAKS_WIEK: Duration = Duration::from_secs(30);

/// Części klucza, które silnik umie policzyć (cache.PRZEPIS_KLUCZA).
pub const ZNANE_CZESCI: &[&str] = &[
    "widok",
    "adres",
    "jezyk",
    "hx",
    "wersja_wygladu",
    "czcionki",
    "wyglad",
    "komunikat",
    "data",
    "odcisk",
];

#[derive(Deserialize, Debug, Clone)]
pub struct Wyglad {
    pub wersja: String,
    pub przelacznik: bool,
}

#[derive(Deserialize, Debug)]
struct KomunikatSurowy {
    wersja: String,
    /// datetime.isoformat() końca odliczania (UTC) albo null.
    odliczanie_do: Option<String>,
}

#[derive(Debug)]
pub struct Komunikat {
    pub wersja: String,
    pub odliczanie_do: Option<chrono::DateTime<chrono::Utc>>,
}

#[derive(Deserialize, Debug)]
pub struct Signposting {
    pub tryb: String,
    pub sciezka: String,
    pub ui: String,
    pub limit_plikow: usize,
    pub describedby_mime: String,
    pub describedby_profil: String,
    pub mapa_typow: HashMap<String, String>,
    pub pola: Vec<String>,
    pub relacja: String,
}

#[derive(Deserialize, Debug)]
struct Surowy {
    wersja: u32,
    cache: bool,
    przepis: Vec<String>,
    widok_rekordu: String,
    wersja_wygladu: String,
    fonty: String,
    wyglad: Wyglad,
    zestawy: Option<HashMap<String, Wyglad>>,
    komunikat: Option<KomunikatSurowy>,
    jezyki: Vec<(String, String)>,
    jezyk_domyslny: String,
    strefa: String,
    dozwolone_hosty: Vec<String>,
    publiczny_url: String,
    naglowki_bezpieczenstwa: Vec<(String, String)>,
    statystyki: bool,
    formaty_rekordu: HashMap<String, String>,
    sql: HashMap<String, String>,
    signposting: Signposting,
}

/// Zapytanie psycopg (`%(nazwa)s`) zamienione na `$1, $2…` dla tokio-postgres.
#[derive(Debug)]
pub struct Zapytanie {
    pub tekst: String,
    pub parametry: Vec<String>,
}

impl Zapytanie {
    fn z_psycopg(sql: &str) -> Result<Self, String> {
        let mut tekst = String::with_capacity(sql.len());
        let mut parametry: Vec<String> = Vec::new();
        let mut reszta = sql;
        while let Some(i) = reszta.find('%') {
            tekst.push_str(&reszta[..i]);
            let po = &reszta[i + 1..];
            if let Some(po) = po.strip_prefix('%') {
                tekst.push('%');
                reszta = po;
            } else if let Some(po) = po.strip_prefix('(') {
                let koniec = po.find(")s").ok_or("niedomknięty parametr SQL")?;
                let nazwa = &po[..koniec];
                let nr = match parametry.iter().position(|p| p == nazwa) {
                    Some(n) => n + 1,
                    None => {
                        parametry.push(nazwa.to_string());
                        parametry.len()
                    }
                };
                tekst.push_str(&format!("${nr}"));
                reszta = &po[koniec + 2..];
            } else {
                return Err("nieznany znacznik % w SQL".into());
            }
        }
        tekst.push_str(reszta);
        Ok(Self { tekst, parametry })
    }
}

pub struct Kontekst {
    pub cache: bool,
    pub przepis: Vec<String>,
    pub widok_rekordu: String,
    pub wersja_wygladu: String,
    pub fonty: String,
    pub wyglad: Wyglad,
    /// Zestawy do wyboru ciasteczkiem turboTheme (TURBO_THEME_PICKER), inaczej None.
    pub zestawy: Option<HashMap<String, Wyglad>>,
    pub komunikat: Option<Komunikat>,
    /// (kod z TURBO_LANGUAGES, request.LANGUAGE_CODE)
    pub jezyki: Vec<(String, String)>,
    pub jezyk_domyslny: String,
    pub strefa: chrono_tz::Tz,
    pub dozwolone_hosty: Vec<String>,
    pub publiczny_url: bool,
    pub naglowki_bezpieczenstwa: Vec<(String, String)>,
    pub statystyki: bool,
    pub formaty_rekordu: HashMap<String, String>,
    pub odcisk: Zapytanie,
    pub po_custom_url: Zapytanie,
    pub signposting_zestaw: Zapytanie,
    pub plik_w_kilku_pakietach: Zapytanie,
    pub signposting: Signposting,
    /// Przepis zawiera tylko znane części — inaczej strony idą do Pythona.
    pub przepis_znany: bool,
}

impl Kontekst {
    fn z_json(tekst: &[u8]) -> Result<Self, String> {
        let s: Surowy = serde_json::from_slice(tekst).map_err(|b| format!("JSON: {b}"))?;
        if s.wersja != KONTRAKT {
            return Err(format!("kontrakt {} (silnik zna {KONTRAKT})", s.wersja));
        }
        let komunikat = match s.komunikat {
            None => None,
            Some(k) => Some(Komunikat {
                wersja: k.wersja,
                odliczanie_do: match k.odliczanie_do.as_deref() {
                    None | Some("") => None,
                    Some(t) => Some(
                        chrono::DateTime::parse_from_rfc3339(t)
                            .map_err(|b| format!("komunikat.odliczanie_do {t}: {b}"))?
                            .with_timezone(&chrono::Utc),
                    ),
                },
            }),
        };
        let sql = |nazwa: &str| -> Result<Zapytanie, String> {
            Zapytanie::z_psycopg(s.sql.get(nazwa).ok_or(format!("brak sql.{nazwa}"))?)
        };
        let przepis_znany = s.przepis.iter().all(|c| ZNANE_CZESCI.contains(&c.as_str()));
        if !przepis_znany {
            warn!("przepis klucza z nieznanymi częściami {:?}: strony rekordów idą do Pythona", s.przepis);
        }
        Ok(Self {
            odcisk: sql("odcisk")?,
            po_custom_url: sql("po_custom_url")?,
            signposting_zestaw: sql("signposting_zestaw")?,
            plik_w_kilku_pakietach: sql("plik_w_kilku_pakietach")?,
            strefa: s.strefa.parse().map_err(|b| format!("strefa {}: {b}", s.strefa))?,
            cache: s.cache,
            przepis: s.przepis,
            widok_rekordu: s.widok_rekordu,
            wersja_wygladu: s.wersja_wygladu,
            fonty: s.fonty,
            wyglad: s.wyglad,
            zestawy: s.zestawy,
            komunikat,
            jezyki: s.jezyki,
            jezyk_domyslny: s.jezyk_domyslny,
            dozwolone_hosty: s.dozwolone_hosty,
            publiczny_url: !s.publiczny_url.is_empty(),
            naglowki_bezpieczenstwa: s.naglowki_bezpieczenstwa,
            statystyki: s.statystyki,
            formaty_rekordu: s.formaty_rekordu,
            signposting: s.signposting,
            przepis_znany,
        })
    }
}

pub struct Zrodlo {
    biezacy: RwLock<Option<(Arc<Kontekst>, Instant)>>,
}

impl Zrodlo {
    pub fn new() -> Self {
        Self {
            biezacy: RwLock::new(None),
        }
    }

    /// Aktualny kontekst albo None (brak, za stary).
    pub fn biezacy(&self) -> Option<Arc<Kontekst>> {
        let blokada = match self.biezacy.read() {
            Ok(b) => b,
            Err(zatruta) => zatruta.into_inner(),
        };
        match blokada.as_ref() {
            Some((k, kiedy)) if kiedy.elapsed() < MAKS_WIEK => Some(k.clone()),
            _ => None,
        }
    }

    fn ustaw(&self, k: Kontekst) {
        let mut blokada = match self.biezacy.write() {
            Ok(b) => b,
            Err(zatruta) => zatruta.into_inner(),
        };
        *blokada = Some((Arc::new(k), Instant::now()));
    }
}

async fn pobierz(stan: &Stan) -> Result<Kontekst, String> {
    let adres = format!("{}/__turbo__/silnik/przepis", stan.konf.python);
    let odp = stan
        .rest
        .get(&adres)
        .send()
        .await
        .map_err(|b| format!("{adres}: {b}"))?;
    if !odp.status().is_success() {
        return Err(format!("{adres}: HTTP {}", odp.status()));
    }
    let tresc = odp.bytes().await.map_err(|b| format!("{adres}: {b}"))?;
    Kontekst::z_json(&tresc)
}

pub fn uruchom_odswiezanie(stan: Arc<Stan>) {
    tokio::spawn(async move {
        let mut poprzedni_blad = false;
        loop {
            match pobierz(&stan).await {
                Ok(k) => {
                    if poprzedni_blad || stan.kontekst.biezacy().is_none() {
                        info!("kontekst od Pythona pobrany");
                    }
                    stan.kontekst.ustaw(k);
                    poprzedni_blad = false;
                }
                Err(blad) => {
                    if !poprzedni_blad {
                        warn!("kontekst od Pythona niedostępny: {blad}");
                    }
                    poprzedni_blad = true;
                }
            }
            let co = if stan.kontekst.biezacy().is_some() {
                stan.konf.kontekst_co_s
            } else {
                1
            };
            tokio::time::sleep(Duration::from_secs(co)).await;
        }
    });
}

#[cfg(test)]
mod testy {
    use super::*;

    #[test]
    fn sql() {
        let z = Zapytanie::z_psycopg("a = %(uuid)s and b = any(%(pola)s) or c = %(uuid)s and d like 'x%%'").unwrap();
        assert_eq!(z.tekst, "a = $1 and b = any($2) or c = $1 and d like 'x%'");
        assert_eq!(z.parametry, vec!["uuid", "pola"]);
    }
}
