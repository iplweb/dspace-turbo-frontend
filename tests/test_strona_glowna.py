"""Strona główna: sekcje i style z ustawień wyglądu, logo, favicon i baner."""

import pytest
from django.conf import settings
from django.core.cache import cache
from django.test import Client, override_settings

from turbo import branding

USTAWIENIA = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": False,
    "TURBO_CACHE": False,
    "TURBO_PANEL_URL": "https://panel.test",
}
PNG_1x1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000300000001008060000006f0a2d"
    "5e0000000d4944415478da63f8ffff3f0300050001ff5c4a2c1d0000000049454e44ae426082"
)


@pytest.fixture
def klient():
    cache.clear()
    branding.pliki.cache_clear()
    with override_settings(**USTAWIENIA):
        yield Client()
    branding.pliki.cache_clear()


def _kolejnosc(html, znaczniki):
    return sorted(znaczniki, key=lambda z: html.find(z) if z in html else 10**9)


def test_sekcje_w_kolejnosci_zestawu(klient):
    znaczniki = {
        "banner": 'class="baner',
        "search": 'class="sekcja szukaj-glownej"',
        "recent": 'class="sekcja ostatnie"',
        "communities": 'class="sekcja zbiory-glowne"',
    }
    for zestaw, kolejnosc in (
        ("dspace", ["banner", "search", "communities", "recent"]),
        ("gallery", ["banner", "recent", "search", "communities"]),
        ("editorial", ["recent", "search", "communities"]),
    ):
        with override_settings(TURBO_APPEARANCE=zestaw):
            html = klient.get("/home").content.decode()
        obecne = [k for k in kolejnosc if znaczniki[k] in html]
        assert obecne == kolejnosc
        assert _kolejnosc(html, [znaczniki[k] for k in kolejnosc]) == [
            znaczniki[k] for k in kolejnosc
        ]
    with override_settings(TURBO_APPEARANCE="editorial"):
        assert 'class="baner' not in klient.get("/home").content.decode()


def test_branding_z_katalogu_witryny(klient, tmp_path):
    (tmp_path / "branding").mkdir()
    (tmp_path / "branding" / "logo.png").write_bytes(PNG_1x1)
    (tmp_path / "branding" / "favicon.png").write_bytes(PNG_1x1)
    with override_settings(TURBO_SITE_DIR=str(tmp_path), TURBO_APPEARANCE="dspace"):
        branding.pliki.cache_clear()
        html = klient.get("/home").content.decode()
        logo = branding.logo()
        assert logo.szerokosc == 48 and logo.wysokosc == 16
        assert f'src="{logo.url}"' in html and 'width="48" height="16"' in html
        assert 'rel="apple-touch-icon"' in html
        odp = klient.get(logo.url)
        assert odp.status_code == 200 and odp["Content-Type"] == "image/png"
        assert "immutable" in odp["Cache-Control"]
        zly = logo.url.replace(logo.skrot, "0000000000")
        assert klient.get(zly).status_code == 404
        # SVG wygrywa z PNG.
        (tmp_path / "branding" / "logo.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 40"></svg>'
        )
        branding.pliki.cache_clear()
        assert branding.logo().rozszerzenie == "svg"
        assert (branding.logo().szerokosc, branding.logo().wysokosc) == (120, 40)


def test_bez_brandingu_nazwa_zamiast_logo(klient):
    with override_settings(TURBO_SITE_DIR="", TURBO_MOTYW=None):
        branding.pliki.cache_clear()
        html = klient.get("/home").content.decode()
    assert f'class="logo" href="/home">{settings.TURBO_NAZWA}<' in html
    assert 'class="baner-zdjecie"' not in html


def test_rozmiar_obrazow():
    assert branding.rozmiar(PNG_1x1) == (48, 16)
    gif = b"GIF89a" + (300).to_bytes(2, "little") + (200).to_bytes(2, "little")
    assert branding.rozmiar(gif) == (300, 200)
    jpeg = (
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        b"\xff\xc0\x00\x11\x08\x02\x58\x03\x20\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    )
    assert branding.rozmiar(jpeg) == (800, 600)
    assert branding.rozmiar(b"cokolwiek") == (None, None)
