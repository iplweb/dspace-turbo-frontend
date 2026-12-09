"""Przepis klucza cache dla silnika przed Turbo (``silnik-go/``, ``silnik-rust/``).

Silnik (serwer HTTP przed gunicornem) sam odpowiada na trafienia w cache
stron rekordów: liczy klucz tak jak ``turbo.cache.cache_strony``. Większość
części klucza umie policzyć sam (adres, język, HX-Request, data, odcisk
z bazy), ale kilka zna tylko Python:

- ``TURBO_WERSJA_WYGLADU`` (skrót plików szablonów, motywu i wtyczek),
- wersja wyglądu z panelu (``dspace.cms.theme`` po walidacji) i to, czy
  motyw pozwala przełączać tryb jasny/ciemny,
- wersja komunikatu systemowego (treść po ``nh3.clean``) i koniec odliczania,
- ustawienia: języki, strefa, statystyki, Signposting, formaty wtyczek.

Ten widok podaje je jednym JSON-em. Silnik pyta o niego co kilka sekund
(``SILNIK_PRZEPIS_CO``) i bez aktualnego przepisu nie odpowiada z cache sam,
tylko przekazuje żądania do Pythona. Wersja kontraktu: ``WERSJA``; zmiana
znaczenia pola = nowa wersja, a silnik nie zna nowej → wszystko do Pythona.

Pola wspólne obu silników są te same (kontrakt z silnik-go). silnik-rust
korzysta dodatkowo z (Go je pomija):

- ``przepis``: nazwy części klucza w kolejności (``cache.PRZEPIS_KLUCZA``) —
  silnik składa klucz według tej listy, a nieznana nazwa = wszystko do Pythona;
- ``sql``: teksty zapytań (odcisk, custom URL, Signposting) w stylu psycopg,
  żeby silnik pytał bazę dokładnie tym samym SQL-em co Turbo;
- ``formaty_rekordu``: rozszerzenie → typ MIME (adresy ``/items/<id>.<ext>``);
- ``signposting.pola`` i ``signposting.relacja``: parametry ``SQL_ZESTAWU``.
"""

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.utils import translation

from turbo import alert, cache, signposting, wtyczki
from turbo.rekord import SQL_ODCISK, SQL_PO_CUSTOM_URL
from turbo.signposting import mapa_typow
from turbo.wyglad import motyw as M
from turbo.wyglad import wyglad_dla

WERSJA = 1


def _wyglad(request):
    _, motyw, wersja = wyglad_dla(request)
    return {"wersja": wersja, "przelacznik": bool(motyw["scheme"]["toggle"])}


def _naglowki_bezpieczenstwa():
    """Nagłówki, które SecurityMiddleware dokłada do każdej odpowiedzi.

    Liczone przez sam middleware na pustej odpowiedzi, więc zawsze zgodne
    z ustawieniami SECURE_*. HSTS tylko przy https (adres publiczny)."""
    from django.middleware.security import SecurityMiddleware
    from django.test import RequestFactory

    https = settings.TURBO_PUBLIC_URL.startswith("https://")
    request = RequestFactory().get("/", secure=https)
    odpowiedz = SecurityMiddleware(lambda r: HttpResponse()).process_response(
        request, HttpResponse()
    )
    return [[k, v] for k, v in odpowiedz.items() if k.lower() != "content-type"]


def _dozwolone_hosty():
    # Jak HttpRequest.get_host: przy DEBUG i pustej liście — localhost.
    hosty = list(settings.ALLOWED_HOSTS)
    if settings.DEBUG and not hosty:
        hosty = [".localhost", "127.0.0.1", "[::1]"]
    return hosty


def _widok_rekordu():
    from turbo.views import _strona_rekordu

    return cache.nazwa_widoku(_strona_rekordu)


def przepis():
    # Żądanie bez ciasteczek: wygląd domyślny (z panelu, pliku albo zestawu).
    wyglad = _wyglad(HttpRequest())
    zestawy = None
    if settings.TURBO_THEME_PICKER:
        zestawy = {}
        for nazwa in M.zestawy():
            r = HttpRequest()
            r.COOKIES["turboTheme"] = nazwa
            zestawy[nazwa] = _wyglad(r)
    komunikat = alert.aktywny()
    jezyki = []
    for kod in settings.TURBO_LANGUAGES:
        # request.LANGUAGE_CODE po translation.activate (np. pt-BR → pt-br).
        with translation.override(kod):
            jezyki.append([kod, translation.get_language()])
    with translation.override(settings.LANGUAGE_CODE):
        domyslny = translation.get_language()
    return {
        "wersja": WERSJA,
        "cache": settings.TURBO_CACHE,
        "widok_rekordu": _widok_rekordu(),
        "wersja_wygladu": settings.TURBO_WERSJA_WYGLADU,
        "fonty": str(settings.TURBO_APPEARANCE_FONTS),
        "jezyki": jezyki,
        "jezyk_domyslny": domyslny,
        "wyglad": wyglad,
        "zestawy": zestawy,
        "komunikat": (
            {
                "wersja": komunikat.wersja,
                "odliczanie_do": komunikat.odliczanie_iso or None,
            }
            if komunikat
            else None
        ),
        "strefa": settings.TIME_ZONE,
        "dozwolone_hosty": _dozwolone_hosty(),
        "publiczny_url": settings.TURBO_PUBLIC_URL,
        "naglowki_bezpieczenstwa": _naglowki_bezpieczenstwa(),
        "statystyki": settings.TURBO_STATYSTYKI,
        "spekulacje": bool(settings.TURBO_SPEKULACJE),
        "formaty": sorted({typ for typ, _ in wtyczki.formaty_rekordu().values()}),
        # Dalej: pola tylko dla silnik-rust (opis w docstringu modułu).
        "przepis": list(cache.PRZEPIS_KLUCZA),
        "formaty_rekordu": {r: t for r, (t, _) in wtyczki.formaty_rekordu().items()},
        "sql": {
            "odcisk": SQL_ODCISK,
            "po_custom_url": SQL_PO_CUSTOM_URL,
            "signposting_zestaw": signposting.SQL_ZESTAWU,
            "plik_w_kilku_pakietach": signposting.SQL_PLIK_W_KILKU_PAKIETACH,
        },
        "signposting": {
            "tryb": settings.TURBO_SIGNPOSTING,
            "ui": settings.DSPACE_UI_URL,
            "sciezka": settings.DSPACE_SIGNPOSTING_PATH,
            "limit_plikow": settings.DSPACE_SIGNPOSTING_LIMIT_PLIKOW,
            "describedby_mime": settings.DSPACE_SIGNPOSTING_DESCRIBEDBY_MIME,
            "describedby_profil": settings.DSPACE_SIGNPOSTING_DESCRIBEDBY_PROFILE,
            "mapa_typow": mapa_typow(),
            "pola": signposting.POLA,
            "relacja": signposting.POLE_AUTORA.split(".", 1)[1],
        },
    }


def widok_przepisu(request):
    # Tylko dla silnika, który pyta gunicorna wprost. Żądanie przez proxy (silnik,
    # nginx, Caddy: wszystkie dopisują X-Forwarded-For) przyszło spoza serwera:
    # 404, jak w deploy/nginx/turbo.conf. Przepis zawiera SQL, hosty i ustawienia.
    if "HTTP_X_FORWARDED_FOR" in request.META:
        raise Http404
    return JsonResponse(przepis())
