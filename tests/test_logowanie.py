"""Wtyczka logowanie: okienko „Zaloguj” w nagłówku, hasło prosto do REST."""

import re

import pytest
from django.test import Client, override_settings

from tests.test_wtyczki import USTAWIENIA, _start, wlaczone
from wtyczki.logowanie.views import sciezka_w_panelu


def _okienko(html):
    return re.search(
        r'<details class="zaloguj rozwijane logowanie".*?</details>', html, re.DOTALL
    )


def test_okienko_w_naglowku_ukryte_do_startu_skryptu():
    with wlaczone("logowanie") as klient:
        html = klient.get("/info/privacy").content.decode()
    okienko = _okienko(html).group()
    # Ukryte w HTML: pokazuje je skrypt; bez JS zostaje zwykły link do panelu.
    assert ' id="logowanie"' in okienko and " hidden>" in okienko
    assert '<a class="zaloguj" href="/login">' in html
    assert 'data-rest="/server"' in okienko
    assert 'data-panel="/__turbo__/logowanie/panel"' in okienko
    assert 'href="/register"' in okienko and 'href="/forgot"' in okienko
    assert "logowanie/logowanie.js" in html
    # Formularz nie ma adresu ani metody: hasło nigdy nie trafia do Turbo.
    assert "<form novalidate>" in okienko and "action=" not in okienko
    # Okienko w narzędziach nagłówka, tuż przed linkiem „Log in”.
    assert re.search(
        r'</details><script [^>]*logowanie\.js[^>]*></script><a class="zaloguj"', html
    )


def test_strona_to_strona_bez_wtyczki_plus_jej_fragmenty():
    with override_settings(**USTAWIENIA):
        bez = Client().get("/info/privacy").content.decode()
    with wlaczone("logowanie") as klient:
        z = klient.get("/info/privacy").content.decode()
    styl = re.search(r"<style>\.logowanie>summary.*?</style>", z, re.DOTALL).group()
    okienko = re.search(
        r'<details class="zaloguj rozwijane logowanie".*?</script>', z, re.DOTALL
    ).group()
    assert z.replace(styl, "").replace(okienko, "") == bez


def test_po_polsku_jak_w_angularze():
    with wlaczone("logowanie") as klient:
        html = klient.get("/info/privacy", HTTP_COOKIE="dsLanguage=pl").content.decode()
    okienko = _okienko(html).group()
    for tekst in (
        'placeholder="Adres e-mail"',
        'placeholder="Hasło"',
        ">Zaloguj się</button>",
        "Nie masz konta? Zarejestruj się.",
        "Nie pamiętasz hasła?",
        "Niewłaściwy adres e-mail lub hasło.",
        "<summary>Zaloguj</summary>",
    ):
        assert tekst in okienko, tekst


def test_linki_wylaczane_ustawieniami():
    with wlaczone(
        "logowanie",
        TURBO_LOGOWANIE_REJESTRACJA=False,
        TURBO_LOGOWANIE_PRZYPOMNIENIE=False,
    ) as klient:
        okienko = _okienko(klient.get("/info/privacy").content.decode()).group()
    assert "/register" not in okienko and "/forgot" not in okienko
    assert "logowanie-linki" not in okienko


@pytest.mark.parametrize(
    "nastepna, sciezka",
    [
        ("/items/abc?x=1", "/items/abc?x=1"),
        ("/", "/"),
        ("//zly.example/", "/"),
        ("https://zly.example/", "/"),
        ("/\\zly.example", "/"),
        ("/items/a\nb", "/"),
        ("/__turbo__/logowanie/panel", "/"),
        ("", "/"),
    ],
)
def test_sciezka_w_panelu(nastepna, sciezka):
    assert sciezka_w_panelu(nastepna) == sciezka


def test_przejscie_do_panelu():
    with wlaczone("logowanie") as klient:
        r = klient.get("/__turbo__/logowanie/panel", {"next": "/items/abc"})
        assert (r.status_code, r["Location"]) == (302, "https://panel.test/items/abc")
        r = klient.get("/__turbo__/logowanie/panel", {"next": "//zly.example"})
        assert r["Location"] == "https://panel.test/"
        assert (
            klient.get("/__turbo__/logowanie/panel")["Location"]
            == "https://panel.test/"
        )


@pytest.mark.parametrize(
    "rest",
    [
        "https://repo.example/server",
        "server",
        "/server/",
        "//zly.example/server",
        "/ser ver",
    ],
)
def test_zla_sciezka_rest_to_blad_przy_starcie(rest):
    kod, wyjscie = _start({"TURBO_WTYCZKI": "logowanie", "TURBO_LOGOWANIE_REST": rest})
    assert kod != 0 and "TURBO_LOGOWANIE_REST" in wyjscie, wyjscie


def test_inna_sciezka_rest():
    with wlaczone("logowanie", TURBO_LOGOWANIE_REST="/rest") as klient:
        assert 'data-rest="/rest"' in klient.get("/info/privacy").content.decode()
