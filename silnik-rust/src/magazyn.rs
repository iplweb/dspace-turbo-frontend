//! Magazyn stron: ten sam Redis albo memcached co Turbo (`TURBO_CACHE_URL`),
//! tylko odczyt. Format wartości: wpis.rs (turbo/cache.py).

use std::sync::Mutex;
use std::time::Duration;

use bytes::Bytes;
use redis::aio::ConnectionManager;
use tokio::io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader};
use tokio::net::TcpStream;

const LIMIT_CZASU: Duration = Duration::from_millis(500);

pub enum Magazyn {
    Redis(ConnectionManager),
    Memcached(Memcached),
}

impl Magazyn {
    pub async fn polacz(url: &str) -> Result<Self, String> {
        let u = url::Url::parse(url).map_err(|b| format!("TURBO_CACHE_URL: {b}"))?;
        match u.scheme() {
            "redis" | "rediss" | "unix" => {
                let klient = redis::Client::open(url).map_err(|b| format!("Redis: {b}"))?;
                let cfg = redis::aio::ConnectionManagerConfig::new()
                    .set_connection_timeout(LIMIT_CZASU)
                    .set_response_timeout(LIMIT_CZASU);
                let m = ConnectionManager::new_with_config(klient, cfg)
                    .await
                    .map_err(|b| format!("Redis: {b}"))?;
                Ok(Self::Redis(m))
            }
            "memcached" => {
                // Jeden serwer; HashClient pymemcache rozkłada klucze po swojemu.
                let serwery: Vec<&str> = url
                    .trim_start_matches("memcached://")
                    .split(',')
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                    .collect();
                match serwery.as_slice() {
                    [jeden] => Ok(Self::Memcached(Memcached::new(jeden))),
                    _ => Err("memcached: silnik obsługuje jeden serwer".into()),
                }
            }
            inny => Err(format!("TURBO_CACHE_URL: nieznany schemat {inny}")),
        }
    }

    /// Wpis spod klucza; błąd magazynu = brak (strona pójdzie do Pythona),
    /// jak w turbo/magazyn.py — wywołujący loguje.
    pub async fn pobierz(&self, klucz: &str) -> Result<Option<Bytes>, String> {
        match self {
            Self::Redis(m) => {
                let mut m = m.clone();
                let wynik: Option<Vec<u8>> = redis::cmd("GET")
                    .arg(klucz)
                    .query_async(&mut m)
                    .await
                    .map_err(|b| format!("Redis GET: {b}"))?;
                Ok(wynik.map(Bytes::from))
            }
            Self::Memcached(m) => m.get(klucz).await,
        }
    }
}

/// Minimalny klient memcached (protokół tekstowy, samo `get`) z pulą połączeń.
pub struct Memcached {
    adres: String,
    wolne: Mutex<Vec<BufReader<TcpStream>>>,
}

impl Memcached {
    fn new(adres: &str) -> Self {
        Self {
            adres: adres.to_string(),
            wolne: Mutex::new(Vec::new()),
        }
    }

    fn wez(&self) -> Option<BufReader<TcpStream>> {
        match self.wolne.lock() {
            Ok(mut w) => w.pop(),
            Err(z) => z.into_inner().pop(),
        }
    }

    fn oddaj(&self, p: BufReader<TcpStream>) {
        match self.wolne.lock() {
            Ok(mut w) => w.push(p),
            Err(z) => z.into_inner().push(p),
        }
    }

    pub async fn get(&self, klucz: &str) -> Result<Option<Bytes>, String> {
        let mut p = match self.wez() {
            Some(p) => p,
            None => {
                let g = tokio::time::timeout(LIMIT_CZASU, TcpStream::connect(&self.adres))
                    .await
                    .map_err(|_| "memcached: limit czasu połączenia".to_string())?
                    .map_err(|b| format!("memcached: {b}"))?;
                g.set_nodelay(true).map_err(|b| format!("memcached: {b}"))?;
                BufReader::new(g)
            }
        };
        // Przy błędzie połączenie przepada (nie wraca do puli).
        let wynik = tokio::time::timeout(LIMIT_CZASU, Self::zapytaj(&mut p, klucz))
            .await
            .map_err(|_| "memcached: limit czasu".to_string())??;
        self.oddaj(p);
        Ok(wynik)
    }

    async fn zapytaj(p: &mut BufReader<TcpStream>, klucz: &str) -> Result<Option<Bytes>, String> {
        let b = |b: std::io::Error| format!("memcached: {b}");
        p.get_mut()
            .write_all(format!("get {klucz}\r\n").as_bytes())
            .await
            .map_err(b)?;
        let mut linia = String::new();
        p.read_line(&mut linia).await.map_err(b)?;
        if linia == "END\r\n" {
            return Ok(None);
        }
        // VALUE <klucz> <flagi> <bajty>
        let dlugosc: usize = linia
            .strip_prefix("VALUE ")
            .and_then(|r| r.trim_end().rsplit(' ').next())
            .and_then(|n| n.parse().ok())
            .ok_or_else(|| format!("memcached: nieoczekiwana odpowiedź {linia:?}"))?;
        let mut dane = vec![0u8; dlugosc + 2];
        p.read_exact(&mut dane).await.map_err(b)?;
        dane.truncate(dlugosc);
        linia.clear();
        p.read_line(&mut linia).await.map_err(b)?;
        if linia != "END\r\n" {
            return Err(format!("memcached: brak END ({linia:?})"));
        }
        Ok(Some(Bytes::from(dane)))
    }
}
