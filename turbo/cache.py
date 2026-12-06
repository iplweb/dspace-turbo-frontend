"""Cache całych stron dla anonimów, z kluczem, który sam się dezaktualizuje.

Wbudowany ``cache_page`` Django unieważnia tylko po czasie. Tu klucz zawiera
odcisk zmian obiektu (``odcisk(request, **kwargs)``), więc zmiana w DSpace
daje nową stronę od razu, a TTL jest tylko zabezpieczeniem.

Strona trafia do magazynu (``turbo.magazyn``) już skompresowana — Brotli
i gzip, raz, przy chybieniu — jako jeden ciąg bajtów, bez pickle::

    nagłówek  >BHIII: wersja formatu, status, długości: nagłówków, br, gzip
    nagłówki  UTF-8, "Nazwa: wartość\\r\\n" (z X-Turbo-Odslona, patrz niżej)
    br        treść skompresowana Brotli
    gzip      treść skompresowana gzip

Trafienie to wycięcie kawałków i wybór kodowania z Accept-Encoding
(br > gzip > bez kompresji: rozpakowany gzip, rzadkie). Odpowiedź ma
Content-Encoding, więc GZipMiddleware jej nie rusza.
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
NAGLOWEK = struct.Struct(">BHIII")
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
    """Odpowiedź widoku → (bajty do magazynu, treść bez kompresji)."""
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
    br = brotli.compress(
        tresc, mode=brotli.MODE_TEXT, quality=settings.TURBO_CACHE_BROTLI
    )
    gz = gzip.compress(tresc, compresslevel=6, mtime=0)
    dane = b"".join(
        (
            NAGLOWEK.pack(WERSJA, odpowiedz.status_code, len(blok), len(br), len(gz)),
            blok,
            br,
            gz,
        )
    )
    return dane, tresc


def odpakuj(dane, kodowanie, tresc=None):
    """Bajty z magazynu → HttpResponse w kodowaniu ``kodowanie``; None, gdy
    format jest z innej wersji (strona wyrenderuje się od nowa)."""
    if len(dane) < NAGLOWEK.size or dane[0] != WERSJA:
        return None
    _, status, d_nagl, d_br, d_gz = NAGLOWEK.unpack_from(dane)
    poczatek = NAGLOWEK.size + d_nagl
    if kodowanie == "br":
        cialo = dane[poczatek : poczatek + d_br]
    elif kodowanie == "gzip":
        cialo = dane[poczatek + d_br : poczatek + d_br + d_gz]
    elif tresc is not None:
        cialo = tresc
    else:
        cialo = gzip.decompress(dane[poczatek + d_br : poczatek + d_br + d_gz])
    odpowiedz = HttpResponse(cialo, status=status)
    cel = None
    for linia in dane[NAGLOWEK.size : poczatek].decode().split("\r\n"):
        if not linia:
            continue
        nazwa, _, wartosc = linia.partition(": ")
        if nazwa == ODSLONA:
            cel = tuple(wartosc.split(" ")) if " " in wartosc else wartosc
        else:
            odpowiedz.headers[nazwa] = wartosc
    if kodowanie:
        odpowiedz.headers["Content-Encoding"] = kodowanie
    if cel is not None:
        odpowiedz.turbo_odslona = cel
    return odpowiedz


def cache_strony(odcisk, *, ttl, max_age=60):
    def dekorator(widok):
        @functools.wraps(widok)
        def opakowanie(request, *args, **kwargs):
            if request.method not in ("GET", "HEAD") or not settings.TURBO_CACHE:
                return widok(request, *args, **kwargs)
            stan = odcisk(request, *args, **kwargs)
            if stan is None:
                return widok(request, *args, **kwargs)
            surowy = "|".join(
                (
                    # Ten sam adres bywa obsłużony różnymi widokami (rekord
                    # w HTML i w formacie wtyczki po nagłówku Accept).
                    f"{widok.__module__}.{widok.__qualname__}",
                    request.get_full_path(),
                    request.LANGUAGE_CODE,
                    request.headers.get("HX-Request", ""),
                    settings.TURBO_WERSJA_WYGLADU,
                    str(settings.TURBO_APPEARANCE_FONTS),
                    # Kolory i czcionki z panelu (dspace.cms.theme), tryb
                    # jasny/ciemny i zestaw wybrany przez odwiedzającego.
                    wyglad.klucz_cache(request),
                    # Komunikat systemowy z panelu (turbo/alert.py).
                    alert.klucz_cache(),
                    # Embargo mija o północy (strefa jak w widocznosc.DZIS),
                    # bez zmiany w bazie.
                    timezone.localdate().isoformat(),
                    stan,
                )
            )
            skrot = hashlib.blake2b(surowy.encode(), digest_size=16).hexdigest()
            klucz = f"turbo:strona:{skrot}"
            # Słaby: br, gzip i treść bez kompresji to ta sama strona.
            etag = f'W/"{skrot}"'
            kodowanie = akceptowane(request.META.get("HTTP_ACCEPT_ENCODING"))

            odpowiedz = None
            if (dane := magazyn.pobierz(klucz)) is not None:
                odpowiedz = odpakuj(dane, kodowanie)
            if odpowiedz is not None:
                odpowiedz["X-Turbo-Cache"] = "hit"
            else:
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
                    odpowiedz,
                    ("Cookie", "Accept-Language", "HX-Request", "Accept-Encoding"),
                )
                dane, tresc = zapakuj(odpowiedz)
                magazyn.zapisz(klucz, dane, ttl)
                odpowiedz = odpakuj(dane, kodowanie, tresc)
                odpowiedz["X-Turbo-Cache"] = "miss"
            nie_zmieniona = get_conditional_response(
                request, etag=etag, response=odpowiedz
            )
            if nie_zmieniona is None:
                return odpowiedz
            # 304 też jest odsłoną (widoki rekordu i kontenera liczą 200 i 304).
            if cel := getattr(odpowiedz, "turbo_odslona", None):
                nie_zmieniona.turbo_odslona = cel
            return nie_zmieniona

        return opakowanie

    return dekorator
