"""Wyszukiwarka i przeglądanie: te same wyniki co REST DSpace'a (i Angular)."""

import re
from urllib.parse import quote

import pytest
from django.test import Client, override_settings

from turbo import solr

USTAWIENIA = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": False,
    "TURBO_CACHE": False,
    "TURBO_PANEL_URL": "https://panel.test",
}

ZAPYTANIA = [
    "",
    "query=dengue",
    "query=repository%20AND%20open",
    "f.author=Simmons,%20Cameron,equals",
    "f.author=Simmons,%20Cameron,notequals",
    "f.entityType=Person,equals",
    "f.subject=repositories,equals",
    "f.has_content_in_original_bundle=true,equals",
    "f.access_status=open.access,equals",
    "f.dateIssued=%5B2010%20TO%202019%5D,equals",
    "query=dengue&f.dateIssued=%5B2010%20TO%202019%5D,equals",
]


@pytest.fixture
def klient():
    with override_settings(**USTAWIENIA):
        yield Client()


def _razem(html):
    m = re.search(r" of (\d+)</span>", html)
    return int(m.group(1)) if m else 0


def _uuidy(html):
    return re.findall(
        r'<a class="wynik-tytul" href="/(?:items|entities/[a-z]+)/([0-9a-f-]{36})"',
        html,
    )


@pytest.mark.parametrize("q", ZAPYTANIA)
def test_wyszukiwarka_jak_rest(klient, rest, q):
    dane = rest.get(f"discover/search/objects?{q}&dsoType=ITEM&size=10").json()
    strona = dane["_embedded"]["searchResult"]
    html = klient.get(f"/search?{q}").content.decode()
    assert _razem(html) == strona["page"]["totalElements"]
    oczekiwane = [
        o["_embedded"]["indexableObject"]["uuid"]
        for o in strona["_embedded"]["objects"]
    ]
    if "query=" not in q:  # przy trafności remisy w score bywają w innej kolejności
        assert _uuidy(html) == oczekiwane


def test_zakres_dat_jak_w_angularze(klient):
    """Angular pisze zakres jako f.dateIssued.min / .max."""
    a = klient.get("/search?f.dateIssued.min=2010&f.dateIssued.max=2019")
    b = klient.get("/search?f.dateIssued=%5B2010%20TO%202019%5D,equals")
    assert _razem(a.content.decode()) == _razem(b.content.decode()) > 0


def test_bledna_skladnia_nie_wywraca(klient):
    assert klient.get("/search?query=(niedomkniete").status_code == 200


def test_inna_konfiguracja_do_panelu(klient):
    odp = klient.get("/search/workspace?query=x")
    assert odp.status_code == 302
    assert odp["Location"] == "https://panel.test/search/workspace?query=x"


def test_przegladanie_autorow_jak_rest(klient, rest):
    dane = rest.get("discover/browses/author/entries?size=20").json()
    oczekiwane = [(e["value"], e["count"]) for e in dane["_embedded"]["entries"]]
    html = klient.get("/browse/author").content.decode()
    znalezione = re.findall(
        r'<a href="/browse/author\?value=[^"]*">([^<]*)</a> <span class="plakietka">(\d+)',
        html,
    )
    import html as h

    assert [(h.unescape(w), int(n)) for w, n in znalezione] == oczekiwane


@pytest.mark.parametrize("indeks", ["title", "dateissued"])
def test_przegladanie_rekordow_jak_rest(klient, rest, indeks):
    for kierunek in ("ASC", "DESC"):
        dane = rest.get(
            f"discover/browses/{indeks}/items?size=20&sort={indeks},{kierunek}"
        ).json()
        oczekiwane = [i["uuid"] for i in dane["_embedded"]["items"]]
        html = klient.get(f"/browse/{indeks}?bbm.sd={kierunek}").content.decode()
        assert _uuidy(html) == oczekiwane, kierunek
        assert _razem(html) == dane["page"]["totalElements"]


def test_rekordy_autora_jak_rest(klient, rest):
    autor = "Simmons, Cameron"
    dane = rest.get(
        f"discover/browses/author/items?filterValue={quote(autor)}&size=20"
    ).json()
    html = klient.get(f"/browse/author?value={quote(autor)}").content.decode()
    assert _razem(html) == dane["page"]["totalElements"]
    assert _uuidy(html) == [i["uuid"] for i in dane["_embedded"]["items"]]


def test_hierarchiczne_w_turbo(klient):
    """Słowniki hierarchiczne: Turbo pokazuje drzewo (test_slowniki_info.py)."""
    assert klient.get("/browse/srsc").status_code == 200


def test_fq_negacji_lokalnych_parametrow():
    f = solr.Filtr("author", "X", "notequals")
    assert solr.fq_filtra(f).startswith("*:* -_query_:")


def test_podpowiedzi_rekordy_autorzy_i_link_do_wszystkich(klient):
    html = klient.get("/__turbo__/podpowiedzi?query=simm").content.decode()
    assert "/entities/publication/" in html
    assert "/browse/author?value=Simmons%2C+Cameron" in html
    assert "/search?query=simm" in html


def test_podpowiedzi_krotki_tekst_i_zly_skladni(klient):
    assert b"<a" not in klient.get("/__turbo__/podpowiedzi?query=s").content
    assert klient.get("/__turbo__/podpowiedzi?query=(zle").status_code == 200


def test_naglowek_ma_szukajke_z_podpowiedziami(klient):
    html = klient.get("/browse/author").content.decode()
    assert 'hx-get="/__turbo__/podpowiedzi"' in html


def test_glowna_ostatnio_dodane_jak_rest(klient, rest):
    """„Recent submissions” Angulara: discover posortowany po dc.date.accessioned."""
    from django.conf import settings

    ile = settings.TURBO_HOME_RECENT
    dane = rest.get(
        f"discover/search/objects?sort=dc.date.accessioned,DESC&dsoType=ITEM&size={ile}"
    ).json()
    oczekiwane = [
        o["_embedded"]["indexableObject"]["uuid"]
        for o in dane["_embedded"]["searchResult"]["_embedded"]["objects"]
    ]
    html = klient.get("/home").content.decode()
    # Kolejność jak w REST; rekord bez skrótu (niepubliczny) by wypadł.
    sekcja = html.split('class="sekcja ostatnie"')[1]
    # Lista (wiersze wyników) albo karty i przewijany pas (osobny szablon).
    uuidy = re.findall(
        r'<a class="(?:wynik-tytul|tytul)" href="/(?:items|entities/[a-z]+)/'
        r'([0-9a-f-]{36})"',
        sekcja,
    )
    assert uuidy[:ile] == oczekiwane
