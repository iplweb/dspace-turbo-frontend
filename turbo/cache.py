"""Cache całych stron dla anonimów, z kluczem, który sam się dezaktualizuje.

Wbudowany ``cache_page`` Django unieważnia tylko po czasie. Tu klucz zawiera
odcisk zmian obiektu (``odcisk(request, **kwargs)``), więc zmiana w DSpace
daje nową stronę od razu, a TTL jest tylko zabezpieczeniem.

Strona trafia do magazynu (``turbo.magazyn``) już skompresowana — Brotli
i gzip, raz, przy chybieniu — jako jeden ciąg bajtów, bez pickle::

    nagłówek  >BBHIII: wersja formatu, flagi, status, długości: nagłówków,
              br, gzip (flaga SUROWA: jedna treść bez kompresji w miejscu gzip)
    nagłówki  UTF-8, "Nazwa: wartość\r\n" (z X-Turbo-Odslona, patrz niżej)
    br        treść skompresowana Brotli
    gzip      treść skompresowana gzip

Trafienie to wycięcie kawałków i wybór kodowania z Accept-Encoding
(br > gzip > bez kompresji: rozpakowany gzip, rzadkie). Odpowiedź ma
Content-Encoding, więc GZipMiddleware jej nie rusza.

Trafienie i chybienie dają tę samą odpowiedź co dotąd (strona bez cache
przepuszczona przez GZipMiddleware), poza nowym kodowaniem br: ETag mocny
bez kompresji, słaby z kompresją; ``Vary: Accept-Encoding`` przy treści od
200 B; 304 jak dotąd z mocnym ETagiem i Vary widoku; treść poniżej 200 B
albo taka, której gzip nie skraca, bez kompresji (jak w GZipMiddleware).
"""

import functools
import gzip
import hashlib
import struct

import brotli
from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from django.utils.cache import get_conditional_response, patch_vary_headers

from turbo import alert, magazyn, wyglad

WERSJA = 1
NAGLOWEK = struct.Struct(">BBHIII")
# Flaga: treść zapisana bez kompresji (w miejscu gzip), br puste.
SUROWA = 1
# Krótszych odpowiedzi GZipMiddleware nie kompresuje (i nie dodaje Vary).
MIN_KOMPRESJI = 200
# Cel odsłony do statystyk (atrybut ``turbo_odslona`` odpowiedzi widoku),
# zapisany jak nagłówek; nie idzie do klienta.
ODSLONA = "X-Turbo-Odslona"
# Nagłówki, które ustawia ta warstwa albo middleware przy każdej odpowiedzi.
_POMIJANE = {"content-length", "content-encoding", "x-turbo-cache", ODSLONA.lower()}


def akceptowane(naglowek):
    """Kodowanie odpowiedzi według Accept-Encoding: "br", "gzip" albo ""."""
    if not naglowek:
        return ""
    jakosci = {}
    for czesc in naglowek.lower().split(","):
        nazwa, _, parametry = czesc.partition(";")
        q = 1.0
        parametry = parametry.strip()
        if parametry.startswith("q="):
            try:
                q = float(parametry[2:])
            except ValueError:
                q = 0.0  # zła wartość q: kodowanie jak nieakceptowane
        jakosci[nazwa.strip()] = q
    gwiazdka = jakosci.get("*", 0.0)
    if jakosci.get("br", gwiazdka) > 0:
        return "br"
    if jakosci.get("gzip", jakosci.get("x-gzip", gwiazdka)) > 0:
        return "gzip"
    return ""


