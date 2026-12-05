"""Serwer handle bez sieci i bazy: odpowiedzi jak zapisane z serwera CNRI 9.3.2.

``tests/dane/handle_cnri.json``: żądania (hex) i odpowiedzi serwera CNRI
z wtyczką DSpace'a (TCP, bez podpisu), zebrane przy dspace.ui.url
``https://dspace-turbo-demo-1.example.com`` i prefiksie 123456789.
Pełny parytet z podpisami: ``tests/test_handle_parytet.py``.
"""

import asyncio
import json
from pathlib import Path

import pytest

from turbo.handle import protokol as P
from turbo.handle.klucze import KonfiguracjaSerwera
from turbo.handle.serwer import CacheTTL, Rozwiazywacz, SerwerHandle

ZLOTE = json.loads((Path(__file__).parent / "dane" / "handle_cnri.json").read_text())


class RozwiazywaczBezBazy(Rozwiazywacz):
    def __init__(self, istniejace):
        super().__init__(
            None,
            adres_ui="https://dspace-turbo-demo-1.example.com",
            prefiksy=["123456789"],
        )
        self.istniejace = istniejace

    async def istnieje(self, handle):
        return handle in self.istniejace


def _serwer():
    s = SerwerHandle(
        RozwiazywaczBezBazy({"123456789/9"}),
        KonfiguracjaSerwera(rekord_site=b"", numer_site=1, podpisujacy=None),
    )
    return s


@pytest.mark.parametrize("nazwa", ZLOTE)
def test_odpowiedz_jak_cnri(nazwa):
    zadanie, oczekiwana = (bytes.fromhex(x) for x in ZLOTE[nazwa])
    s = _serwer()
    wygasa = int.from_bytes(oczekiwana[P.KOPERTA + 16 : P.KOPERTA + 20], "big")
    s.zegar = lambda: wygasa - P.WAZNOSC_S
    k, w = asyncio.run(s.odpowiedz_na(zadanie))
    assert P.ramka_tcp(k, w) == oczekiwana


def test_ucieta_wiadomosc_to_blad_protokolu():
    zadanie = bytes.fromhex(ZLOTE["ok"][0])
    with pytest.raises(P.BladProtokolu):
        asyncio.run(_serwer().odpowiedz_na(zadanie[:30]))


def test_pakiety_udp_skladaja_sie_w_calosc():
    k = P.Koperta(2, 11, 0, 2, 11, 0, 5, 0, 0)
    wiad = bytes(range(256)) * 5
    pakiety = P.pakiety_udp(k, wiad)
    assert len(pakiety) == 3 and all(len(p) <= P.MAKS_UDP for p in pakiety)
    assert all(P.Koperta.z_bajtow(p).flagi & P.ENV_OBCIETA for p in pakiety)
    assert b"".join(p[P.KOPERTA :] for p in pakiety) == wiad


def test_cache_braki_krocej_niz_trafienia():
    c = CacheTTL(ttl_tak=300, ttl_nie=10)
    c.set("a", True)
    c.set("b", False)
    assert c.get("a") is True and c.get("b") is False
    assert c.d["a"][1] - c.d["b"][1] > 250
