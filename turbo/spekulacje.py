"""Speculation Rules: przeglądarka renderuje następną stronę z wyprzedzeniem.

Chrome i Edge (od 2023) czytają ``<script type="speculationrules">``: gdy
czytelnik najedzie na link (na telefonie: zacznie go dotykać), strona docelowa
renderuje się w tle i po kliknięciu pokazuje się od razu. Inne przeglądarki
blok ignorują.

Odsłony: żądanie z wyprzedzeniem ma nagłówek ``Sec-Purpose: prefetch``
(z ``;prerender`` przy renderowaniu). Wtedy serwer odsłony nie liczy, bo
czytelnik może nigdy nie kliknąć. Strona ma za to podpisany znacznik
(``<meta name="turbo-odslona">``), a skrypt w ``base.html`` wysyła go na
``/__turbo__/odslona`` dopiero, gdy czytelnik naprawdę na nią wszedł.
"""

import json
from functools import lru_cache

from django.conf import settings
from django.core import signing

SOL = "turbo.odslona"
TYPY = {"item", "community", "collection"}

# Ścieżki panelu, których Turbo nie obsługuje (przekierowanie do Angulara).
# communities, collections, community-list, info i statistics Turbo ma
# u siebie, więc tych nie wykluczamy.
_TURBO_U_SIEBIE = {"communities", "collections", "community-list", "info", "statistics"}


def z_wyprzedzeniem(request):
    """Czy to żądanie prefetch/prerender (przeglądarka zgaduje, czytelnik nie kliknął)."""
    return "prefetch" in request.headers.get("Sec-Purpose", "")


@lru_cache(maxsize=1)
def _reguly():
    # Import tutaj: turbo_site.urls importuje widoki, które importują ten moduł.
    from turbo_site.urls import DO_PANELU

    panel = [p for p in DO_PANELU.split("|") if p not in _TURBO_U_SIEBIE]
    wykluczone = [
        "/bitstreams/*",
        "/bitstream/*",
        "/__turbo__/*",
        *(f"/{p}" for p in panel),
        *(f"/{p}/*" for p in panel),
    ]
    reguly = {
        "prerender": [
            {
                "where": {
                    "and": [
                        {"href_matches": "/*"},
                        {"not": {"href_matches": wykluczone}},
                        # Linki w obszarach hx-boost otwiera htmx (podmiana
                        # fragmentu), więc wyrenderowana strona by się zmarnowała.
                        {
                            "not": {
                                "selector_matches": (
                                    '[hx-boost="true"] a:not([hx-boost="false"] a)'
                                )
                            }
                        },
                        {"not": {"selector_matches": "[rel~=nofollow], [download]"}},
                    ]
                },
                "eagerness": settings.TURBO_SPEKULACJE,
            }
        ]
    }
    # W <script> nie może wystąpić "</"; reguły są nasze, ale na wszelki wypadek.
    return json.dumps(reguly, separators=(",", ":")).replace("<", "\\u003c")


def reguly():
    """JSON do ``<script type="speculationrules">`` albo None, gdy wyłączone."""
    return _reguly() if settings.TURBO_SPEKULACJE else None


def znacznik_odslony(cel, typ="item"):
    """Podpisany znacznik odsłony do strony (None, gdy nie jest potrzebny)."""
    if not (settings.TURBO_SPEKULACJE and settings.TURBO_STATYSTYKI):
        return None
    return signing.dumps([str(cel), typ], salt=SOL)


def odczytaj_znacznik(znacznik):
    """(cel, typ) ze znacznika; BadSignature/ValueError, gdy podrobiony."""
    cel, typ = signing.loads(znacznik, salt=SOL)
    if typ not in TYPY:
        raise ValueError(f"nieznany typ odsłony: {typ}")
    return cel, typ
