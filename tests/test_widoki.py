"""Widoki na prawdziwej bazie demo: każdy publiczny rekord się renderuje."""

import pytest
from django.test import Client, override_settings

from turbo.baza import wiersz, wiersze
from turbo.rekord import WZOR_CUSTOM_URL
from turbo.widocznosc import (
    StanPliku,
    StanRekordu,
    stany_rekordow,
    widocznosc_plikow,
)

USTAWIENIA = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": False,
    "TURBO_CACHE": False,
    "TURBO_PANEL_URL": "https://panel.test",
    "DSPACE_REST_PUBLIC_URL": "https://repo.test/server",
}


@pytest.fixture
def klient():
    with override_settings(**USTAWIENIA):
        yield Client()


def _publiczne():
    return [u for u, s in stany_rekordow().items() if s == StanRekordu.PUBLICZNY]


def test_kazdy_publiczny_rekord_sie_renderuje(klient):
    bledy = {}
    for uuid in _publiczne():
        odp = klient.get(f"/items/{uuid}", follow=True)
        if odp.status_code != 200:
            bledy[uuid] = odp.status_code
        elif not odp.redirect_chain and "/entities/" in odp.request["PATH_INFO"]:
            bledy[uuid] = "brak przekierowania na /entities"
    assert bledy == {}


def test_encja_ma_kanoniczny_adres(klient):
    w = wiersz(
        """
        select v.dspace_object_id, v.text_value from metadatavalue v
         where v.metadata_field_id = (
            select metadata_field_id from metadatafieldregistry f
              join metadataschemaregistry s using (metadata_schema_id)
             where s.short_id = 'dspace' and f.element = 'entity'
               and f.qualifier = 'type')
           and v.text_value = 'Person' limit 1
        """
    )
    uuid = str(w[0])
    odp = klient.get(f"/items/{uuid}")
    assert odp.status_code == 301
    assert odp["Location"] == f"/entities/person/{uuid}"
    # Zły typ w adresie też prowadzi do kanonicznego.
    odp = klient.get(f"/entities/publication/{uuid}")
    assert odp["Location"] == f"/entities/person/{uuid}"
    odp = klient.get(f"/entities/person/{uuid}/full")
    assert odp.status_code == 200


def test_rekord_niepubliczny_i_nieistniejacy(klient):
    stany = stany_rekordow()
    brak = [u for u, s in stany.items() if s == StanRekordu.BRAK]
    if brak:
        assert klient.get(f"/items/{brak[0]}").status_code == 404
    assert klient.get("/items/00000000-0000-0000-0000-000000000000").status_code == 404
    assert klient.get("/items/nie-ma-takiego-adresu").status_code == 404


def test_meta_tagi_scholara(klient):
    w = wiersz(
        """
        select ib.item_id from item2bundle ib
          join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
          join bitstream b on b.uuid = bb.bitstream_id
          join bitstreamformatregistry f using (bitstream_format_id)
          join metadatavalue n on n.dspace_object_id = ib.bundle_id
                              and n.text_value = 'ORIGINAL'
         where f.mimetype = 'application/pdf' and not b.deleted
         limit 1
        """
    )
    html = klient.get(f"/items/{w[0]}", follow=True).content.decode()
    assert '<meta name="citation_title"' in html
    assert '<meta name="citation_pdf_url"' in html


def test_handle_prowadzi_do_rekordu(klient):
    handle, uuid = wiersz(
        "select h.handle, h.resource_id from handle h"
        " join item i on i.uuid = h.resource_id where i.in_archive limit 1"
    )
    odp = klient.get(f"/handle/{handle}")
    assert odp.status_code == 301
    assert str(uuid) in odp["Location"]
    assert klient.get("/handle/0/0").status_code == 404


def test_pobieranie_plikow(klient):
    stany = widocznosc_plikow()
    publiczny = next(u for u, w in stany.items() if w.stan == StanPliku.PUBLICZNY)
    odp = klient.get(f"/bitstreams/{publiczny}/download")
    assert odp.status_code == 302
    assert odp["Location"] == (
        f"https://repo.test/server/api/core/bitstreams/{publiczny}/content"
    )
    zastrzezony = next(
        (u for u, w in stany.items() if w.stan == StanPliku.ZASTRZEZONY), None
    )
    if zastrzezony:
        odp = klient.get(f"/bitstreams/{zastrzezony}/download")
        assert odp["Location"].startswith("https://panel.test/bitstreams/")
    assert klient.get("/bitstreams/nie-uuid/download").status_code == 404


