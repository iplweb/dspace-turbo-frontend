"""Wtyczki zgoda_cookies i analityka: stan zgody tylko w przeglądarce (HTML
jeden dla wszystkich), bez zgody żadnego zasobu z zewnętrznej domeny."""

import re

import pytest

from tests.test_wtyczki import _start, wlaczone

MATOMO = {
    "TURBO_ANALITYKA_MATOMO_URL": "https://matomo.example.org/",
    "TURBO_ANALITYKA_MATOMO_SITE_ID": "7",
}


def _zasoby_zewnetrzne(html):
    """Adresy innych domen, które przeglądarka pobrałaby od razu (src/href)."""
    return [
        m.group(2)
        for m in re.finditer(
            r'<(script|link|img|iframe)[^>]+(?:src|href)="([^"]+)"', html
        )
        if m.group(2).startswith(("http:", "https:", "//"))
        and not m.group(2).startswith("http://testserver/")
    ]


def test_baner_i_api_zgody_w_html():
    with wlaczone("zgoda_cookies") as klient:
        html = klient.get("/info/privacy").content.decode()
    assert 'id="zgoda"' in html and "hidden>" in html  # pokazuje go skrypt
    assert "window.turboZgoda=" in html
    assert html.index("window.turboZgoda=") < html.index("</head>")
    assert _zasoby_zewnetrzne(html) == []


def test_html_nie_zalezy_od_ciasteczka_zgody():
    """Strona z cache jest jedna: stan zgody czyta przeglądarka."""
    with wlaczone("zgoda_cookies", "analityka", **MATOMO) as klient:
        bez = klient.get("/info/privacy").content
        klient.cookies["turbo_zgoda"] = "tak"
        z = klient.get("/info/privacy").content
    assert bez == z


@pytest.mark.parametrize(
    "ustawienia, fragment",
    [
        (MATOMO, 'matomo:"https://matomo.example.org/"'),
        ({"TURBO_ANALITYKA_GA4_ID": "G-ABC123"}, 'ga4:"G\\u002DABC123"'),
        ({"TURBO_ANALITYKA_PLAUSIBLE_DOMENA": "repo.example.edu"}, "repo.example.edu"),
    ],
)
def test_analityka_tylko_po_zgodzie(ustawienia, fragment):
    with wlaczone("zgoda_cookies", "analityka", **ustawienia) as klient:
        html = klient.get("/info/privacy").content.decode()
    assert fragment in html
    assert "turboZgodaKolejka" in html and "laduj();" not in html
    assert _zasoby_zewnetrzne(html) == []


def test_analityka_bez_zgody_gdy_wlaczone_wprost():
    with wlaczone(
        "analityka",
        TURBO_ANALITYKA_BEZ_ZGODY=True,
        TURBO_ANALITYKA_PLAUSIBLE_DOMENA="repo.example.edu",
    ) as klient:
        html = klient.get("/info/privacy").content.decode()
    assert "laduj();" in html


@pytest.mark.parametrize(
    "srodowisko, komunikat",
    [
        (
            {"TURBO_WTYCZKI": "analityka", "TURBO_ANALITYKA_GA4_ID": "G-X1"},
            "włącz też wtyczkę zgoda_cookies",
        ),
        (
            {"TURBO_WTYCZKI": "zgoda_cookies,analityka"},
            "ustaw TURBO_ANALITYKA_MATOMO_URL",
        ),
        (
            {
                "TURBO_WTYCZKI": "zgoda_cookies,analityka",
                "TURBO_ANALITYKA_GA4_ID": "UA-1",
            },
            "G-XXXXXXX",
        ),
        (
            {
                "TURBO_WTYCZKI": "zgoda_cookies,analityka",
                "TURBO_ANALITYKA_MATOMO_URL": "http://m.example.org",
            },
            "z końcowym /",
        ),
    ],
)
def test_zla_konfiguracja_analityki_przy_starcie(srodowisko, komunikat):
    kod, wyjscie = _start(srodowisko)
    assert kod != 0 and komunikat in wyjscie, wyjscie
