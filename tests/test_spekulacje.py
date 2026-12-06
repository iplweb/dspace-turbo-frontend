"""Speculation Rules: reguły w stronie i odsłony stron renderowanych z wyprzedzeniem."""

import json
import re

import pytest
from django.test import Client, override_settings

from turbo import rest, spekulacje
from turbo.widocznosc import StanRekordu, stany_rekordow

USTAWIENIA = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": True,
    "TURBO_CACHE": False,
    "TURBO_SPEKULACJE": "moderate",
    "TURBO_PANEL_URL": "https://panel.test",
}


@pytest.fixture
def odslony(monkeypatch):
    wyslane = []
    monkeypatch.setattr(
        rest,
        "zarejestruj_odslone",
        lambda request, cel, typ="item", referer=None: wyslane.append(
            (str(cel), typ, referer)
        ),
    )
    return wyslane


@pytest.fixture
def klient():
    spekulacje._reguly.cache_clear()
    with override_settings(**USTAWIENIA):
        yield Client()
    spekulacje._reguly.cache_clear()


@pytest.fixture
def rekord():
    return next(u for u, s in stany_rekordow().items() if s == StanRekordu.PUBLICZNY)


def _reguly(html):
    m = re.search(r'<script type="speculationrules">(.*?)</script>', html, re.S)
    assert m, "brak reguł w stronie"
    return json.loads(m.group(1))


def test_reguly_w_stronie(klient, rekord):
    html = klient.get(f"/items/{rekord}", follow=True).content.decode()
    regula = _reguly(html)["prerender"][0]
    assert regula["eagerness"] == "moderate"
    warunki = regula["where"]["and"]
    wykluczone = warunki[1]["not"]["href_matches"]
    assert "/bitstreams/*" in wykluczone
    assert "/login" in wykluczone and "/admin/*" in wykluczone
    # Strony, które Turbo obsługuje sam, zostają.
    assert not {"/communities/*", "/collections/*", "/statistics/*"} & set(wykluczone)


def test_wylaczone(klient, rekord):
    with override_settings(TURBO_SPEKULACJE=""):
        html = klient.get(f"/items/{rekord}", follow=True).content.decode()
    assert "speculationrules" not in html
    assert 'name="turbo-odslona"' not in html
    assert "prerenderingchange" not in html


def test_zwykle_wejscie_liczy_odslone(klient, odslony, rekord):
    klient.get(f"/items/{rekord}", follow=True)
    assert [o[0] for o in odslony] == [rekord]


def test_prerender_nie_liczy_odslony_a_znacznik_tak(klient, odslony, rekord):
    odp = klient.get(
        f"/items/{rekord}", follow=True, headers={"Sec-Purpose": "prefetch;prerender"}
    )
    assert odslony == []
    znacznik = re.search(
        r'<meta name="turbo-odslona" content="([^"]+)">', odp.content.decode()
    ).group(1)
    odp = klient.post(
        "/__turbo__/odslona", {"z": znacznik, "r": "https://google.com/"}
    )
    assert odp.status_code == 204
    assert odslony == [(rekord, "item", "https://google.com/")]


def test_podrobiony_znacznik(klient, odslony):
    assert klient.post("/__turbo__/odslona", {"z": "x:y"}).status_code == 400
    obcy = spekulacje.signing.dumps(["abc", "item"], salt="inna")
    assert klient.post("/__turbo__/odslona", {"z": obcy}).status_code == 400
    zly_typ = spekulacje.signing.dumps(["abc", "bitstream"], salt=spekulacje.SOL)
    assert klient.post("/__turbo__/odslona", {"z": zly_typ}).status_code == 400
    assert klient.get("/__turbo__/odslona").status_code == 405
    assert odslony == []