def test_stare_adresy_plikow(klient):
    handle, seq, nazwa, uuid = wiersz(
        """
        select h.handle, b.sequence_id, n.text_value, b.uuid from handle h
          join item2bundle ib on ib.item_id = h.resource_id
          join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
          join bitstream b on b.uuid = bb.bitstream_id
          join metadatavalue n on n.dspace_object_id = b.uuid
                              and n.metadata_field_id = (
              select metadata_field_id from metadatafieldregistry
               where element = 'title' and qualifier is null
                 and metadata_schema_id = 1)
         where not b.deleted and b.sequence_id is not null limit 1
        """
    )
    cel = f"/bitstreams/{uuid}/download"
    assert klient.get(f"/bitstream/{handle}/{seq}/{nazwa}")["Location"] == cel
    odp = klient.get(f"/bitstream/handle/{handle}/{nazwa}?sequence={seq}")
    assert odp["Location"] == cel
    assert klient.get(f"/bitstream/handle/{handle}/{nazwa}")["Location"] == cel


@pytest.mark.parametrize(
    "sciezka",
    [
        "/login",
        "/mydspace",
        "/submit?collection=x",
        "/admin/registries/metadata",
        "/workflowitems/12/edit",
        "/items/abc/edit",
        "/communities/create",
        "/communities/abc/edit",
        "/collections/abc/delete",
        "/info/feedback",
        "/statistics/workflow",
        "/statistics/foo/00000000-0000-0000-0000-000000000000",
    ],
)
def test_sciezki_do_panelu(klient, sciezka):
    odp = klient.get(sciezka)
    assert odp.status_code == 302
    assert odp["Location"] == f"https://panel.test{sciezka}"


def test_custom_url_jesli_jest(klient):
    w = wiersze(
        """
        select v.dspace_object_id, v.text_value from metadatavalue v
          join metadatafieldregistry f using (metadata_field_id)
          join metadataschemaregistry s using (metadata_schema_id)
         where s.short_id = 'dspace' and f.element = 'customurl' limit 1
        """
    )
    if not w or not WZOR_CUSTOM_URL.match(w[0][1]):
        pytest.skip("dane demo nie mają dspace.customurl")
    odp = klient.get(f"/items/{w[0][0]}", follow=True)
    assert odp.request["PATH_INFO"].endswith(f"/{w[0][1]}")


def test_cache_strony(klient):
    uuid = _publiczne()[0]
    with override_settings(TURBO_CACHE=True):
        odp = klient.get(f"/items/{uuid}", follow=True)
        sciezka = odp.request["PATH_INFO"]
        pierwsza = klient.get(sciezka)
        druga = klient.get(sciezka)
        assert druga["X-Turbo-Cache"] == "hit"
        assert druga.content == pierwsza.content
        warunkowa = klient.get(sciezka, HTTP_IF_NONE_MATCH=druga["ETag"])
        assert warunkowa.status_code == 304


@pytest.mark.parametrize(
    "adres",
    [
        "/id/handle/123456789/1138",
        "/id/handle/hdl:123456789/1138",
        "/id/123456789/1138",
        "/id/uuid/100cb6a1-cc3b-439f-a0ae-cab2d8f28103",
    ],
)
def test_id_jak_lookup_w_angularze(klient, adres):
    odp = klient.get(adres)
    assert odp.status_code == 301
    assert odp["Location"] == "/items/100cb6a1-cc3b-439f-a0ae-cab2d8f28103"


def test_id_kolekcja_po_uuid_i_nieznane(klient):
    odp = klient.get("/id/uuid/282164f5-d325-4740-8dd1-fa4d6d3e7200")
    assert odp["Location"] == "/collections/282164f5-d325-4740-8dd1-fa4d6d3e7200"
    assert (
        klient.get("/id/uuid/00000000-0000-0000-0000-000000000000").status_code == 404
    )
    assert klient.get("/id/uuid/zle").status_code == 404
    assert klient.get("/id/handle/123456789/999999").status_code == 404
