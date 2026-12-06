"""``{dspace.ui.url}/signposting/*`` — adresy z nagłówka ``Link`` stron rekordów.

W Angularze te ścieżki obsługuje proxy serwera SSR (``server.ts``:
``router.use('/signposting**', createProxyMiddleware(...))``), które przekazuje
je bez zmian do ``/server/signposting/*`` backendu. Turbo robi to samo, ale
najczęstsze odpowiedzi składa z bazy:

- ``links/<uuid>``, ``linksets/<uuid>`` i ``linksets/<uuid>/json`` rekordu
  publicznego i odkrywalnego — z bazy (``turbo/signposting.py``), identycznie
  z REST-em (``tests/test_signposting_trasy.py``, każdy rekord bazy);
- wszystko inne — do REST-u, z tym samym statusem, typem treści i nagłówkami
  cache: ``describedby`` (crosswalk DataCite DSpace'a), linki pliku
  (``links/<uuid pliku>``), rekordy niepubliczne, wycofane i nieodkrywalne
  (o statusie, np. 401 dla anonima, decyduje REST), nieznane UUID, inny
  ``Accept`` niż typ, który Turbo składa (406 albo ``application/hal+json``).

Do REST-u idzie żądanie anonimowe: bez ciasteczek i nagłówków autoryzacji
czytelnika, więc nikt nie zobaczy przez Turbo więcej niż anonim w REST.
"""

import functools
import logging
import uuid as uuid_mod

import httpx
from django.conf import settings
from django.http import HttpResponse, StreamingHttpResponse

from turbo import rest, signposting

logger = logging.getLogger(__name__)

# Nagłówki odpowiedzi REST-u przekazywane czytelnikowi. Bez Set-Cookie
# (XSRF backendu) i nagłówków połączenia.
NAGLOWKI_REST = (
    "Content-Type",
    "Cache-Control",
    "Expires",
    "Pragma",
    "ETag",
    "Last-Modified",
    "Content-Language",
    "Content-Disposition",
    "Allow",
    # CORS według rest.cors.allowed-origins DSpace'a.
    "Vary",
    "Access-Control-Allow-Origin",
    "Access-Control-Allow-Credentials",
    "Access-Control-Allow-Methods",
    "Access-Control-Allow-Headers",
    "Access-Control-Expose-Headers",
    "Access-Control-Max-Age",
)

# Nagłówki żądania, które idą do REST-u (bez ciasteczek czytelnika).
NAGLOWKI_ZADANIA = (
    "Origin",
    "Access-Control-Request-Method",
    "Access-Control-Request-Headers",
)

# Spring Security DSpace'a dokłada je do każdej odpowiedzi REST-u.
BEZ_CACHE = {
    "Cache-Control": "no-cache, no-store, max-age=0, must-revalidate",
    "Pragma": "no-cache",
    "Expires": "0",
}


def _tresc(odpowiedz):
    try:
        yield from odpowiedz.iter_bytes()
    finally:
        odpowiedz.close()


def do_rest(request):
    """Przekazuje żądanie do ``{DSPACE_REST_URL}/signposting/...`` jak proxy SSR.

    Każdą metodą, jak proxy Angulara: na POST i inne odpowiada więc sam DSpace
    (403, brak tokenu XSRF), tak samo jak dotąd.
    """
    k = rest.klient()
    zadanie = k.build_request(
        request.method,
        request.get_full_path_info(),
        headers={
            "Accept": request.headers.get("Accept", "*/*"),
            **{n: request.headers[n] for n in NAGLOWKI_ZADANIA if n in request.headers},
        },
        content=request.body or None,
    )
    try:
        odpowiedz = k.send(zadanie, stream=True)
    except httpx.HTTPError as blad:
        logger.warning("Signposting %s: REST niedostępny: %s", request.path, blad)
        return HttpResponse(status=502)
    wynik = StreamingHttpResponse(_tresc(odpowiedz), status=odpowiedz.status_code)
    if "Content-Type" not in odpowiedz.headers:
        del wynik["Content-Type"]
    for naglowek in NAGLOWKI_REST:
        if naglowek in odpowiedz.headers:
            wynik[naglowek] = odpowiedz.headers[naglowek]
    return wynik


def _odczyt(widok):
    """GET/HEAD składa Turbo; inne metody idą do REST-u (ta sama odpowiedź co w DSpace)."""

    @functools.wraps(widok)
    def opakowanie(request, *args, **kwargs):
        if request.method not in ("GET", "HEAD"):
            return do_rest(request)
        return widok(request, *args, **kwargs)

    return opakowanie


def _z_bazy(request, uuid, typ, formatuj):
    """Odpowiedź z bazy albo z REST-u, gdy Turbo nie składa jej samo."""
    # Origin: żądanie z przeglądarki z innej domeny — nagłówki CORS ustala
    # konfiguracja DSpace'a (rest.cors.allowed-origins), więc odpowiada REST.
    if settings.TURBO_SIGNPOSTING != "baza" or "Origin" in request.headers:
        return do_rest(request)
    uuid = str(uuid_mod.UUID(uuid))
    dane = signposting.dane_zestawu(uuid)
    if not signposting.publiczny(dane) or (
        typ != "application/json" and signposting.plik_w_kilku_pakietach(uuid)
    ):
        return do_rest(request)
    return HttpResponse(
        formatuj(uuid, dane), content_type=f"{typ};charset=UTF-8", headers=BEZ_CACHE
    )


@_odczyt
def linki(request, uuid):
    # Spring wybiera między application/json a application/hal+json według
    # Accept; Turbo składa tylko pierwszy.
    if (
        request.get_preferred_type(["application/json", "application/hal+json"])
        != "application/json"
    ):
        return do_rest(request)
    return _z_bazy(
        request,
        uuid,
        "application/json",
        lambda u, dane: signposting.jako_links_json(signposting.linki(u, dane)),
    )


@_odczyt
def zestaw(request, uuid):
    if not request.accepts("application/linkset"):
        return do_rest(request)
    return _z_bazy(
        request,
        uuid,
        "application/linkset",
        lambda u, dane: signposting.jako_linkset(signposting.zestawy(u, dane)),
    )


@_odczyt
def zestaw_json(request, uuid):
    if not request.accepts("application/linkset+json"):
        return do_rest(request)
    return _z_bazy(
        request,
        uuid,
        "application/linkset+json",
        lambda u, dane: signposting.jako_linkset_json(signposting.zestawy(u, dane)),
    )
