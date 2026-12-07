"""Wtyczka dane_strukturalne: schema.org JSON-LD na stronie rekordu, z polami
wymaganymi przez Google dla danego typu."""

import json
import re

import pytest
from django.db import connection

from tests.test_cytowania import rekord
from tests.test_wtyczki import wlaczone
from turbo.rekord import Plik
from turbo.widocznosc import StanPliku, WidocznoscPliku
from wtyczki.dane_strukturalne import jsonld as J


def adres(sciezka):
    return "https://repo.test" + sciezka


def plik(nazwa, mime, stan=StanPliku.PUBLICZNY, miniatura=None):
    return Plik(
        f"{nazwa}-uuid", nazwa, 1234, mime, None, None, None, True,
        WidocznoscPliku(stan), miniatura,
    )  # fmt: skip


@pytest.fixture(autouse=True)
def miniatury_publiczne(monkeypatch):
    monkeypatch.setattr(
        J, "widocznosc_pliku", lambda uuid: WidocznoscPliku(StanPliku.PUBLICZNY)
    )


def test_artykul():
    r = rekord(
        "Publication",
        dc_title="Tytuł",
        dc_contributor_author=["Nowak, Jan", "Kowalska, Anna"],
        dc_date_issued="2021-03-05",
        journal_title="Czasopismo",
        dc_identifier_issn="1234-5678",
        dc_identifier_doi="https://doi.org/10.1/abc",
        dc_language_iso="pl_PL",
        dc_subject=["a", "b"],
        dc_rights_uri="https://creativecommons.org/licenses/by/4.0/",
        dc_identifier_pagerange="10-20",
    )
    r.pliki = [
        plik("a.pdf", "application/pdf", miniatura="m1"),
        plik("tajny.pdf", "application/pdf", StanPliku.ZASTRZEZONY),
    ]
    d = J.json_ld(r, adres)
    assert d["@type"] == "ScholarlyArticle" and d["headline"] == "Tytuł"
    assert [a["name"] for a in d["author"]] == ["Jan Nowak", "Anna Kowalska"]
    assert d["datePublished"] == "2021-03-05" and d["inLanguage"] == "pl-PL"
    assert d["isPartOf"] == {
        "@type": "Periodical",
        "name": "Czasopismo",
        "issn": "1234-5678",
    }
    assert d["sameAs"] == "https://doi.org/10.1/abc"
    assert {"@type": "PropertyValue", "propertyID": "DOI", "value": "10.1/abc"} in d[
        "identifier"
    ]
    assert d["pageStart"] == "10" and d["pageEnd"] == "20"
    assert d["license"] == "https://creativecommons.org/licenses/by/4.0/"
    assert d["thumbnailUrl"] == "https://repo.test/__turbo__/miniatura/m1"
    # tylko pliki, które anonim może pobrać
    assert [e["name"] for e in d["encoding"]] == ["a.pdf"]


def test_praca_dyplomowa_wsb():
    r = rekord(dc_title="Praca", dc_type="bachelorThesis", dc_publisher="Akademia")
    d = J.json_ld(r, adres)
    assert d["@type"] == "Thesis"
    assert d["publisher"] == {"@type": "EducationalOrganization", "name": "Akademia"}


@pytest.mark.parametrize(
    "dc_type, typ",
    [("Book", "Book"), ("bookPart", "Chapter"), ("report", "Report")],
)
def test_typy(dc_type, typ):
    assert J.json_ld(rekord(dc_title="x", dc_type=dc_type), adres)["@type"] == typ


def test_wideo_ma_wymagane_pola_google():
    r = rekord(
        dc_title="Wykład",
        dc_type="video",
        dc_date_issued="2020",
        dc_date_accessioned="2020-05-06T10:11:12Z",
    )
    r.pliki = [plik("w.mp4", "video/mp4", miniatura="m2")]
    d = J.json_ld(r, adres)
    assert d["@type"] == "VideoObject"
    assert d["name"] and d["thumbnailUrl"] and d["uploadDate"] == "2020-05-06T10:11:12Z"
    assert d["contentUrl"].endswith("/bitstreams/w.mp4-uuid/download")


