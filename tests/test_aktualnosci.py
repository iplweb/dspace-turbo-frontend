"""Aktualności (dspace.cms.news): parsowanie, kolejność, czyszczenie, strony."""

import json
import re

import httpx
import pytest
from django.conf import settings
from django.core.cache import cache
from django.test import Client, override_settings

from turbo import aktualnosci as A

USTAWIENIA = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": False,
    "TURBO_CACHE": False,
    "TURBO_PANEL_URL": "https://panel.test",
}


def _wartosc(**pola):
    dane = {
        "id": "abc123",
        "title": "Tytuł",
        "date": "2026-12-05",
        "html": "<p>Treść</p>",
        "lang": "",
        "pinned": False,
        "hidden": False,
        "slug": "tytul",
    } | pola
    return json.dumps(dane)


def test_parsowanie_jak_news_model():
    assert A.parsuj(_wartosc()).slug == "tytul"
    assert A.parsuj(_wartosc(slug="", title="Łódź i Kraków: nowości")).slug == (
        "lodz-i-krakow-nowosci"
    )
    for zle in (
        _wartosc(date="2026-02-30"),
        _wartosc(id="z spacją"),
        _wartosc(title=" "),
        _wartosc(slug="Duże"),
        _wartosc(lang="polski"),
        "nie json",
        "[]",
    ):
        assert A.parsuj(zle) is None


def test_kolejnosc_przypiete_potem_najnowsze():
    lista = [
        A.parsuj(_wartosc(id="a", slug="a", title="B", date="2026-01-01")),
        A.parsuj(_wartosc(id="b", slug="b", title="A", date="2026-03-01")),
        A.parsuj(_wartosc(id="c", slug="c", title="C", date="2025-01-01", pinned=True)),
        A.parsuj(_wartosc(id="d", slug="d", title="A", date="2026-01-01")),
    ]
    assert [a.id for a in A.posortuj(lista)] == ["c", "b", "d", "a"]


def test_zajawka_i_tekst():
    html = "<p>" + "słowo " * 60 + "</p><script>alert(1)</script>"
    z = A.zajawka(html)
    assert z.endswith("…") and len(z) <= 221 and "alert" not in z
    assert A.zajawka("<p>Krótko.</p>") == "Krótko."


def test_czyszczenie_html():
    brudny = (
        '<h1>Nagłówek</h1><p onclick="x()" style="color:red">a</p>'
        '<script>zle()</script><a href="javascript:alert(1)">j</a>'
        '<a href="https://example.org" target="_blank">e</a>'
        '<img src="data:image/png;base64,AAA"><img src="/obraz.png" alt="o">'
        "<iframe src=x></iframe><!-- k -->"
    )
    czysty = A.oczysc(brudny)
    assert "<h2>Nagłówek</h2>" in czysty
    assert "onclick" not in czysty and "style" not in czysty
    assert "zle()" not in czysty and "javascript" not in czysty
    assert 'rel="noopener noreferrer"' in czysty
    assert "data:" not in czysty and 'src="/obraz.png"' in czysty
    assert "iframe" not in czysty and "<!--" not in czysty


def test_strony_i_404():
    lista = [A.parsuj(_wartosc(id=f"i{n}", slug=f"s{n}")) for n in range(23)]
    assert A.strona(lista, 3)[1:] == (3, 3) and len(A.strona(lista, 3)[0]) == 3
    assert A.strona(lista, 99)[1] == 3 and A.strona([], 1)[2] == 1


def test_zgodnosc_z_rest(rest):
    """Te same aktualności co w REST (obiekt Site), w tej samej kolejności."""
    site = rest.get("core/sites").json()["_embedded"]["sites"][0]
    wartosci = [m["value"] for m in site["metadata"].get(A.POLE, [])]
    z_rest = [a for w in wartosci if (a := A.parsuj(w))]
    assert [a.id for a in A.wszystkie()] == [a.id for a in z_rest]


def test_zgodnosc_z_angularem():
    """/news Angulara (SSR) ma te same tytuły w tej samej kolejności."""
    widoczne = A.widoczne("en")
    if not widoczne:
        pytest.skip("brak aktualności w bazie")
    try:
        html = httpx.get(
            f"{settings.TURBO_PANEL_URL.rstrip('/')}/news",
            cookies={"dsLanguage": "en"},
            timeout=30,
            verify=False,
        ).text
    except httpx.HTTPError as blad:
        pytest.skip(f"panel niedostępny: {blad}")
    pozycje = [html.find(f">{a.title}<") for a in widoczne[:10]]
    assert -1 not in pozycje and pozycje == sorted(pozycje)


@pytest.fixture
def klient():
    cache.clear()
    with override_settings(**USTAWIENIA):
        yield Client()


def test_strony_aktualnosci(klient):
    html = klient.get("/news").content.decode()
    assert "<h1>News</h1>" in html
    widoczne = A.widoczne("en")
    for a in widoczne[:10]:
        assert a.sciezka in html
    if widoczne:
        a = widoczne[0]
        html = klient.get(a.sciezka).content.decode()
        assert f"<title>{a.title} · " in html
        assert '<meta property="og:type" content="article">' in html
        assert f'content="{a.date}"' in html
    assert klient.get("/news/nie-ma-takiej").status_code == 404
    assert klient.get("/news?page=abc").status_code == 200


def test_ukryta_i_w_innym_jezyku_to_404(klient, monkeypatch):
    lista = [
        A.parsuj(_wartosc(id="u", slug="ukryta", hidden=True)),
        A.parsuj(_wartosc(id="p", slug="po-polsku", lang="pl")),
    ]
    monkeypatch.setattr(A, "wszystkie", lambda: lista)
    assert klient.get("/news/ukryta").status_code == 404
    assert klient.get("/news/po-polsku").status_code == 404
    klient.cookies["dsLanguage"] = "pl"
    odp = klient.get("/news/po-polsku")
    assert odp.status_code == 200 and "Aktualności" in odp.content.decode()
    assert re.search(r"5 grudnia 2026", odp.content.decode())
