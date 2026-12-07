"""Każdy szablon renderuje się (Jinja2), także gałęzie, których dane demo nie mają.

Konteksty z ``konteksty()`` używa też ``bench/parytet_szablonow.py szablony``
(porównanie z wersją sprzed przejścia na Jinja2).
"""

import datetime
import uuid
from pathlib import Path

import pytest
from django.conf import settings
from django.template.loader import render_to_string
from django.test import RequestFactory, override_settings

from turbo.metadane import Wartosc
from turbo.rekord import GrupaPowiazan, Kontener, Plik, Powiazany, Rekord, Wersja
from turbo.uklad import Sekcja
from turbo.widocznosc import StanPliku, StanRekordu, WidocznoscPliku

KATALOGI = [
    Path(settings.BASE_DIR) / "turbo" / "templates",
    Path(settings.BASE_DIR) / "templates",
]


def _wszystkie():
    return sorted(
        str(p.relative_to(k)) for k in KATALOGI for p in k.rglob("*") if p.is_file()
    )


def _u(nazwa):
    """UUID z nazwy (wtyczki pytają bazę o uuid; takich rekordów w niej nie ma)."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, nazwa))


def _md(**pola):
    return {
        p.replace("_", "."): [
            Wartosc(w, "en" if i else None, None, -1, i) for i, w in enumerate(ws)
        ]
        for p, ws in pola.items()
    }


def _plik(nazwa, stan, dostepny_od=None, rozmiar=123456, format="Adobe PDF"):
    return Plik(
        uuid=_u(nazwa),
        nazwa=nazwa,
        rozmiar=rozmiar,
        mimetype="application/pdf",
        format=format,
        opis=None,
        sekwencja=1,
        glowny=True,
        widocznosc=WidocznoscPliku(stan, dostepny_od),
        miniatura="00000000-0000-4000-8000-000000000001"
        if stan == StanPliku.PUBLICZNY
        else None,
    )


def _rekord():
    czas = datetime.datetime(2026, 3, 4, 23, 30, 5, tzinfo=datetime.UTC)
    kolekcja = Kontener(_u("k-1"), "Kolekcja <A&B>", "collections")
    return Rekord(
        uuid=_u("r-1"),
        stan=StanRekordu.PUBLICZNY,
        handle="123456789/1",
        wyszukiwalny=True,
        ostatnia_zmiana=czas,
        metadane=_md(
            dc_title=["Tytuł \"cytat\" & <znaczniki> 'apostrof'"],
            dc_contributor_author=["Kowalski, Jan", "Nowak, Anna"],
            dc_description_abstract=["Streszczenie 50% % {{ nie szablon }}"],
            dc_language=["pl"],
        ),
        pliki=[
            _plik("publiczny.pdf", StanPliku.PUBLICZNY),
            _plik("embargo.pdf", StanPliku.EMBARGO, datetime.date(2027, 5, 6)),
            _plik("zastrzezony.pdf", StanPliku.ZASTRZEZONY, format=None),
            _plik("ukryty.pdf", StanPliku.BRAK),
        ],
        powiazania=[
            GrupaPowiazan(
                "Authors",
                [
                    Powiazany(
                        _u("p-1"),
                        "Kowalski, Jan",
                        "Person",
                        "2020",
                        "/entities/person/p-1",
                    ),
                    Powiazany(
                        _u("p-2"),
                        "Nowak <Anna>",
                        "Person",
                        None,
                        "/entities/person/p-2",
                    ),
                ],
                7,
            ),
            GrupaPowiazan(
                "Projects", [Powiazany(_u("pr"), "P", None, None, "/items/pr")], 1
            ),
        ],
        kolekcje=[kolekcja],
        okruszki=[Kontener(_u("z-1"), "Zbiór", "communities"), kolekcja],
        wersje=[
            Wersja(3, 3, czas, None, False, False, None),
            Wersja(2, 2, czas, "Poprawki <b>", True, True, "/items/r-1"),
            Wersja(
                1, 1, czas - datetime.timedelta(days=400), "", False, True, "/items/r-0"
            ),
        ],
    )


def _rekord_najnowsza_z_linkiem():
    r = _rekord()
    r.wersje = [
        Wersja(3, 3, r.ostatnia_zmiana, "x", False, True, "/items/r-3"),
        Wersja(2, 2, r.ostatnia_zmiana, None, True, True, "/items/r-1"),
    ]
    return r


def _strona():
    from turbo.kontenery import StronaKontenera

    return StronaKontenera(
        uuid=_u("z-1"),
        rodzaj="communities",
        publiczny=True,
        nazwa="Zbiór & <podzbiór>",
        handle="123456789/2",
        uri="https://hdl.handle.net/123456789/2",
        logo="logo-1",
        wstep="<p>Wstęp <em>HTML</em></p>",
        nowosci="<p>Nowości</p>",
        prawa="<p>© Prawa</p>",
        okruszki=[Kontener(_u("z-0"), "Nadrzędny", "communities")],
    )


def _favicona(nazwa, rozszerzenie, szerokosc=None):
    from types import SimpleNamespace

    return SimpleNamespace(
        url=f"/__turbo__/branding/{nazwa}.abc.{rozszerzenie}",
        rozszerzenie=rozszerzenie,
        szerokosc=szerokosc,
    )


def konteksty():
    """{szablon: [(adres żądania, kontekst), ...]}: gałęzie bez danych demo."""
    rekord = _rekord()
    wspolne = {
        "rekord": rekord,
        "meta_tagi": [
            ("citation_title", rekord.nazwa),
            ("citation_author", "Kowalski, Jan"),
        ],
        "typ_rekordu": "Publication",
        "znacznik_odslony": "znacznik",
        "panel_url": "https://panel.test/items/r-1",
        "sekcje": [
            Sekcja("Abstract", ["A <b>"], "akapit"),
            Sekcja("URI", ["https://x.test/?a=1&b=2"], "link"),
            Sekcja("DOI", ["10.1/x"], "doi"),
            Sekcja(
                "License",
                [
                    ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"),
                    ("Own", None),
                ],
                "licencja",
            ),
            Sekcja(
                "Authors",
                ["Kowalski, Jan", "Nowak, Anna"],
                "inne",
                [
                    ("dc.contributor.author", w)
                    for w in rekord.metadane["dc.contributor.author"]
                ],
            ),
        ],
    }
    favicony = {
        "favicony": [
            _favicona("favicon", "svg"),
            _favicona("favicon", "ico"),
            _favicona("favicon", "png", 512),
        ],
        "favicon_warianty": {32: _favicona("f32", "png", 32)},
    }
    return {
        "turbo/rekord.html": [
            ("/items/r-1", wspolne),
            ("/items/r-1", {**wspolne, "rekord": _rekord_najnowsza_z_linkiem()}),
            ("/items/r-1", {**wspolne, **favicony}),
        ],
        "turbo/rekord_pelny.html": [("/items/r-1/full", wspolne)],
        "turbo/wycofany.html": [("/items/r-1", {"rekord": rekord})],
        "turbo/_wersje.html": [("/items/r-1", {"rekord": rekord})],
        "turbo/_wersja_uwaga.html": [
            ("/items/r-1", {"rekord": rekord}),
            ("/items/r-1", {"rekord": _rekord_najnowsza_z_linkiem()}),
        ],
        "turbo/kontener.html": [
            (
                "/communities/z-1",
                {
                    "strona": _strona(),
                    "biezaca": "subcoms-cols",
                    "zakladki": [
                        ("search", "Search", "/communities/z-1"),
                        ("subcoms-cols", "Sub", "/x"),
                    ],
                    "czesc": "turbo/_zbiory_i_kolekcje.html",
                    "dzieci": [],
                    "znacznik_odslony": "z",
                },
            )
        ],
        "turbo/base.html": [
            ("/home", favicony),
            (
                "/home",
                {"favicony": [_favicona("favicon", "png", 16)], "favicon_warianty": {}},
            ),
        ],
        "turbo/info.html": [
            (
                "/info/privacy",
                {"tytul": "Privacy", "domyslny": "turbo/info/prywatnosc_domyslna.html"},
            ),
            ("/info/privacy", {"tytul": "Privacy", "tekst": "<p>Własny tekst</p>"}),
        ],
        "turbo/przegladaj.html": [
            (
                "/browse/x",
                {"czesc": "turbo/_przegladaj_rekordy.html", "wartosc": "W & <w>"},
            )
        ],
        "turbo/home.html": [
            ("/home", {"sekcje": ["header", "search", "news", "communities"]})
        ],
        "500.html": [("/x", {})],
        "404.html": [("/x", {})],
    }


def _renderuj(szablon, adres, kontekst):
    zadanie = RequestFactory().get(adres)
    zadanie.LANGUAGE_CODE = "en"  # jak po LocaleMiddleware
    return render_to_string(szablon, kontekst, request=zadanie)


@pytest.fixture
def ustawienia():
    with override_settings(TURBO_APPEARANCE="dspace", ALLOWED_HOSTS=["testserver"]):
        yield


@pytest.mark.parametrize("szablon", _wszystkie())
def test_kazdy_szablon_sie_renderuje(ustawienia, szablon):
    for adres, kontekst in konteksty().get(szablon, [("/home", {})]):
        html = _renderuj(szablon, adres, kontekst)
        assert "{{" not in html.replace("{{ nie szablon }}", "")
        assert "{%" not in html


def test_rekord_z_plikami_i_wersjami(ustawienia):
    (adres, kontekst), *_ = konteksty()["turbo/rekord.html"]
    html = _renderuj("turbo/rekord.html", adres, kontekst)
    # Escape bajt w bajt jak w szablonach Django (&quot;, &#x27;).
    assert (
        "<h1>Tytuł &quot;cytat&quot; &amp; &lt;znaczniki&gt; &#x27;apostrof&#x27;</h1>"
        in html
    )
    assert (
        f'<a href="/bitstreams/{_u("publiczny.pdf")}/download">publiczny.pdf</a>'
        in html
    )
    assert "120.6\xa0KB · Adobe PDF" in html
    assert "available from May 6, 2027" in html
    assert "restricted access" in html
    assert "ukryty.pdf" not in html
    assert "(2 of 7)" in html
    assert '<span class="cichy">(2020)</span>' in html
    assert "Nowak &lt;Anna&gt;" in html
    # Data wersji w strefie TIME_ZONE (Europe/Warsaw), jak filtr date w Django.
    assert "<td>2026-03-05 00:30:05</td><td>Poprawki &lt;b&gt;</td>" in html
    assert "You are viewing version 2 of this item." in html
    assert '<p class="uwaga">This is not the latest version of this item.</p>' in html


def test_tlumaczenia_w_szablonach(ustawienia):
    (adres, kontekst), *_ = konteksty()["turbo/rekord.html"]
    zadanie = RequestFactory().get(adres, HTTP_COOKIE="dsLanguage=pl")
    from django.utils import translation

    with translation.override("pl"):
        html = render_to_string("turbo/rekord.html", kontekst, request=zadanie)
        html_500 = render_to_string("500.html")
    assert '<html lang="pl"' in html
    assert "(2 z 7)" in html
    assert "dostępny od 6 maja 2027" in html
    assert "Błąd serwera" in html_500


WTYCZKI = sorted(
    p.name
    for p in (Path(settings.BASE_DIR) / "wtyczki").iterdir()
    if (p / "__init__.py").is_file()
)
USTAWIENIA_WTYCZEK = {
    "TURBO_APPEARANCE": "dspace",
    "TURBO_ANALITYKA_MATOMO_URL": "https://matomo.example.edu/",
    "TURBO_ANALITYKA_MATOMO_SITE_ID": "3",
    "TURBO_ANALITYKA_GA4_ID": "G-TEST1234",
    "TURBO_DOSTEPNOSC_SKRYPT": "https://cdn.example.com/widget.js",
    "TURBO_METRYKI_PLUMX": True,
    "TURBO_CYTOWANIA_UCZELNIA": "Uczelnia & <Test>",
}


def _szablony_wtyczek():
    return sorted(
        f"{w}:{p.relative_to(k)}"
        for w in WTYCZKI
        for k in [Path(settings.BASE_DIR) / "wtyczki" / w / "templates"]
        if k.is_dir()
        for p in k.rglob("*.html")
    )


@pytest.mark.parametrize("wpis", _szablony_wtyczek())
def test_kazdy_szablon_wtyczki_sie_renderuje(wpis):
    """Szablony wtyczek (wszystkie włączone) z kontekstem strony rekordu."""
    from tests.test_wtyczki import wlaczone

    _, szablon = wpis.split(":", 1)
    (adres, kontekst), *_ = konteksty()["turbo/rekord.html"]
    kontekst = {**kontekst, "scope": "", "zapytanie": "x", "paginacja": {}}
    with wlaczone(*WTYCZKI, **USTAWIENIA_WTYCZEK):
        html = _renderuj(szablon, adres, kontekst)
        # Strona rekordu z wszystkimi slotami (każdy slot ma wtyczkę).
        rekord = _renderuj("turbo/rekord.html", adres, kontekst)
    assert "{{" not in html and "{%" not in html
    assert "{{" not in rekord.replace("{{ nie szablon }}", "")


def test_encje_jak_w_django():
    """Bajt w bajt jak szablony Django: {{ }}, zmienne w {% trans %}, |join."""
    from django.template import engines

    szablon = engines["jinja2"].from_string(
        '{{ x }}|{% trans y=x %}a {{ y }}{% endtrans %}|{{ [x, x]|join(";") }}'
        "|{{ x|safe }}"
    )
    assert szablon.render({"x": "\"'<&"}) == (
        "&quot;&#x27;&lt;&amp;|a &quot;&#x27;&lt;&amp;"
        "|&quot;&#x27;&lt;&amp;;&quot;&#x27;&lt;&amp;|\"'<&"
    )
