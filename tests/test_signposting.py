"""Signposting z bazy (turbo/signposting.py) = Signposting z REST DSpace'a.

Parytet: dla KAŻDEGO rekordu w bazie linki z bazy muszą być takie same jak
z ``/server/signposting/links/<uuid>`` (href, rel, type, profile i kolejność).
Przypadków, których nie ma w danych demo (ORCID autora, licencja, limit
plików, rekord nieodkrywalny), pilnują testy składania linków na wierszach
przygotowanych ręcznie — według kodu procesorów DSpace'a 10.
"""

import pytest
from django.test import Client, override_settings

from turbo import rest as rest_module
from turbo import signposting
from turbo.signposting import formatuj, linki, typ_schema_org, wczytaj_properties
from turbo.widocznosc import StanRekordu, stany_rekordow

from .test_parytet_rest import _rownolegle

UI = "https://ui.test"
U = "11111111-2222-3333-4444-555555555555"
PLIK = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

USTAWIENIA = {
    "DSPACE_UI_URL": UI,
    "DSPACE_SIGNPOSTING_PATH": "signposting",
    "DSPACE_SIGNPOSTING_LIMIT_PLIKOW": 10,
    "DSPACE_SIGNPOSTING_DESCRIBEDBY_MIME": "application/vnd.datacite.datacite+xml",
    "DSPACE_SIGNPOSTING_DESCRIBEDBY_PROFILE": "",
}

LINKSET = [
    (f"{UI}/signposting/linksets/{U}", "linkset", "application/linkset", None),
    (
        f"{UI}/signposting/linksets/{U}/json",
        "linkset",
        "application/linkset+json",
        None,
    ),
]
DESCRIBEDBY = (
    f"{UI}/signposting/describedby/{U}",
    "describedby",
    "application/vnd.datacite.datacite+xml",
    None,
)


# --- parytet z REST -----------------------------------------------------------


def test_parytet_kazdego_rekordu(rest):
    stany = stany_rekordow()
    publiczne = [u for u, s in stany.items() if s == StanRekordu.PUBLICZNY]
    if not publiczne:
        pytest.skip("brak publicznych rekordów w bazie")
    z_rest = _rownolegle(rest_module.linki_signpostingu, list(stany))
    z_bazy = {u: signposting.linki_rekordu(u) for u in publiczne}
    rozne = {
        u: {"baza": z_bazy[u], "rest": z_rest[u]}
        for u in publiczne
        if z_bazy[u] != z_rest[u]
    }
    assert rozne == {}
    # Strona niepublicznego rekordu nagłówka nie dostaje (404, 410, panel),
    # a REST też go dla nich nie daje.
    niepubliczne = {u: z_rest[u] for u in stany if u not in publiczne}
    assert {u: l for u, l in niepubliczne.items() if l is not None} == {}


@pytest.fixture
def klient():
    with override_settings(ALLOWED_HOSTS=["testserver"], TURBO_CACHE=False):
        yield Client()


def _publiczny_z_plikiem():
    for u, s in stany_rekordow().items():
        if s == StanRekordu.PUBLICZNY and any(
            rel == "item" for _, rel, _, _ in signposting.linki_rekordu(u) or ()
        ):
            return u
    pytest.skip("brak publicznego rekordu z plikiem")


@pytest.mark.parametrize("tryb", ["baza", "rest"])
def test_naglowek_strony_rekordu(rest, klient, tryb):
    u = _publiczny_z_plikiem()
    with override_settings(TURBO_SIGNPOSTING=tryb):
        odp = klient.get(f"/items/{u}", follow=True)
    assert odp.status_code == 200
    assert odp["Link"] == formatuj(rest_module.linki_signpostingu(u))


def test_wylaczony_signposting_bez_naglowka(klient):
    u = _publiczny_z_plikiem()
    with override_settings(TURBO_SIGNPOSTING="0"):
        odp = klient.get(f"/items/{u}", follow=True)
    assert odp.status_code == 200
    assert "Link" not in odp


# --- składanie linków (przypadki spoza danych demo) ----------------------------


@pytest.fixture
def ustawienia():
    with override_settings(**USTAWIENIA):
        yield


