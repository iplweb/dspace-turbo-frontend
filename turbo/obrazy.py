"""Mniejsze warianty banera, logo i favicony (Pillow), zapisane na dysku.

Katalog witryny jest tylko do odczytu, a plik z panelu bywa ogromny (baner
demo: 3840×2160, 6 MB, ten sam dla telefonu i monitora). Turbo robi z niego
warianty o kilku szerokościach w WebP i JPEG (PNG dla logo z przezroczystością)
i podaje je w ``<picture>``/``srcset``, więc przeglądarka pobiera tylko to, czego
potrzebuje ekran.

- Warianty powstają przy pierwszym żądaniu danego adresu i leżą w
  ``TURBO_MEDIA_CACHE_DIR`` pod nazwą ze skrótem treści pliku źródłowego:
  nowy plik = nowe nazwy, stare można skasować kiedykolwiek.
- Adres ``/__turbo__/obraz/<nazwa>.<skrót>.<szerokość>.<format>`` przyjmuje
  tylko szerokości z listy (``SZEROKOSCI``), więc nikt nie zapełni dysku
  dowolnymi rozmiarami. Odpowiedź ma cache na rok (``immutable``).
- Bez Pillow albo bez zapisu do katalogu strona dostaje oryginał.
"""

import logging
import os
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404

logger = logging.getLogger(__name__)

# Szerokości wariantów (px). Baner: telefon, laptop, Full HD, 2K/retina.
# Logo: pośrednie, żeby 1× i 2× wysokości logo (header.logoHeight 24–160 px)
# trafiały blisko. Favicon: 32 (karta przeglądarki) i 180 (Apple touch icon).
SZEROKOSCI = {
    "banner": (640, 1280, 1920, 2560),
    "logo": (48, 64, 96, 128, 160, 200, 240, 320, 400, 480, 640, 800, 960),
    "favicon": (32, 180),
}
TYP = {"webp": "image/webp", "jpg": "image/jpeg", "png": "image/png"}
# Zdjęcie pod tekstem banera: 72/76 to ~20 % mniej niż 80/82 bez widocznej różnicy.
JAKOSC = {"webp": 72, "jpg": 76}
ROK = 365 * 24 * 3600
RASTROWE = ("jpg", "jpeg", "png", "webp")

_blokada = threading.Lock()


@dataclass(frozen=True)
class Wariant:
    nazwa: str
    skrot: str
    szerokosc: int
    wysokosc: int
    format: str

    @property
    def url(self):
        return (
            f"/__turbo__/obraz/{self.nazwa}.{self.skrot}.{self.szerokosc}.{self.format}"
        )

    @property
    def typ(self):
        return TYP[self.format]


def katalog():
    return Path(settings.TURBO_MEDIA_CACHE_DIR)


def _zapasowy_format(plik):
    """Format dla przeglądarek bez WebP: PNG zachowuje przezroczystość."""
    if plik.nazwa == "favicon":
        return "png"
    return "png" if plik.rozszerzenie in ("png", "webp") else "jpg"


def formaty(plik):
    """(WebP, zapasowy) — favicon tylko PNG (ikony WebP nie wszędzie działają)."""
    if plik.nazwa == "favicon":
        return ("png",)
    return ("webp", _zapasowy_format(plik))


def _wysokosc(plik, szerokosc):
    if plik.nazwa == "favicon":
        return szerokosc  # kwadrat (obraz wpisany w środek)
    return max(1, round(plik.wysokosc * szerokosc / plik.szerokosc))


def mozna(plik):
    return bool(
        plik
        and plik.rozszerzenie in RASTROWE
        and plik.szerokosc
        and plik.wysokosc
        and settings.TURBO_MEDIA_CACHE_DIR
    )


def warianty(plik, szerokosci=None):
    """Warianty węższe niż oryginał, dla każdego formatu: {format: [Wariant]}."""
    if not mozna(plik):
        return {}
    dozwolone = SZEROKOSCI[plik.nazwa]
    wybrane = [
        s
        for s in (dozwolone if szerokosci is None else szerokosci)
        if s in dozwolone and (s < plik.szerokosc or plik.nazwa == "favicon")
    ]
    if not wybrane:
        return {}
    return {
        f: [Wariant(plik.nazwa, plik.skrot, s, _wysokosc(plik, s), f) for s in wybrane]
        for f in formaty(plik)
    }


