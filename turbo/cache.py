"""Cache całych stron dla anonimów, z kluczem, który sam się dezaktualizuje.

Wbudowany ``cache_page`` Django unieważnia tylko po czasie. Tu klucz zawiera
odcisk zmian obiektu (``odcisk(request, **kwargs)``), więc zmiana w DSpace
daje nową stronę od razu, a TTL jest tylko zabezpieczeniem.
"""

import functools
import hashlib

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from django.utils.cache import get_conditional_response, patch_vary_headers

from turbo import alert, wyglad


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
            etag = f'"{skrot}"'

            odpowiedz = cache.get(klucz)
            if odpowiedz is not None:
                odpowiedz["X-Turbo-Cache"] = "hit"
            else:
                odpowiedz = widok(request, *args, **kwargs)
                if odpowiedz.status_code != 200:
                    return odpowiedz
                odpowiedz["ETag"] = etag
                odpowiedz["Cache-Control"] = (
                    f"public, max-age={max_age}, stale-while-revalidate=300"
                )
                # Język (turbo/jezyk.py) pochodzi z ciasteczka albo Accept-Language.
                patch_vary_headers(
                    odpowiedz, ("Cookie", "Accept-Language", "HX-Request")
                )
                cache.set(klucz, odpowiedz, ttl)
                odpowiedz["X-Turbo-Cache"] = "miss"
            return (
                get_conditional_response(request, etag=etag, response=odpowiedz)
                or odpowiedz
            )

        return opakowanie

    return dekorator
