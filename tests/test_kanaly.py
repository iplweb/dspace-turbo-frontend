"""Wtyczka kanaly: Atom/RSS najnowszych rekordów i eksport wyników
wyszukiwania (BibTeX, RIS, CSV) z limitem."""

import csv
import io
import re
import xml.etree.ElementTree as ET

import pytest
from django.db import connection

from tests.test_cytowania import rekord
from tests.test_wtyczki import _start, wlaczone
from turbo import solr
from turbo.rekord import rekordy_z_metadanymi
from wtyczki.kanaly import views as V

ATOM = "{http://www.w3.org/2005/Atom}"


def test_rekordy_z_metadanymi_tylko_publiczne_w_kolejnosci():
    uuidy = solr.ostatnio_dodane(5)
    with connection.cursor() as k:
        k.execute("select uuid from item where withdrawn or not in_archive limit 1")
        niepubliczny = k.fetchone()
    wejscie = [*uuidy, *(str(niepubliczny[0]) for _ in [0] if niepubliczny)]
    wynik = rekordy_z_metadanymi(list(reversed(wejscie)))
    assert [r.uuid for r in wynik] == list(reversed(uuidy))
    assert all(r.metadane for r in wynik)


def test_atom_i_rss():
    with wlaczone("kanaly", TURBO_KANALY_LICZBA=3) as klient:
        atom = klient.get("/__turbo__/kanaly/atom")
        rss = klient.get("/__turbo__/kanaly/rss")
        strona = klient.get("/", follow=True).content.decode()
    assert atom["Content-Type"].startswith("application/atom+xml")
    wpisy = ET.fromstring(atom.content).findall(f"{ATOM}entry")
    assert 1 <= len(wpisy) <= 3
    assert wpisy[0].find(f"{ATOM}link").get("href").startswith("http://testserver/")
    assert rss["Content-Type"].startswith("application/rss+xml")
    assert ET.fromstring(rss.content).find("channel/item/title").text
    assert 'type="application/atom+xml"' in strona


def test_kanal_zbioru_i_zly_zakres():
    with connection.cursor() as k:
        k.execute("select uuid from community limit 1")
        zbior = k.fetchone()[0]
    with wlaczone("kanaly") as klient:
        assert klient.get(f"/__turbo__/kanaly/atom?scope={zbior}").status_code == 200
        assert klient.get("/__turbo__/kanaly/atom?scope=nie-uuid").status_code == 404
        strona = klient.get(f"/communities/{zbior}").content.decode()
    assert f"/__turbo__/kanaly/atom?scope={zbior}" in strona


def test_eksport_z_wyszukiwarki_z_limitem():
    with wlaczone("kanaly", TURBO_KANALY_EKSPORT_MAKS=2) as klient:
        html = klient.get("/search?query=*").content.decode()
        bib = klient.get("/__turbo__/kanaly/eksport.bib?query=*")
        ris = klient.get("/__turbo__/kanaly/eksport.ris?query=*")
        tabela = klient.get("/__turbo__/kanaly/eksport.csv?query=*")
        zly = klient.get("/__turbo__/kanaly/eksport.xls?query=*")
    assert "/__turbo__/kanaly/eksport.bib?query=" in html
    assert len(re.findall(r"^@\w+\{", bib.content.decode(), re.MULTILINE)) == 2
    assert bib["X-Turbo-Eksport"].startswith("2/")
    assert ris.content.decode().count("ER  -") == 2
    wiersze = list(csv.reader(io.StringIO(tabela.content.decode().lstrip("﻿"))))
    assert wiersze[0][:3] == ["url", "uri", "title"] and len(wiersze) == 3
    assert zly.status_code == 404


def test_klucze_bibtex_unikalne_i_csv_bez_formul():
    a = rekord(dc_title="A", dc_contributor_author="Nowak, Jan", dc_date_issued="2020")
    pary = [(a, V.C.rekord_csl(a))] * 3
    klucze = re.findall(r"^@\w+\{([^,]+),", V._bibtex(pary), re.MULTILINE)
    assert klucze == ["Nowak2020", "Nowak2020a", "Nowak2020b"]
    assert V._komorka("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert V._komorka("Zwykły") == "Zwykły"


@pytest.mark.parametrize("wartosc", ["0", "101"])
def test_zla_liczba_w_kanale(wartosc):
    kod, wyjscie = _start({"TURBO_WTYCZKI": "kanaly", "TURBO_KANALY_LICZBA": wartosc})
    assert kod != 0 and "TURBO_KANALY_LICZBA" in wyjscie


@pytest.mark.parametrize(
    "maks, tekst",
    [(1, "pierwszy wynik"), (3, "pierwsze 3 wyniki"), (500, "pierwszych 500 wyników")],
)
def test_odmiana_limitu_eksportu(maks, tekst):
    with wlaczone("kanaly", TURBO_KANALY_EKSPORT_MAKS=maks) as klient:
        html = klient.get(
            "/search?query=*", HTTP_COOKIE="dsLanguage=pl", HTTP_ACCEPT_LANGUAGE="pl"
        ).content.decode()
    assert tekst in html
