"""Język interfejsu: wybór jak w dspace-angular, osobny cache dla każdego języka."""

import pytest
from django.core.cache import cache
from django.test import Client, RequestFactory, override_settings

from turbo.jezyk import jezyk_z_zadania
from turbo.widocznosc import StanRekordu, stany_rekordow

USTAWIENIA = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": False,
    "TURBO_CACHE": False,
    "TURBO_PANEL_URL": "https://panel.test",
}


@pytest.fixture
def klient():
    with override_settings(**USTAWIENIA):
        yield Client()


def _jezyk(**naglowki):
    return jezyk_z_zadania(RequestFactory().get("/home", **naglowki))


@pytest.mark.parametrize(
    ("naglowki", "oczekiwany"),
    [
        ({}, "en"),
        ({"HTTP_ACCEPT_LANGUAGE": "pl"}, "pl"),
        ({"HTTP_ACCEPT_LANGUAGE": "pl-PL,pl;q=0.9,en;q=0.8"}, "pl"),
        ({"HTTP_ACCEPT_LANGUAGE": "de-DE,de;q=0.9,pl;q=0.5"}, "pl"),
        ({"HTTP_ACCEPT_LANGUAGE": "de, fr;q=0.5"}, "en"),
        ({"HTTP_ACCEPT_LANGUAGE": "en;q=0.4, pl;q=0.8"}, "pl"),
        # Ciasteczko Angulara wygrywa z przeglądarką.
        ({"HTTP_COOKIE": "dsLanguage=en", "HTTP_ACCEPT_LANGUAGE": "pl"}, "en"),
        ({"HTTP_COOKIE": "dsLanguage=pl", "HTTP_ACCEPT_LANGUAGE": "en"}, "pl"),
        # Wartość zapisana jako JSON (cudzysłowy) też działa.
        ({"HTTP_COOKIE": 'dsLanguage="pl"'}, "pl"),
        # Język spoza TURBO_LANGUAGES w ciasteczku: jak bez ciasteczka.
        ({"HTTP_COOKIE": "dsLanguage=de", "HTTP_ACCEPT_LANGUAGE": "pl"}, "pl"),
        ({"HTTP_COOKIE": "dsLanguage=de"}, "en"),
    ],
)
def test_wybor_jezyka(naglowki, oczekiwany):
    assert _jezyk(**naglowki) == oczekiwany


@override_settings(TURBO_LANGUAGES=["pl", "en"], LANGUAGE_CODE="pl")
def test_domyslny_to_pierwszy_z_listy():
    assert _jezyk(HTTP_ACCEPT_LANGUAGE="de") == "pl"


def test_html_lang_vary_i_przelacznik(klient):
    odp = klient.get("/home", HTTP_ACCEPT_LANGUAGE="pl")
    html = odp.content.decode()
    assert '<html lang="pl"' in html
    assert "Najnowsze publikacje" in html
    assert {"Cookie", "Accept-Language"} <= {v.strip() for v in odp["Vary"].split(",")}
    assert odp["Content-Language"] == "pl"
    assert 'action="/__turbo__/jezyk"' in html
    assert 'value="en"' in html and 'value="pl"' in html

    html = klient.get("/home").content.decode()
    assert '<html lang="en"' in html
    assert "Recent Submissions" in html


def test_bez_przelacznika_przy_jednym_jezyku(klient):
    with override_settings(TURBO_LANGUAGES=["en"], LANGUAGES=[("en", "English")]):
        html = klient.get("/home").content.decode()
    assert 'action="/__turbo__/jezyk"' not in html


def test_przelaczenie_ustawia_ciasteczko_i_wraca(klient):
    odp = klient.post("/__turbo__/jezyk", {"language": "pl", "next": "/search?x=1"})
    assert odp.status_code == 303
    assert odp["Location"] == "/search?x=1"
    ciastko = odp.cookies["dsLanguage"]
    assert ciastko.value == "pl"
    assert ciastko["path"] == "/"
    assert not ciastko["httponly"]  # Angular czyta je z JS
    assert "Szukaj" in klient.get("/search").content.decode()


def test_przelaczenie_nie_przekierowuje_na_zewnatrz(klient):
    odp = klient.post(
        "/__turbo__/jezyk", {"language": "xx", "next": "https://zly.example/"}
    )
    assert odp["Location"] == "/home"
    assert "dsLanguage" not in odp.cookies
    assert klient.get("/__turbo__/jezyk").status_code == 405


def _publiczny_rekord():
    return next(u for u, s in stany_rekordow().items() if s == StanRekordu.PUBLICZNY)


@pytest.mark.parametrize(
    ("jezyk", "teksty"),
    [
        ("en", ["Files", "See also", "Full item page", "Open in the panel"]),
        ("pl", ["Zobacz też", "Pełny rekord", "Otwórz w panelu"]),
    ],
)
def test_rekord_po_angielsku_i_po_polsku(klient, jezyk, teksty):
    klient.cookies["dsLanguage"] = jezyk
    odp = klient.get(f"/items/{_publiczny_rekord()}", follow=True)
    html = odp.content.decode()
    assert f'<html lang="{jezyk}"' in html
    for tekst in teksty:
        if tekst == "Files" and 'class="pliki"' not in html:
            continue
        assert tekst in html


@pytest.mark.parametrize(
    ("jezyk", "teksty"),
    [
        ("en", ["Item Type", "Most Relevant", "Sort", " of "]),
        ("pl", ["Typ pozycji", "Najbardziej trafne", "Sortuj", " z "]),
    ],
)
def test_wyszukiwarka_po_angielsku_i_po_polsku(klient, jezyk, teksty):
    klient.cookies["dsLanguage"] = jezyk
    html = klient.get("/search").content.decode()
    for tekst in teksty:
        assert tekst in html


def test_cache_osobno_dla_kazdego_jezyka(klient):
    cache.clear()
    with override_settings(TURBO_CACHE=True):
        en1 = klient.get("/search?query=dengue")
        en2 = klient.get("/search?query=dengue")
        pl1 = klient.get("/search?query=dengue", HTTP_ACCEPT_LANGUAGE="pl")
        pl2 = klient.get("/search?query=dengue", HTTP_ACCEPT_LANGUAGE="pl")
        klient.cookies["dsLanguage"] = "pl"
        pl3 = klient.get("/search?query=dengue")
    assert en1["X-Turbo-Cache"] == "miss" and en2["X-Turbo-Cache"] == "hit"
    assert pl1["X-Turbo-Cache"] == "miss" and pl2["X-Turbo-Cache"] == "hit"
    assert pl3["X-Turbo-Cache"] == "hit"
    assert en1["ETag"] != pl1["ETag"]
    assert "Sortuj" in pl3.content.decode() and "Sortuj" not in en2.content.decode()
    assert "Cookie" in en2["Vary"]


def test_podpowiedzi_osobno_dla_kazdego_jezyka(klient):
    cache.clear()
    with override_settings(TURBO_CACHE=True):
        en = klient.get("/__turbo__/podpowiedzi?query=zzzzqqq", HTTP_HX_REQUEST="true")
        pl = klient.get(
            "/__turbo__/podpowiedzi?query=zzzzqqq",
            HTTP_HX_REQUEST="true",
            HTTP_ACCEPT_LANGUAGE="pl",
        )
    assert "No results for" in en.content.decode()
    assert "Brak wyników dla" in pl.content.decode()
