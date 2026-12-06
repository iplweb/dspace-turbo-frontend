"""Wtyczka podglad_pdf: przycisk tylko dla PDF-ów, które anonim może pobrać;
pdf.js nie jest ładowany z samą stroną."""

import re

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import connection
from django.test import override_settings

from tests.test_cytowania import rekord
from tests.test_dane_strukturalne import plik
from tests.test_wtyczki import wlaczone
from turbo.widocznosc import StanPliku
from wtyczki.podglad_pdf import apps
from wtyczki.podglad_pdf.templatetags.podglad_pdf import pdfy_do_podgladu

if not (apps.PDFJS / "pdf.min.mjs").is_file():
    pytest.skip("brak pdf.js: make pdfjs", allow_module_level=True)


def test_tylko_publiczne_pdfy_do_limitu():
    r = rekord(dc_title="x")
    r.pliki = [
        plik("a.pdf", "application/pdf"),
        plik("b.pdf", "application/pdf", StanPliku.ZASTRZEZONY),
        plik("c.pdf", "application/pdf", StanPliku.EMBARGO),
        plik("d.docx", "application/msword"),
    ]
    with override_settings(TURBO_PODGLAD_PDF_MAKS_MB=1):
        assert [p.nazwa for p in pdfy_do_podgladu(r)] == ["a.pdf"]
    r.pliki[0].rozmiar = 2 * 1024 * 1024
    with override_settings(TURBO_PODGLAD_PDF_MAKS_MB=1):
        assert pdfy_do_podgladu(r) == []
    with override_settings(TURBO_PODGLAD_PDF_MAKS_MB=0):
        assert len(pdfy_do_podgladu(r)) == 1


def test_brak_pdfjs_to_blad_startu(monkeypatch, tmp_path):
    monkeypatch.setattr(apps, "PDFJS", tmp_path)
    konfiguracja = apps.PodgladPdfConfig(
        "wtyczki.podglad_pdf", __import__("wtyczki.podglad_pdf")
    )
    with pytest.raises(ImproperlyConfigured, match="make pdfjs"):
        konfiguracja.ready()


def _rekord_z_publicznym_pdf():
    with connection.cursor() as k:
        k.execute(
            """select i.uuid from item i
                 join item2bundle ib on ib.item_id = i.uuid
                 join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
                 join bitstream b on b.uuid = bb.bitstream_id
                 join bitstreamformatregistry f using (bitstream_format_id)
                where f.mimetype = 'application/pdf' and i.in_archive
                  and not i.withdrawn and i.discoverable and not b.deleted
                order by b.size_bytes desc limit 1"""
        )
        wiersz = k.fetchone()
    if not wiersz:
        pytest.skip("brak PDF-ów w danych demo")
    return wiersz[0]


def test_strona_rekordu_bez_pdfjs_do_klikniecia():
    uuid = _rekord_z_publicznym_pdf()
    with wlaczone("podglad_pdf") as klient:
        html = klient.get(f"/items/{uuid}", follow=True).content.decode()
    assert 'class="podglad-pdf-przycisk"' in html
    # pdf.js tylko w import() po kliknięciu, nie jako <script src> ani modulepreload
    assert not re.search(r"<(script|link)[^>]+pdfjs", html)
    assert "await import(" in html
