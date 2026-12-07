//! Baza DSpace'a, tylko do odczytu, te same zapytania co Turbo (tekst SQL
//! przychodzi w kontekście od Pythona, patrz kontekst.rs).

use chrono::{DateTime, Timelike, Utc};
use deadpool_postgres::{Manager, ManagerConfig, Pool, RecyclingMethod};
use tokio_postgres::NoTls;
use tokio_postgres::types::ToSql;
use uuid::Uuid;

use crate::kontekst::Zapytanie;

pub struct Baza {
    pula: Pool,
}

/// Wiersz `signposting.SQL_ZESTAWU`.
pub struct WierszZestawu {
    pub odkrywalny: bool,
    pub orcid: Option<String>,
    pub identyfikator: Option<String>,
    pub licencja: Option<String>,
    pub typ: Option<String>,
    pub pliki: Vec<String>,
    pub stan: String,
    pub typ_encji: Option<String>,
    pub pliki_json: serde_json::Value,
}

fn env(nazwa: &str, domyslna: &str) -> String {
    std::env::var(nazwa).unwrap_or_else(|_| domyslna.to_string())
}

/// `str(datetime)` Pythona dla timestamptz w UTC (psycopg, Django z USE_TZ):
/// mikrosekundy tylko wtedy, gdy nie są zerem.
fn jak_python(t: &DateTime<Utc>) -> String {
    let us = t.nanosecond() / 1000;
    let mut s = t.format("%Y-%m-%d %H:%M:%S").to_string();
    if us != 0 {
        s.push_str(&format!(".{us:06}"));
    }
    s.push_str("+00:00");
    s
}

impl Baza {
    pub fn z_env() -> Result<Self, String> {
        let mut c = tokio_postgres::Config::new();
        let host = env("DSPACE_DB_HOST", "/var/run/postgresql");
        if host.starts_with('/') {
            c.host_path(host);
        } else {
            c.host(&host);
        }
        c.port(env("DSPACE_DB_PORT", "5432").parse().map_err(|b| format!("DSPACE_DB_PORT: {b}"))?)
            .dbname(env("DSPACE_DB_NAME", "dspace"))
            .user(env("DSPACE_DB_USER", "dspace_turbo"))
            .password(env("DSPACE_DB_PASSWORD", ""))
            // Jak Turbo: sesja tylko do odczytu, nawet gdyby rola mogła pisać.
            .options("-c default_transaction_read_only=on")
            .application_name("turbo-silnik");
        let menedzer = Manager::from_config(
            c,
            NoTls,
            ManagerConfig {
                recycling_method: RecyclingMethod::Fast,
            },
        );
        let rozmiar = env("TURBO_SILNIK_POLACZENIA", "16")
            .parse()
            .map_err(|b| format!("TURBO_SILNIK_POLACZENIA: {b}"))?;
        let pula = Pool::builder(menedzer)
            .max_size(rozmiar)
            .build()
            .map_err(|b| format!("pula bazy: {b}"))?;
        Ok(Self { pula })
    }

    async fn wiersz(
        &self,
        z: &Zapytanie,
        wartosci: &[(&str, &(dyn ToSql + Sync))],
    ) -> Result<Option<tokio_postgres::Row>, String> {
        let klient = self.pula.get().await.map_err(|b| format!("pula bazy: {b}"))?;
        // Przygotowane zapytanie na połączeniu, jak server_side_binding w Turbo.
        let zapytanie = klient
            .prepare_cached(&z.tekst)
            .await
            .map_err(|b| format!("prepare: {b}"))?;
        let mut parametry = Vec::with_capacity(z.parametry.len());
        for p in &z.parametry {
            let w = wartosci.iter().find(|(n, _)| n == p).map(|(_, w)| *w);
            parametry.push(w.ok_or(format!("SQL: nieznany parametr {p}"))?);
        }
        klient
            .query_opt(&zapytanie, &parametry)
            .await
            .map_err(|b| format!("zapytanie: {b}"))
    }

    /// `rekord.odcisk_rekordu`: "|".join(str(x) for x in wiersz) albo None.
    pub async fn odcisk(&self, z: &Zapytanie, uuid: &Uuid) -> Result<Option<String>, String> {
        let Some(w) = self.wiersz(z, &[("uuid", uuid)]).await? else {
            return Ok(None);
        };
        let zmiana: Option<DateTime<Utc>> = w.try_get(0).map_err(|b| format!("odcisk[0]: {b}"))?;
        let mut czesci = vec![zmiana.as_ref().map(jak_python).unwrap_or_else(|| "None".into())];
        for i in 1..w.len() {
            let t: Option<String> = w.try_get(i).map_err(|b| format!("odcisk[{i}]: {b}"))?;
            czesci.push(t.unwrap_or_else(|| "None".into()));
        }
        Ok(Some(czesci.join("|")))
    }

    /// `rekord.SQL_PO_CUSTOM_URL`.
    pub async fn po_custom_url(&self, z: &Zapytanie, url: &str) -> Result<Option<Uuid>, String> {
        let w = self.wiersz(z, &[("url", &url)]).await?;
        match w {
            Some(w) => Ok(Some(w.try_get(0).map_err(|b| format!("custom url: {b}"))?)),
            None => Ok(None),
        }
    }

    pub async fn zestaw(
        &self,
        z: &Zapytanie,
        uuid: &Uuid,
        pola: &Vec<String>,
        relacja: &String,
    ) -> Result<Option<WierszZestawu>, String> {
        let w = self
            .wiersz(z, &[("uuid", uuid), ("pola", pola), ("relacja", relacja)])
            .await?;
        let Some(w) = w else { return Ok(None) };
        let b = |b: tokio_postgres::Error| format!("zestaw: {b}");
        Ok(Some(WierszZestawu {
            odkrywalny: w.try_get::<_, Option<bool>>(0).map_err(b)?.unwrap_or(false),
            orcid: w.try_get(1).map_err(b)?,
            identyfikator: w.try_get(2).map_err(b)?,
            licencja: w.try_get(3).map_err(b)?,
            typ: w.try_get(4).map_err(b)?,
            pliki: w.try_get(5).map_err(b)?,
            stan: w.try_get(6).map_err(b)?,
            typ_encji: w.try_get(7).map_err(b)?,
            pliki_json: w.try_get(8).map_err(b)?,
        }))
    }

    pub async fn plik_w_kilku_pakietach(&self, z: &Zapytanie, uuid: &Uuid) -> Result<bool, String> {
        let w = self.wiersz(z, &[("uuid", uuid)]).await?;
        match w {
            Some(w) => Ok(w.try_get::<_, Option<bool>>(0).map_err(|b| format!("pakiety: {b}"))?.unwrap_or(false)),
            None => Ok(false),
        }
    }
}

#[cfg(test)]
mod testy {
    use super::*;
    use chrono::TimeZone;

    #[test]
    fn data_jak_python() {
        let t = Utc.with_ymd_and_hms(2018, 5, 16, 13, 33, 35).unwrap();
        assert_eq!(jak_python(&t), "2018-05-16 13:33:35+00:00");
        let t = t + chrono::Duration::microseconds(797000);
        assert_eq!(jak_python(&t), "2018-05-16 13:33:35.797000+00:00");
    }
}
