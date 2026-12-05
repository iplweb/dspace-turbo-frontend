"""Statystyki odsłon: te same liczby co REST /api/statistics/usagereports."""

import re

import pytest
from django.test import Client, override_settings

from turbo import statystyki
from turbo.views_statystyki import _obiekt

USTAWIENIA = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": False,
    "TURBO_CACHE": False,
    "TURBO_PANEL_URL": "https://panel.test",
}

RODZAJE_REST = {
    statystyki.ITEM: "items",
    statystyki.COLLECTION: "collections",
    statystyki.COMMUNITY: "communities",
}


@pytest.fixture
def klient():
    with override_settings(**USTAWIENIA):
        yield Client()


def _raporty_rest(rest, rodzaj, uuid):
    adres = f"{rest.baza}/api/core/{rodzaj}/{uuid}"
    dane = rest.get(f"statistics/usagereports/search/object?uri={adres}").json()
    return {r["report-type"]: r["points"] for r in dane["_embedded"]["usagereports"]}


def _obiekty_z_odslonami(rest):
    """Obiekty, które mają odsłony w rdzeniu statistics, plus po jednym bez."""
    wynik = []
    for typ in (statystyki.ITEM, statystyki.COLLECTION, statystyki.COMMUNITY):
        ids = [i for i, _ in statystyki._faseta(f"type:{typ}", "id", 5)]
        for uuid in ids:
            if (obj := _obiekt(typ, uuid)) is not None:
                wynik.append(obj)
    # Rekordy z pobranymi plikami (raport TotalDownloads).
    for uuid, _ in statystyki._faseta(f"type:{statystyki.BITSTREAM}", "owningItem", 5):
        if (obj := _obiekt(statystyki.ITEM, uuid)) is not None:
            wynik.append(obj)
    assert wynik, "rdzeń statistics nie ma odsłon: test niczego nie sprawdza"
    return wynik


def _porownaj(obj, rest):
    oczekiwane = _raporty_rest(rest, RODZAJE_REST[obj.typ], obj.uuid)
    turbo = {r.typ: r for r in statystyki.raporty(obj)}
    assert set(turbo) == set(oczekiwane), obj
    assert [(p.id, p.odslony) for p in turbo["TotalVisits"].punkty] == [
        (p["id"], p["values"]["views"]) for p in oczekiwane["TotalVisits"]
    ], obj
    # Miesiące: Turbo podpisuje po polsku, porównujemy kolejność i liczby.
    assert [p.odslony for p in turbo["TotalVisitsPerMonth"].punkty] == [
        p["values"]["views"] for p in oczekiwane["TotalVisitsPerMonth"]
    ], obj
    for typ in ("TotalDownloads", "TopCountries", "TopCities"):
        if typ not in oczekiwane:
            continue
        # Kraj: REST zamienia nazwę z powrotem na kod (id), miasto: id = nazwa.
        rest_punkty = [(p["id"], p["values"]["views"]) for p in oczekiwane[typ]]
        assert [(p.id, p.odslony) for p in turbo[typ].punkty] == rest_punkty, (
            obj,
            typ,
        )
    if "TotalDownloads" in oczekiwane:
        assert [p.etykieta for p in turbo["TotalDownloads"].punkty] == [
            p["label"] for p in oczekiwane["TotalDownloads"]
        ]
    return turbo


def test_pobrania_sprawdzone_na_danych(rest):
    """Choć jeden rekord z pobraniem, inaczej porównanie pobrań jest puste."""
    pobrania = [
        _porownaj(obj, rest)["TotalDownloads"].punkty
        for obj in _obiekty_z_odslonami(rest)
        if obj.typ == statystyki.ITEM
    ]
    assert any(pobrania)


def test_raporty_jak_rest(rest):
    for obj in _obiekty_z_odslonami(rest):
        _porownaj(obj, rest)


def test_strona_witryny_jak_rest(klient, rest):
    site = rest.get("core/sites").json()["_embedded"]["sites"][0]["uuid"]
    adres = f"{rest.baza}/api/core/sites/{site}"
    dane = rest.get(f"statistics/usagereports/search/object?uri={adres}").json()
    punkty = next(
        r["points"]
        for r in dane["_embedded"]["usagereports"]
        if r["report-type"] == "TotalVisits"
    )
    html = klient.get("/statistics").content.decode()
    liczby = [int(n) for n in re.findall(r"</th><td>(\d+)</td>", html)]
    assert liczby == [p["values"]["views"] for p in punkty]


def test_strony_statystyk_renderuja_sie(klient):
    obj = _obiekt(
        statystyki.ITEM, statystyki._faseta(f"type:{statystyki.ITEM}", "id", 1)[0][0]
    )
    html = klient.get(f"/statistics/items/{obj.uuid}").content.decode()
    assert f"<h1>Statystyki: {obj.nazwa}</h1>" in html
    assert "Wszystkie odsłony" in html


def test_tylko_dla_administratora_idzie_do_panelu(klient):
    with override_settings(DSPACE_STATYSTYKI_TYLKO_ADMIN=True):
        odp = klient.get("/statistics")
    assert odp.status_code == 302
    assert odp["Location"] == "https://panel.test/statistics"


def test_nieznany_obiekt_404(klient):
    zero = "00000000-0000-0000-0000-000000000000"
    assert klient.get(f"/statistics/items/{zero}").status_code == 404
    assert klient.get(f"/statistics/communities/{zero}").status_code == 404


def test_filtr_pakietow_jak_w_dspace():
    with override_settings(DSPACE_STATYSTYKI_PAKIETY=["ORIGINAL", "TEXT"]):
        oczekiwany = "-(bundleName:[* TO *]-bundleName:ORIGINAL AND -bundleName:TEXT)"
        assert ("fq", oczekiwany) in statystyki._filtry()