def zapakuj(odpowiedz):
    """Odpowiedź widoku → bajty do magazynu."""
    tresc = odpowiedz.content
    naglowki = [
        f"{nazwa}: {wartosc}\r\n"
        for nazwa, wartosc in odpowiedz.items()
        if nazwa.lower() not in _POMIJANE
    ]
    cel = getattr(odpowiedz, "turbo_odslona", None)
    if cel:
        # Rekord: uuid; kontener: (uuid, typ) → "uuid typ".
        wartosc = " ".join(map(str, cel)) if isinstance(cel, tuple) else str(cel)
        naglowki.append(f"{ODSLONA}: {wartosc}\r\n")
    blok = "".join(naglowki).encode()
    flagi, br, gz = SUROWA, b"", tresc
    # Jak GZipMiddleware: od 200 B i tylko wtedy, gdy gzip skraca treść.
    skompresowana = (
        gzip.compress(tresc, compresslevel=6, mtime=0)
        if len(tresc) >= MIN_KOMPRESJI
        else tresc
    )
    if len(skompresowana) < len(tresc):
        flagi, gz = 0, skompresowana
        br = brotli.compress(
            tresc, mode=brotli.MODE_TEXT, quality=settings.TURBO_CACHE_BROTLI
        )
    return b"".join(
        (
            NAGLOWEK.pack(
                WERSJA, flagi, odpowiedz.status_code, len(blok), len(br), len(gz)
            ),
            blok,
            br,
            gz,
        )
    )


def odpowiedz_z_wpisu(dane, request, etag, kodowanie, tresc=None):
    """Bajty z magazynu → odpowiedź (200 w kodowaniu ``kodowanie`` albo 304);
    None, gdy wpis jest z innej wersji formatu (strona wyrenderuje się od nowa).

    ``tresc``: treść bez kompresji, gdy jest pod ręką (chybienie)."""
    if len(dane) < NAGLOWEK.size or dane[0] != WERSJA:
        return None
    _, flagi, status, d_nagl, d_br, d_gz = NAGLOWEK.unpack_from(dane)
    poczatek = NAGLOWEK.size + d_nagl
    odpowiedz = HttpResponse(status=status)
    cel = None
    for linia in dane[NAGLOWEK.size : poczatek].decode().split("\r\n"):
        if not linia:
            continue
        nazwa, _, wartosc = linia.partition(": ")
        if nazwa == ODSLONA:
            cel = tuple(wartosc.split(" ")) if " " in wartosc else wartosc
        else:
            odpowiedz.headers[nazwa] = wartosc
    if cel is not None:
        odpowiedz.turbo_odslona = cel
    # 304 z nagłówków jak bez kompresji (mocny ETag, Vary widoku) — jak dotąd,
    # gdy get_conditional_response działał przed GZipMiddleware.
    # Bez dopasowania warunku zwraca tę samą odpowiedź.
    warunkowa = get_conditional_response(request, etag=etag, response=odpowiedz)
    if warunkowa is not odpowiedz:
        # 304: przeglądarka pokazuje stronę ze swojej pamięci, więc to też
        # odsłona — Angular liczy każde wyświetlenie (viewTrackerResolver).
        if cel is not None:
            warunkowa.turbo_odslona = cel
        return warunkowa
    gz = dane[poczatek + d_br : poczatek + d_br + d_gz]
    if flagi & SUROWA:
        kodowanie = ""
    if kodowanie == "br":
        odpowiedz.content = dane[poczatek : poczatek + d_br]
    elif kodowanie == "gzip":
        odpowiedz.content = gz
    else:
        if tresc is None:
            tresc = gz if flagi & SUROWA else gzip.decompress(gz)
        odpowiedz.content = tresc
        # Bez kompresji resztę (Vary: Accept-Encoding od 200 B) robi
        # GZipMiddleware, jak dla strony spoza cache.
        return odpowiedz
    # Jak GZipMiddleware dla skompresowanej odpowiedzi.
    patch_vary_headers(odpowiedz, ("Accept-Encoding",))
    odpowiedz.headers["ETag"] = "W/" + etag
    odpowiedz.headers["Content-Encoding"] = kodowanie
    return odpowiedz


