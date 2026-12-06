"""Wtyczka dostepnosc: widżet dostawcy z ustawień, po zgodzie."""

import json
import re

import pytest

from tests.test_wtyczki import _start, wlaczone
from tests.test_zgoda_analityka import _zasoby_zewnetrzne

SKRYPT = "https://widget.example.com/a11y.js"


def test_widzet_po_zgodzie_z_atrybutami():
    with wlaczone(
        "zgoda_cookies",
        "dostepnosc",
        TURBO_DOSTEPNOSC_SKRYPT=SKRYPT,
        TURBO_DOSTEPNOSC_ATRYBUTY='{"data-account": "</script><b>"}',
    ) as klient:
        html = klient.get("/info/privacy").content.decode()
    m = re.search(
        r'id="dostepnosc-widzet" type="application/json">(.*?)</script>', html
    )
    dane = json.loads(m.group(1))
    assert dane == {"src": SKRYPT, "atrybuty": {"data-account": "</script><b>"}}
    assert "<b>" not in html  # JSON w <script> uciekany
    assert _zasoby_zewnetrzne(html) == []
    assert "turboZgodaKolejka" in html and "laduj();" not in html


def test_bez_zgody_wprost():
    with wlaczone(
        "dostepnosc", TURBO_DOSTEPNOSC_SKRYPT=SKRYPT, TURBO_DOSTEPNOSC_BEZ_ZGODY=True
    ) as klient:
        assert "laduj();" in klient.get("/info/privacy").content.decode()


@pytest.mark.parametrize(
    "srodowisko, komunikat",
    [
        ({}, "TURBO_DOSTEPNOSC_SKRYPT"),
        ({"TURBO_DOSTEPNOSC_SKRYPT": "http://x.example/a.js"}, "https://"),
        (
            {"TURBO_DOSTEPNOSC_SKRYPT": SKRYPT, "TURBO_DOSTEPNOSC_ATRYBUTY": "{"},
            "nie JSON",
        ),
        (
            {
                "TURBO_DOSTEPNOSC_SKRYPT": SKRYPT,
                "TURBO_DOSTEPNOSC_ATRYBUTY": '{"onload": "alert(1)"}',
            },
            "onload",
        ),
    ],
)
def test_zla_konfiguracja(srodowisko, komunikat):
    kod, wyjscie = _start({"TURBO_WTYCZKI": "zgoda_cookies,dostepnosc", **srodowisko})
    assert kod != 0 and komunikat in wyjscie, wyjscie


def test_wymaga_zgody_albo_decyzji():
    kod, wyjscie = _start(
        {"TURBO_WTYCZKI": "dostepnosc", "TURBO_DOSTEPNOSC_SKRYPT": SKRYPT}
    )
    assert kod != 0 and "zgoda_cookies" in wyjscie


def test_atrybuty_userway_jak_w_forku():
    """data-widget_layout (podkreślnik) jak w userway.service.ts forka WSB-NLU."""
    from wtyczki.dostepnosc.apps import atrybuty

    dane = (
        '{"data-widget_layout": "full", "data-account": "x", "data-color": "#2C3D68"}'
    )
    assert atrybuty(dane)["data-widget_layout"] == "full"
