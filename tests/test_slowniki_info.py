"""Przeglądanie hierarchiczne (/browse/srsc) i strony /info/*."""

import html as html_mod
import re

import pytest
from django.test import Client, override_settings

from turbo import slowniki, solr
from turbo.baza import id_pola, wiersze
from turbo.views_info import SQL_TEKST_SITE, tekst_site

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


def _hierarchiczne():
    return [
        i
        for i in solr.konfiguracja().indeksy.values()
        if i.rodzaj == "hierarchicalBrowse"
    ]


def test_drzewo_slownika_jak_rest(rest):
    for indeks in _hierarchiczne():
        drzewo = slowniki._wczytaj(indeks.slownik)
        top = rest.get(
            "submission/vocabularyEntryDetails/search/top"
            f"?vocabulary={indeks.slownik}&size=1000"
        ).json()["_embedded"]["vocabularyEntryDetails"]
        assert [(w.id, w.wartosc) for w in drzewo] == [
            (e["id"], e["value"]) for e in top
        ]
        pierwszy = next(w for w in drzewo if w.dzieci)
        dzieci = rest.get(
            f"submission/vocabularyEntryDetails/{pierwszy.id}/children?size=1000"
        ).json()["_embedded"]["children"]
        assert [(w.id, w.wartosc) for w in pierwszy.dzieci] == [
            (e["id"], e["value"]) for e in dzieci
        ]


def test_przegladanie_hierarchiczne_daje_filtry_wyszukiwarki(klient):
    for indeks in _hierarchiczne():
        html = klient.get(f"/browse/{indeks.id}").content.decode()
        assert '<form class="drzewo" action="/search" method="get">' in html
        wartosci = re.findall(
            rf'name="f\.{indeks.faseta}" value="([^"]*),equals"', html
        )

        def policz(ws):
            return sum(1 + policz(w.dzieci) for w in ws)

        assert len(wartosci) == policz(slowniki.drzewo(indeks.slownik))
        assert "::" in html_mod.unescape(" ".join(wartosci))


def test_przegladanie_hierarchiczne_w_zbiorze_ma_zakres(klient):
    from turbo.baza import wiersz

    (uuid,) = wiersz("select uuid from community limit 1")
    for indeks in _hierarchiczne():
        html = klient.get(f"/communities/{uuid}/browse/{indeks.id}").content.decode()
        assert f'<input type="hidden" name="scope" value="{uuid}">' in html


def _pola_site(pole):
    return {j: v for j, v in wiersze(SQL_TEKST_SITE.format(pole=id_pola(f"'{pole}'")))}


@pytest.mark.parametrize(
    ("adres", "pole", "domyslny"),
    [
        ("/info/privacy", "dspace.cms.privacy-statement", "Children under the age"),
        ("/info/end-user-agreement", "dc.rights", "Agreement to terms"),
    ],
)
def test_strony_info(klient, adres, pole, domyslny):
    html = klient.get(adres).content.decode()
    teksty = _pola_site(pole)
    if teksty:
        # Język czytelnika (domyślnie en), potem en — jak Angular.
        oczekiwany = tekst_site(pole, "en")
        assert oczekiwany and oczekiwany in html
        po_polsku = klient.get(adres, HTTP_COOKIE="dsLanguage=pl").content.decode()
        assert tekst_site(pole, "pl") in po_polsku
    else:
        assert domyslny in html


def test_info_bez_metadanych_pokazuje_tekst_domyslny(klient):
    assert tekst_site("dc.nieistniejace", "pl") == ""


def test_formularz_uwag_w_panelu(klient):
    odp = klient.get("/info/feedback")
    assert odp["Location"] == "https://panel.test/info/feedback"
