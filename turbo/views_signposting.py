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

import logging
import uuid as uuid_mod

import httpx
from django.conf import settings
from django.http import HttpResponse, StreamingHttpResponse
from django.views.decorators.http import require_safe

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


@require_safe
def do_rest(request):
    """Przekazuje żądanie do ``{DSPACE_REST_URL}/signposting/...`` jak proxy SSR."""
    k = rest.klient()
    zadanie = k.build_request(
        request.method,
        request.get_full_path_info(),
        headers={"Accept": request.headers.get("Accept", "*/*")},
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


def _z_bazy(request, uuid, typ, formatuj):
    """Odpowiedź z bazy albo z REST-u, gdy Turbo nie składa jej samo."""
    if settings.TURBO_SIGNPOSTING != "baza":
        return do_rest(request)
    uuid = str(uuid_mod.UUID(uuid))
    dane = signposting.dane_zestawu(uuid)
    if not signposting.publiczny(dane):
        return do_rest(request)
    return HttpResponse(
        formatuj(uuid, dane), content_type=f"{typ};charset=UTF-8", headers=BEZ_CACHE
    )


@require_safe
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


@require_safe
def zestaw(request, uuid):
    if not request.accepts("application/linkset"):
        return do_rest(request)
    return _z_bazy(
        request,
        uuid,
        "application/linkset",
        lambda u, dane: signposting.jako_linkset(signposting.zestawy(u, dane)),
    )


@require_safe
def zestaw_json(request, uuid):
    if not request.accepts("application/linkset+json"):
        return do_rest(request)
    return _z_bazy(
        request,
        uuid,
        "application/linkset+json",
        lambda u, dane: signposting.jako_linkset_json(signposting.zestawy(u, dane)),
    )