def test_wideo_bez_miniatury_to_creativework():
    """Google odrzuca VideoObject bez thumbnailUrl: lepiej ogólny typ."""
    r = rekord(dc_title="Wykład", dc_type="video")
    assert J.json_ld(r, adres)["@type"] == "CreativeWork"


def test_dataset_wymaga_opisu():
    krotki = rekord(dc_title="Dane", dc_type="dataset", dc_description_abstract="x")
    assert J.json_ld(krotki, adres)["@type"] == "CreativeWork"
    r = rekord(
        dc_title="Dane",
        dc_type="dataset",
        dc_description_abstract="y" * 60,
        dc_contributor_author="Nowak, Jan",
    )
    r.pliki = [plik("d.csv", "text/csv")]
    d = J.json_ld(r, adres)
    assert d["@type"] == "Dataset" and d["creator"][0]["name"] == "Jan Nowak"
    assert "author" not in d
    assert d["distribution"][0]["@type"] == "DataDownload"


def test_encje():
    osoba = rekord(
        "Person",
        person_givenName="Anna",
        person_familyName="Nowak",
        person_identifier_orcid="0000-0002-1825-0097",
    )
    d = J.json_ld(osoba, adres)
    assert d["@type"] == "Person" and d["name"] == "Anna Nowak"
    assert d["sameAs"] == "https://orcid.org/0000-0002-1825-0097"
    jednostka = rekord("OrgUnit", organization_legalName="Wydział")
    assert J.json_ld(jednostka, adres)["@type"] == "Organization"
    assert J.json_ld(rekord("Project", dc_title="P"), adres) is None


def test_skrypt_nie_zamyka_znacznika():
    html = J.skrypt({"name": "</script><script>alert(1)</script> & <b>"})
    assert html.count("</script>") == 1
    tresc = re.search(r">(.*)</script>", html).group(1)
    assert json.loads(tresc)["name"] == "</script><script>alert(1)</script> & <b>"


def _publikacja_z_plikiem():
    with connection.cursor() as k:
        k.execute(
            """select i.uuid from item i
                 join metadatavalue v on v.dspace_object_id = i.uuid
                 join metadatafieldregistry f using (metadata_field_id)
                where i.in_archive and not i.withdrawn and i.discoverable
                  and f.element = 'entity' and v.text_value = 'Publication'
                limit 1"""
        )
        wiersz = k.fetchone()
    if not wiersz:
        pytest.skip("brak publikacji w danych demo")
    return wiersz[0]


def test_strona_rekordu(monkeypatch):
    uuid = _publikacja_z_plikiem()
    with wlaczone("dane_strukturalne") as klient:
        strona = klient.get(f"/items/{uuid}", follow=True)
        html = strona.content.decode()
        pelny = klient.get(strona.request["PATH_INFO"] + "/full").content.decode()
        glowna = klient.get("/").content.decode()
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html)
    assert m and m.start() < html.index("</head>")
    d = json.loads(m.group(1))
    assert d["@type"] == "ScholarlyArticle" and d["url"].endswith(
        strona.request["PATH_INFO"]
    )
    assert "ld+json" not in pelny and "ld+json" not in glowna
    with wlaczone() as klient:
        assert (
            "ld+json" not in klient.get(f"/items/{uuid}", follow=True).content.decode()
        )


@pytest.mark.parametrize(
    "csl, oczekiwana",
    [
        (None, None),
        ({}, None),
        ({"raw": "wiosna 2019"}, None),
        ({"literal": "ok. 1900"}, None),
        ({"date-parts": [[2019]]}, "2019"),
        ({"date-parts": [[2019, 3, 7]]}, "2019-03-07"),
    ],
)
def test_data_bez_czesci_pominieta(csl, oczekiwana):
    # Wcześniej {"raw": …} z cytowań dawało KeyError i 500 na stronie rekordu.
    assert J._data(csl) == oczekiwana
