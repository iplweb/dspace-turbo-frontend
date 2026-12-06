"""Wtyczka metryki: odznaki po DOI, dostawcy włączani osobno, skrypty z ich
serwerów dopiero po zgodzie (albo wprost TURBO_METRYKI_BEZ_ZGODY)."""

import pytest
from django.db import connection

from tests.test_cytowania import rekord
from tests.test_wtyczki import _start, wlaczone
from tests.test_zgoda_analityka import _zasoby_zewnetrzne
from wtyczki.metryki.templatetags.metryki import doi_rekordu


@pytest.mark.parametrize(
    "wartosc, doi",
    [
        ("10.1234/abc", "10.1234/abc"),
        ("https://doi.org/10.1017/s0029665123000964", "10.1017/s0029665123000964"),
        ("doi:10.6084/m9.figshare.24934267", "10.6084/m9.figshare.24934267"),
        ("brak", None),
    ],
)
def test_doi(wartosc, doi):
    assert doi_rekordu(rekord(dc_identifier_doi=wartosc)) == doi


def _rekord_z_doi():
    with connection.cursor() as k:
        k.execute(
            """select v.dspace_object_id from metadatavalue v
                 join metadatafieldregistry f using (metadata_field_id)
                 join item i on i.uuid = v.dspace_object_id
                where f.element = 'identifier' and f.qualifier = 'doi'
                  and v.text_value like '10.%%' and i.in_archive
                  and i.discoverable and not i.withdrawn
                limit 1"""
        )
        wiersz = k.fetchone()
    if not wiersz:
        pytest.skip("brak rekordu z DOI w danych demo")
    return wiersz[0]


def test_odznaki_tylko_wlaczonych_dostawcow_po_zgodzie():
    uuid = _rekord_z_doi()
    with wlaczone("zgoda_cookies", "metryki", TURBO_METRYKI_DIMENSIONS=True) as klient:
        html = klient.get(f"/items/{uuid}", follow=True).content.decode()
    assert "__dimensions_badge_embed__" in html
    assert "altmetric-embed" not in html and "plumx-plum" not in html
    assert "badge.dimensions.ai/badge.js" in html  # tylko w skrypcie ładującym
    assert _zasoby_zewnetrzne(html) == []
    assert "turboZgodaKolejka" in html and "laduj();" not in html


def test_bez_zgody_wprost():
    uuid = _rekord_z_doi()
    with wlaczone(
        "metryki",
        TURBO_METRYKI_ALTMETRIC=True,
        TURBO_METRYKI_PLUMX=True,
        TURBO_METRYKI_BEZ_ZGODY=True,
    ) as klient:
        html = klient.get(f"/items/{uuid}", follow=True).content.decode()
    assert "altmetric-embed" in html and "plumx-plum-print-popup" in html
    assert "laduj();" in html


@pytest.mark.parametrize(
    "srodowisko, komunikat",
    [
        ({"TURBO_WTYCZKI": "zgoda_cookies,metryki"}, "co najmniej jednego dostawcę"),
        (
            {"TURBO_WTYCZKI": "metryki", "TURBO_METRYKI_DIMENSIONS": "1"},
            "włącz też wtyczkę zgoda_cookies",
        ),
    ],
)
def test_zla_konfiguracja_przy_starcie(srodowisko, komunikat):
    kod, wyjscie = _start(srodowisko)
    assert kod != 0 and komunikat in wyjscie, wyjscie
