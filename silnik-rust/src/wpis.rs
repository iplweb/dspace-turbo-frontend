//! Wpis cache stron w formacie turbo/cache.py (WERSJA 1):
//!
//! ```text
//! nagłówek >BBHIII: wersja, flagi, status, długości: nagłówków, br, gzip
//! nagłówki UTF-8 "Nazwa: wartość\r\n" (z X-Turbo-Odslona)
//! br, gzip  (flaga SUROWA: treść bez kompresji w miejscu gzip, br puste)
//! ```

use bytes::Bytes;

use crate::naglowki::Naglowki;

pub const WERSJA: u8 = 1;
pub const SUROWA: u8 = 1;
const ROZMIAR_NAGLOWKA: usize = 16;
pub const ODSLONA: &str = "X-Turbo-Odslona";

pub struct Wpis {
    pub flagi: u8,
    pub status: u16,
    pub naglowki: Naglowki,
    /// Cel odsłony: uuid rekordu (albo "uuid typ" kontenera).
    pub odslona: Option<String>,
    pub br: Bytes,
    pub gzip: Bytes,
}

/// None: inna wersja formatu albo uszkodzony wpis (strona idzie do Pythona,
/// który wyrenderuje ją od nowa — jak `odpowiedz_z_wpisu` zwracające None).
pub fn odczytaj(dane: Bytes) -> Option<Wpis> {
    if dane.len() < ROZMIAR_NAGLOWKA || dane[0] != WERSJA {
        return None;
    }
    let u32_z = |i: usize| u32::from_be_bytes([dane[i], dane[i + 1], dane[i + 2], dane[i + 3]]) as usize;
    let flagi = dane[1];
    let status = u16::from_be_bytes([dane[2], dane[3]]);
    let (d_nagl, d_br, d_gz) = (u32_z(4), u32_z(8), u32_z(12));
    let poczatek = ROZMIAR_NAGLOWKA.checked_add(d_nagl)?;
    let koniec = poczatek.checked_add(d_br)?.checked_add(d_gz)?;
    if koniec > dane.len() {
        return None;
    }
    let tekst = std::str::from_utf8(&dane[ROZMIAR_NAGLOWKA..poczatek]).ok()?;
    // HttpResponse() ma od początku Content-Type; zapisany go nadpisuje w miejscu.
    let mut naglowki = Naglowki(vec![(
        "Content-Type".to_string(),
        "text/html; charset=utf-8".to_string(),
    )]);
    let mut odslona = None;
    for linia in tekst.split("\r\n").filter(|l| !l.is_empty()) {
        let (nazwa, wartosc) = linia.split_once(": ").unwrap_or((linia, ""));
        if nazwa == ODSLONA {
            odslona = Some(wartosc.to_string());
        } else {
            naglowki.ustaw(nazwa, wartosc);
        }
    }
    Some(Wpis {
        flagi,
        status,
        naglowki,
        odslona,
        br: dane.slice(poczatek..poczatek + d_br),
        gzip: dane.slice(poczatek + d_br..koniec),
    })
}