def _wiersz(**zmiany):
    w = {
        "wyszukiwalny": True,
        "orcid": None,
        "identyfikator": None,
        "licencja": None,
        "typ": None,
        "pliki": [],
    }
    w.update(zmiany)
    return tuple(w.values())


def test_minimalny_rekord(ustawienia):
    assert linki(U, _wiersz()) == [
        DESCRIBEDBY,
        *LINKSET,
        ("https://schema.org/AboutPage", "type", None, None),
    ]


def test_wszystkie_procesory_w_kolejnosci_klas(ustawienia):
    """Author, ContentBitstreams, Describedby, Identifier, License, Linkset, Type."""
    wynik = linki(
        U,
        _wiersz(
            orcid="0000-0002-1825-0097",
            identyfikator="https://hdl.handle.net/123456789/1",
            licencja="http://creativecommons.org/licenses/by/4.0/",
            typ="Article",
            pliki=[f"{PLIK} application/pdf", f"{PLIK} "],
        ),
    )
    assert wynik == [
        ("http://orcid.org/0000-0002-1825-0097", "author", None, None),
        (f"{UI}/bitstreams/{PLIK}/download", "item", "application/pdf", None),
        (f"{UI}/bitstreams/{PLIK}/download", "item", "", None),
        DESCRIBEDBY,
        ("https://hdl.handle.net/123456789/1", "cite-as", None, None),
        ("http://creativecommons.org/licenses/by/4.0/", "license", None, None),
        *LINKSET,
        ("https://schema.org/AboutPage", "type", None, None),
        ("https://schema.org/ScholarlyArticle", "type", None, None),
    ]


def test_limit_plikow_zostawia_tylko_linkset(ustawienia):
    pliki = [f"{PLIK} application/pdf"] * 10
    assert linki(U, _wiersz(orcid="x", typ="Article", pliki=pliki)) == LINKSET
    assert len(linki(U, _wiersz(pliki=pliki[:9]))) == 9 + 4


def test_nieodkrywalny_i_brak_rekordu(ustawienia):
    assert linki(U, _wiersz(wyszukiwalny=False)) is None
    assert linki(U, None) is None
    assert formatuj(None) is None


def test_puste_wartosci_jak_w_dspace(ustawienia):
    """isNotBlank dla ORCID, licencji i typu; cite-as tylko nonNull."""
    wynik = linki(U, _wiersz(orcid=" ", licencja="", typ=" ", identyfikator=""))
    assert ("", "cite-as", None, None) in wynik
    assert [r for _, r, _, _ in wynik].count("type") == 1
    assert "author" not in [r for _, r, _, _ in wynik]
    assert "license" not in [r for _, r, _, _ in wynik]


def test_profil_describedby(ustawienia):
    with override_settings(
        DSPACE_SIGNPOSTING_DESCRIBEDBY_PROFILE="http://datacite.org/schema/kernel-4"
    ):
        wynik = linki(U, _wiersz())
    assert wynik[0][3] == "http://datacite.org/schema/kernel-4"
    assert formatuj(wynik[:1]) == (
        f'<{UI}/signposting/describedby/{U}>; rel="describedby"; '
        'type="application/vnd.datacite.datacite+xml"; '
        'profile="http://datacite.org/schema/kernel-4"'
    )


def test_typ_schema_org(monkeypatch):
    assert typ_schema_org("Book chapter") == "https://schema.org/Chapter"
    assert typ_schema_org("Journal Article") == "https://schema.org/CreativeWork"
    # Pusta wartość w mapie: SimpleMapConverter zwraca sam klucz.
    monkeypatch.setattr(signposting, "mapa_typow", lambda: {"Pusty": ""})
    assert typ_schema_org("Pusty") == "Pusty"


def test_plik_properties_jak_java():
    tekst = (
        "# komentarz\n"
        "! też komentarz\n"
        "Book\\ chapter = https://schema.org/Chapter\n"
        "Image,\\ 3-D=https://schema.org/3DModel\n"
        "Za\\u017c\\u00f3\\u0142\\u0107: x\n"
        "Dlugi = a\\\n"
        "    b\n"
        "Pusty\n"
    )
    assert wczytaj_properties(tekst) == {
        "Book chapter": "https://schema.org/Chapter",
        "Image, 3-D": "https://schema.org/3DModel",
        "Zażółć": "x",
        "Dlugi": "ab",
        "Pusty": "",
    }
