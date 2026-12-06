"""Logo, favicon i baner z katalogu witryny dspace-iplweb (``site/branding/``).

Te same pliki i te same reguły co frontend Angulara (dspace-iplweb
docs/site.md): ``logo.{svg,png,jpg,jpeg,webp,gif}`` (SVG wygrywa),
``favicon.{svg,ico,png}``, ``banner.{jpg,jpeg,webp}``. Katalog to
``TURBO_SITE_DIR`` (ten sam katalog, zamontowany tylko do odczytu); bez pliku
tam — ``branding/`` motywu (``TURBO_MOTYW``); bez niego nazwa repozytorium
zamiast logo i brak banera (wariant ``plain``).

Pliki są serwowane pod adresem z skrótem treści
(``/__turbo__/branding/logo.<skrót>.png``), z cache na rok: zmiana pliku
(po restarcie, jak w Angularze) daje nowy adres.
"""

import hashlib
import mimetypes
import re
import struct
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404

ROZSZERZENIA = {
    "logo": ("svg", "png", "jpg", "jpeg", "webp", "gif"),
    "favicon": ("svg", "ico", "png"),
    "banner": ("jpg", "jpeg", "webp"),
}
ROK = 365 * 24 * 3600


@dataclass(frozen=True)
class Plik:
    sciezka: Path
    nazwa: str  # logo, favicon, banner
    skrot: str
    szerokosc: int | None = None
    wysokosc: int | None = None

    @property
    def rozszerzenie(self):
        return self.sciezka.suffix.lstrip(".").lower()

    @property
    def url(self):
        return f"/__turbo__/branding/{self.nazwa}.{self.skrot}.{self.rozszerzenie}"

    @property
    def typ(self):
        if self.rozszerzenie == "svg":
            return "image/svg+xml"
        if self.rozszerzenie == "ico":
            return "image/x-icon"
        return mimetypes.guess_type(self.sciezka.name)[0] or "application/octet-stream"


def _katalogi():
    katalogi = []
    if settings.TURBO_SITE_DIR:
        katalogi.append(Path(settings.TURBO_SITE_DIR) / "branding")
    if settings.TURBO_MOTYW:
        katalogi.append(Path(settings.TURBO_MOTYW) / "branding")
    return katalogi


def rozmiar(dane):
    """(szerokość, wysokość) obrazu PNG/GIF/JPEG/WebP/SVG albo (None, None)."""
    if dane[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", dane[16:24])
    if dane[:6] in (b"GIF87a", b"GIF89a"):
        return struct.unpack("<HH", dane[6:10])
    if dane[:4] == b"RIFF" and dane[8:12] == b"WEBP":
        kawalek = dane[12:16]
        if kawalek == b"VP8X":
            w = int.from_bytes(dane[24:27], "little") + 1
            h = int.from_bytes(dane[27:30], "little") + 1
            return w, h
        if kawalek == b"VP8 ":
            w, h = struct.unpack("<HH", dane[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if kawalek == b"VP8L":
            b = int.from_bytes(dane[21:25], "little")
            return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
    if dane[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(dane):
            if dane[i] != 0xFF:
                i += 1
                continue
            znacznik = dane[i + 1]
            if znacznik in (0xD8, 0x01) or 0xD0 <= znacznik <= 0xD7:
                i += 2
                continue
            dlugosc = struct.unpack(">H", dane[i + 2 : i + 4])[0]
            if 0xC0 <= znacznik <= 0xCF and znacznik not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", dane[i + 5 : i + 9])
                return w, h
            i += 2 + dlugosc
    if b"<svg" in dane[:4096]:
        poczatek = dane[: dane.find(b">", dane.find(b"<svg")) + 1].decode(
            "utf-8", "replace"
        )
        if m := re.search(
            r'viewBox="[\d.\-]+[ ,]+[\d.\-]+[ ,]+([\d.]+)[ ,]+([\d.]+)"', poczatek
        ):
            return round(float(m[1])), round(float(m[2]))
    return None, None


@cache
def pliki():
    """{nazwa: [Plik, ...]} w kolejności pierwszeństwa; liczone raz na proces."""
    wynik = {}
    for nazwa, rozszerzenia in ROZSZERZENIA.items():
        for katalog in _katalogi():
            znalezione = [
                p for r in rozszerzenia if (p := katalog / f"{nazwa}.{r}").is_file()
            ]
            if znalezione:
                lista = []
                for p in znalezione:
                    dane = p.read_bytes()
                    w, h = rozmiar(dane)
                    skrot = hashlib.blake2b(dane, digest_size=5).hexdigest()
                    lista.append(Plik(p, nazwa, skrot, w, h))
                wynik[nazwa] = lista
                break
    return wynik


def logo():
    return (pliki().get("logo") or [None])[0]


def baner():
    return (pliki().get("banner") or [None])[0]


def favicony():
    return pliki().get("favicon") or []


def serwuj(request, nazwa, skrot, rozszerzenie):
    for p in pliki().get(nazwa, []):
        if p.skrot == skrot and p.rozszerzenie == rozszerzenie:
            odpowiedz = FileResponse(p.sciezka.open("rb"), content_type=p.typ)
            odpowiedz["Cache-Control"] = f"public, max-age={ROK}, immutable"
            if p.rozszerzenie == "svg":
                # SVG z katalogu witryny: bez skryptów, gdy ktoś otworzy go wprost.
                odpowiedz["Content-Security-Policy"] = (
                    "default-src 'none'; style-src 'unsafe-inline'"
                )
            return odpowiedz
    raise Http404
