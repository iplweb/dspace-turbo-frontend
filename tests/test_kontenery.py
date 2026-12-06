"""Zbiory i kolekcje: drzewo, zakładki i zakres wyszukiwania jak w REST DSpace'a."""

import re

import pytest
from django.test import Client, override_settings

from turbo import kontenery
from turbo.widocznosc import kontenery_publiczne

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


def _uuidy_rest(rest, sciezka, klucz):
    dane = rest.get(f"{sciezka}?size=100").json()
    return [o["uuid"] for o in dane.get("_embedded", {}).get(klucz, [])]


def _drzewo_rest(rest):
    """Drzewo jak buduje je community-list Angulara: top, potem dzieci."""

    def dzieci(uuid):
        return [
            (u, dzieci(u))
            for u in _uuidy_rest(
                rest, f"core/communities/{uuid}/subcommunities", "subcommunities"
            )
        ] + [
            (u, [])
            for u in _uuidy_rest(
                rest, f"core/communities/{uuid}/collections", "collections"
            )
        ]

    return [
        (u, dzieci(u))
        for u in _uuidy_rest(rest, "core/communities/search/top", "communities")
    ]


def _drzewo_turbo(wezly):
    return [(w.uuid, _drzewo_turbo(w.dzieci)) for w in wezly]


def test_drzewo_zbiorow_jak_rest(rest):
    assert _drzewo_turbo(kontenery.drzewo_zbiorow()) == _drzewo_rest(rest)


def test_lista_zbiorow_renderuje_drzewo(klient):
    html = klient.get("/community-list").content.decode()
    wszystkie = [u for u, publiczny in kontenery_publiczne().items() if publiczny]
    for uuid in wszystkie:
        assert re.search(rf'href="/(communities|collections)/{uuid}"', html), uuid


def test_kazdy_zbior_i_kolekcja_sie_renderuje(klient, rest):
    bledy = {}
    for uuid, publiczny in kontenery_publiczne().items():
        if not publiczny:
            continue
        odp = rest.get(f"core/communities/{uuid}")
        rodzaj = "communities"
        if odp.status_code == 404:
            odp, rodzaj = rest.get(f"core/collections/{uuid}"), "collections"
        nazwa = odp.json()["name"]
        strona = klient.get(f"/{rodzaj}/{uuid}")
        if strona.status_code != 200:
            bledy[uuid] = strona.status_code
        elif f"<h1>{nazwa}</h1>" not in strona.content.decode():
            bledy[uuid] = f"brak nazwy {nazwa!r}"
        # Zła ścieżka rodzaju (kolekcja pod /communities) to 404, jak w Angularze.
        inny = "collections" if rodzaj == "communities" else "communities"
        if klient.get(f"/{inny}/{uuid}").status_code != 404:
            bledy[f"{uuid} jako {inny}"] = "nie 404"
    assert bledy == {}


def _razem(html):
    m = re.search(r" of (\d+)</span>", html)
    return int(m.group(1)) if m else 0


def _uuidy_html(html):
    return re.findall(
        r'<li[^>]*>\s*(?:<img[^>]*>|<span class="bez-miniatury"[^>]*>[^<]*</span>)?'
        r'\s*<div>\s*(?:<span class="typ">[^<]*</span> )?'
        r'<a href="/(?:items|entities/[a-z]+)/([0-9a-f-]{36})"',
        html,
    )


@pytest.mark.parametrize("rodzaj", ["communities", "collections"])
def test_wyszukiwanie_w_zbiorze_jak_rest(klient, rest, rodzaj):
    """Zakładka „Szukaj”: konfiguracja community/collection, domyślnie
    sortowanie po dacie dodania malejąco, tylko rekordy (jak /search Turbo)."""
    konfiguracja = "community" if rodzaj == "communities" else "collection"
    klucz = rodzaj
    for uuid in _uuidy_rest(rest, f"core/{rodzaj}", klucz):
        dane = rest.get(
            f"discover/search/objects?scope={uuid}&configuration={konfiguracja}"
            "&dsoType=ITEM&size=10"
        ).json()["_embedded"]["searchResult"]
        html = klient.get(f"/{rodzaj}/{uuid}").content.decode()
        assert _razem(html) == dane["page"]["totalElements"], uuid
        oczekiwane = [
            o["_embedded"]["indexableObject"]["uuid"]
            for o in dane["_embedded"]["objects"]
        ]
        assert _uuidy_html(html) == oczekiwane, uuid


def test_przegladanie_w_zbiorze_jak_rest(klient, rest):
    for uuid in _uuidy_rest(rest, "core/communities", "communities"):
        dane = rest.get(f"discover/browses/author/entries?scope={uuid}&size=20").json()
        oczekiwane = [e["value"] for e in dane["_embedded"]["entries"]]
        html = klient.get(f"/communities/{uuid}/browse/author").content.decode()
        wartosci = re.findall(r'<li><a href="[^"]*\?value=[^"]*">([^<]*)</a>', html)
        assert [w.replace("&#x27;", "'").replace("&amp;", "&") for w in wartosci] == (
            oczekiwane
        ), uuid


def test_zakladka_zbiory_i_kolekcje(klient, rest):
    for uuid in _uuidy_rest(rest, "core/communities", "communities"):
        oczekiwane = _uuidy_rest(
            rest, f"core/communities/{uuid}/subcommunities", "subcommunities"
        ) + _uuidy_rest(rest, f"core/communities/{uuid}/collections", "collections")
        assert [w.uuid for w in kontenery.dzieci(uuid)] == oczekiwane
        html = klient.get(f"/communities/{uuid}/subcoms-cols").content.decode()
        assert (
            re.findall(
                r'class="typ">[^<]*</span> <a href="/(?:communities|collections)/'
                r"([0-9a-f-]{36})",
                html,
            )
            == oczekiwane
        )


def test_handle_zbioru_prowadzi_na_strone_turbo(klient):
    from turbo.baza import wiersz

    handle, uuid = wiersz(
        "select h.handle, h.resource_id from handle h where h.resource_type_id = 4"
        " limit 1"
    )
    odp = klient.get(f"/handle/{handle}", follow=True)
    assert odp.status_code == 200
    assert odp.redirect_chain == [(f"/communities/{uuid}", 301)]


@pytest.mark.parametrize(
    ("adres", "kod"),
    [
        ("/communities/create", 302),
        ("/collections/create?parent=x", 302),
        ("/communities/{zbior}/edit/metadata", 302),
        ("/communities/{zbior}/auditlogs", 302),
        ("/collections/{kolekcja}/subcoms-cols", 404),
        ("/communities/{zbior}/browse/nieistniejacy", 404),
        ("/communities/nie-uuid", 404),
        ("/communities/00000000-0000-0000-0000-000000000000", 404),
    ],
)
def test_adresy_pod_zbiorem(klient, rest, adres, kod):
    zbior = _uuidy_rest(rest, "core/communities", "communities")[0]
    kolekcja = _uuidy_rest(rest, "core/collections", "collections")[0]
    odp = klient.get(adres.format(zbior=zbior, kolekcja=kolekcja))
    assert odp.status_code == kod
    if kod == 302:
        assert odp["Location"].startswith("https://panel.test/")


def test_html_opisu_oczyszczony():
    assert kontenery.bezpieczny_html('<p onclick="x()">a<script>b</script></p>') == (
        "<p>a</p>"
    )
