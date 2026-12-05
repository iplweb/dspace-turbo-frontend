"""Serwer handle Turbo odpowiada bajt w bajt jak serwer CNRI z wtyczką DSpace'a.

Wymaga dwóch działających serwerów z tym samym katalogiem kluczy:
- TURBO_HANDLE_WZORZEC=host:port  — CNRI Handle.Net 9.3.2 (obraz backendu);
- TURBO_HANDLE_TURBO=host:port    — ``manage.py serwer_handle``.
Bez nich test jest pomijany. Odpowiedzi porównujemy w całości, z podpisem
(RSA PKCS#1 v1.5 jest deterministyczny); podpis obejmuje czas wygaśnięcia,
więc parę zbieramy w tej samej sekundzie.
"""

import os
import socket

import pytest

from turbo.handle import protokol as P

WZORZEC = os.environ.get("TURBO_HANDLE_WZORZEC")
TURBO = os.environ.get("TURBO_HANDLE_TURBO")

pytestmark = pytest.mark.skipif(
    not (WZORZEC and TURBO), reason="brak TURBO_HANDLE_WZORZEC / TURBO_HANDLE_TURBO"
)


def _adres(s):
    host, port = s.rsplit(":", 1)
    return host, int(port)


def udp(adres, wiad):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(3)
        s.sendto(wiad, adres)
        czesci, dlugosc, koperty = {}, None, []
        while dlugosc is None or sum(map(len, czesci.values())) < dlugosc:
            d, _ = s.recvfrom(4096)
            k = P.Koperta.z_bajtow(d)
            koperty.append(d[:20])
            czesci[k.wiadomosc] = d[20:]
            dlugosc = k.dlugosc
        return tuple(koperty), b"".join(czesci[i] for i in sorted(czesci))


def tcp(adres, wiad):
    with socket.create_connection(adres, timeout=3) as s:
        s.sendall(wiad)
        buf = b""
        while len(buf) < 20 or len(buf) < 20 + P.Koperta.z_bajtow(buf).dlugosc:
            d = s.recv(65536)
            if not d:
                break
            buf += d
        return (buf[:20],), buf[20:]


def _wygasa(w):
    return w[16:20]


def para(transport, wiad):
    for _ in range(10):
        a = transport(_adres(WZORZEC), wiad)
        b = transport(_adres(TURBO), wiad)
        if _wygasa(a[1]) == _wygasa(b[1]):
            return a, b
    pytest.fail("nie udało się zebrać pary odpowiedzi w tej samej sekundzie")


H = b"123456789/9"
PRZYPADKI = {
    "istniejacy": {"handle": H},
    "kolekcja": {"handle": b"123456789/2"},
    "brak": {"handle": b"123456789/999999"},
    "obcy prefiks": {"handle": b"10.1000/1"},
    "NA wlasnego prefiksu": {"handle": b"0.NA/123456789"},
    "bez ukosnika": {"handle": b"123456789"},
    "pusty": {"handle": b""},
    "filtr typu": {"handle": H, "typy": [b"EMAIL"]},
    "filtr indeksu": {"handle": H, "indeksy": [1, 2]},
    "RRDG": {"handle": H, "flagi": P.F_RRDG},
    "PUBL AUTH DNRF": {"handle": H, "flagi": P.F_PUBL | P.F_AUTH | P.F_DNRF},
    "KPAL": {"handle": H, "flagi": P.F_KPAL},
    "podpis": {"handle": H, "flagi": P.F_CERT},
    "podpis RRDG": {"handle": H, "flagi": P.F_CERT | P.F_RRDG},
    "podpis brak": {"handle": b"123456789/999999", "flagi": P.F_CERT},
    "podpis obcy": {"handle": b"10.1000/1", "flagi": P.F_CERT | P.F_RRDG},
    "wersja 2.1": {"handle": H, "wersja": (2, 1), "flagi": P.F_RRDG},
    "wersja 2.6 podpis": {"handle": H, "wersja": (2, 6), "flagi": P.F_CERT},
    "wersja 2.7 podpis": {"handle": H, "wersja": (2, 7), "flagi": P.F_CERT},
    "wersja 2.10 podpis": {"handle": H, "wersja": (2, 10), "flagi": P.F_CERT},
    "sesja": {"handle": H, "sesja": 7},
    "sesja podpis": {"handle": H, "sesja": 7, "flagi": P.F_CERT},
    "utf8": {"handle": "123456789/zażółć".encode()},
}


@pytest.mark.parametrize("transport", [udp, tcp], ids=["udp", "tcp"])
@pytest.mark.parametrize("nazwa", PRZYPADKI)
def test_rozwiazanie_bajt_w_bajt(transport, nazwa):
    p = dict(PRZYPADKI[nazwa])
    handle = p.pop("handle")
    wiad = P.koduj_zadanie_rozwiazania(handle, zadanie_id=4242, **p)
    wzorzec, turbo = para(transport, wiad)
    assert turbo == wzorzec


@pytest.mark.parametrize("transport", [udp, tcp], ids=["udp", "tcp"])
@pytest.mark.parametrize("flagi", [0, P.F_CERT, P.F_CERT | P.F_RRDG])
def test_site_info_bajt_w_bajt(transport, flagi):
    wiad = P.koduj_zadanie_site_info(flagi=flagi, zadanie_id=77)
    wzorzec, turbo = para(transport, wiad)
    assert turbo == wzorzec