def szerokosci_logo(plik, wysokosc_logo):
    """Szerokości ze ``SZEROKOSCI['logo']`` najbliższe 1× i 2× wyświetlanego logo."""
    if not mozna(plik):
        return []
    potrzebne = [
        plik.szerokosc * wysokosc_logo * gestosc / plik.wysokosc for gestosc in (1, 2)
    ]
    wynik = []
    for p in potrzebne:
        s = next((s for s in SZEROKOSCI["logo"] if s >= p), None)
        if s and s < plik.szerokosc and s not in wynik:
            wynik.append(s)
    return wynik


def _plik_wariantu(w):
    # Jakość w nazwie: po jej zmianie stare pliki nie wracają z dysku.
    jakosc = JAKOSC.get(w.format, "")
    return katalog() / f"{w.nazwa}-{w.skrot}-{w.szerokosc}{jakosc}.{w.format}"


def _zrob(plik, w, cel):
    from PIL import Image, ImageOps

    with Image.open(plik.sciezka) as zrodlo:
        if zrodlo.format == "JPEG":
            # Dekodowanie JPEG od razu w mniejszej skali (1/2, 1/4, 1/8), nie
            # mniej niż 2× docelowego rozmiaru: kilka razy szybciej.
            bok = 2 * max(w.szerokosc, w.wysokosc)
            zrodlo.draft("RGB", (bok, bok))
        obraz = ImageOps.exif_transpose(zrodlo)
        if w.nazwa == "favicon":
            obraz = obraz.convert("RGBA")
            obraz.thumbnail((w.szerokosc, w.szerokosc), Image.Resampling.LANCZOS)
            kwadrat = Image.new("RGBA", (w.szerokosc, w.szerokosc), (0, 0, 0, 0))
            kwadrat.paste(
                obraz,
                ((w.szerokosc - obraz.width) // 2, (w.szerokosc - obraz.height) // 2),
            )
            obraz = kwadrat
        else:
            przezroczysty = obraz.mode in ("RGBA", "LA", "PA") or (
                obraz.mode == "P" and "transparency" in obraz.info
            )
            obraz = obraz.convert(
                "RGBA" if przezroczysty and w.format != "jpg" else "RGB"
            )
            obraz = obraz.resize(
                (w.szerokosc, w.wysokosc), Image.Resampling.LANCZOS, reducing_gap=3.0
            )
        katalog().mkdir(parents=True, exist_ok=True)
        # Zapis do pliku tymczasowego i rename: równoległe żądanie nigdy nie
        # zobaczy połowy pliku.
        fd, tymczasowy = tempfile.mkstemp(dir=katalog(), suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as wyjscie:
                if w.format == "webp":
                    obraz.save(wyjscie, "WEBP", quality=JAKOSC["webp"], method=4)
                elif w.format == "jpg":
                    obraz.save(
                        wyjscie,
                        "JPEG",
                        quality=JAKOSC["jpg"],
                        optimize=True,
                        progressive=True,
                    )
                else:
                    obraz.save(wyjscie, "PNG", optimize=True)
            os.replace(tymczasowy, cel)
        except BaseException:
            Path(tymczasowy).unlink(missing_ok=True)
            raise


def plik_wariantu(plik, w):
    """Ścieżka gotowego wariantu (robi go, gdy go jeszcze nie ma)."""
    cel = _plik_wariantu(w)
    if not cel.is_file():
        with _blokada:
            if not cel.is_file():
                _zrob(plik, w, cel)
    return cel


def serwuj(request, nazwa, skrot, szerokosc, format):
    from turbo import branding

    plik = next((p for p in branding.pliki().get(nazwa, []) if p.skrot == skrot), None)
    if plik is None:
        raise Http404
    w = next(
        (w for w in warianty(plik).get(format, []) if w.szerokosc == szerokosc),
        None,
    )
    if w is None:
        raise Http404
    try:
        sciezka = plik_wariantu(plik, w)
    except OSError:
        # Np. katalog cache tylko do odczytu: oryginał zamiast błędu strony.
        logger.exception("Obraz: nie da się zapisać wariantu %s", w.url)
        return branding.serwuj(request, nazwa, skrot, plik.rozszerzenie)
    odpowiedz = FileResponse(sciezka.open("rb"), content_type=w.typ)
    odpowiedz["Cache-Control"] = f"public, max-age={ROK}, immutable"
    return odpowiedz