# Przepis klucza: nazwy części w kolejności, w jakiej wchodzą do skrótu.
# Silnik przed Pythonem (silnik-rust/README.md) dostaje go z
# /__turbo__/silnik/kontekst i liczy klucz sam; nieznana nazwa = silnik
# oddaje stronę Pythonowi. Zmiana tu wymaga zmiany w silniku.
PRZEPIS_KLUCZA = (
    # Ten sam adres bywa obsłużony różnymi widokami (rekord w HTML i w formacie
    # wtyczki po nagłówku Accept).
    "widok",
    "adres",
    "jezyk",
    "hx",
    "wersja_wygladu",
    "czcionki",
    # Kolory i czcionki z panelu (dspace.cms.theme), tryb jasny/ciemny
    # i zestaw wybrany przez odwiedzającego.
    "wyglad",
    # Komunikat systemowy z panelu (turbo/alert.py).
    "komunikat",
    # Embargo mija o północy (strefa jak w widocznosc.DZIS), bez zmiany w bazie.
    "data",
    "odcisk",
)


def nazwa_widoku(widok):
    return f"{widok.__module__}.{widok.__qualname__}"


def czesci_klucza(request, widok, stan):
    """Części klucza strony według ``PRZEPIS_KLUCZA``."""
    return {
        "widok": nazwa_widoku(widok),
        "adres": request.get_full_path(),
        "jezyk": request.LANGUAGE_CODE,
        "hx": request.headers.get("HX-Request", ""),
        "wersja_wygladu": settings.TURBO_WERSJA_WYGLADU,
        "czcionki": str(settings.TURBO_APPEARANCE_FONTS),
        "wyglad": wyglad.klucz_cache(request),
        "komunikat": alert.klucz_cache(),
        "data": timezone.localdate().isoformat(),
        "odcisk": stan,
    }


def cache_strony(odcisk, *, ttl, max_age=60):
    def dekorator(widok):
        @functools.wraps(widok)
        def opakowanie(request, *args, **kwargs):
            if request.method not in ("GET", "HEAD") or not settings.TURBO_CACHE:
                return widok(request, *args, **kwargs)
            stan = odcisk(request, *args, **kwargs)
            if stan is None:
                return widok(request, *args, **kwargs)
            czesci = czesci_klucza(request, widok, stan)
            surowy = "|".join(czesci[nazwa] for nazwa in PRZEPIS_KLUCZA)
            skrot = hashlib.blake2b(surowy.encode(), digest_size=16).hexdigest()
            klucz = f"turbo:strona:{skrot}"
            etag = f'"{skrot}"'
            kodowanie = akceptowane(request.META.get("HTTP_ACCEPT_ENCODING"))

            odpowiedz = None
            if (dane := magazyn.pobierz(klucz)) is not None:
                odpowiedz = odpowiedz_z_wpisu(dane, request, etag, kodowanie)
                wynik = "hit"
            if odpowiedz is None:
                odpowiedz = widok(request, *args, **kwargs)
                if (
                    odpowiedz.status_code != 200
                    or odpowiedz.streaming
                    or odpowiedz.has_header("Content-Encoding")
                    # Ciasteczko jednego odwiedzającego nie może trafić do innych.
                    or odpowiedz.cookies
                ):
                    return odpowiedz
                odpowiedz["ETag"] = etag
                odpowiedz["Cache-Control"] = (
                    f"public, max-age={max_age}, stale-while-revalidate=300"
                )
                # Język (turbo/jezyk.py) pochodzi z ciasteczka albo Accept-Language.
                patch_vary_headers(
                    odpowiedz, ("Cookie", "Accept-Language", "HX-Request")
                )
                dane = zapakuj(odpowiedz)
                magazyn.zapisz(klucz, dane, ttl)
                odpowiedz = odpowiedz_z_wpisu(
                    dane, request, etag, kodowanie, odpowiedz.content
                )
                wynik = "miss"
            if odpowiedz.status_code != 304:
                odpowiedz["X-Turbo-Cache"] = wynik
            return odpowiedz

        return opakowanie

    return dekorator
