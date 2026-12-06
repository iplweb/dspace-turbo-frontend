"""Okno cytowań (fragment HTMX albo cała strona bez JS) i pliki BibTeX/RIS.

Dane rekordu wyłącznie przez turbo.wtyczki.rekord_publiczny (widoczność jak
na stronie rekordu); cache jak strona rekordu (odcisk zmian rekordu).
"""

import re

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext as _

from turbo.cache import cache_strony
from turbo.wtyczki import odcisk_rekordu, rekord_publiczny

from . import csl as C
from . import formaty


def _nazwy_brakow(braki):
    nazwy = {"title": _("title"), "author": _("author or editor"), "date": _("date")}
    return ", ".join(nazwy[b] for b in braki)


@cache_strony(odcisk_rekordu, ttl=3600)
def cytowania(request, identyfikator):
    rekord = rekord_publiczny(identyfikator, request)
    dane = C.rekord_csl(rekord, settings.TURBO_CYTOWANIA_UCZELNIA)
    kontekst = {
        "rekord": rekord,
        "cytowania": [
            (s, tekst)
            for s in formaty.style()
            if (tekst := formaty.cytowanie(dane, s, request.LANGUAGE_CODE))
        ],
        "braki": _nazwy_brakow(C.braki(dane)),
    }
    szablon = (
        "cytowania/_okno.html"
        if request.headers.get("HX-Request")
        else ("cytowania/strona.html")
    )
    return render(request, szablon, kontekst)


TYPY_PLIKOW = {
    "bib": "application/x-bibtex; charset=utf-8",
    "ris": "application/x-research-info-systems; charset=utf-8",
}


@cache_strony(odcisk_rekordu, ttl=3600)
def pobierz(request, identyfikator, format):
    rekord = rekord_publiczny(identyfikator, request)
    dane = C.rekord_csl(rekord, settings.TURBO_CYTOWANIA_UCZELNIA)
    if format == "bib":
        tresc = formaty.bibtex(dane, " ".join(rekord.wartosci("dc.type")))
    else:
        tresc = formaty.ris(dane)
    tytul = (dane.get("title") or "citation")[:50]
    nazwa = re.sub(r"[^A-Za-z0-9]+", "_", tytul).strip("_") or "citation"
    odpowiedz = HttpResponse(tresc, content_type=TYPY_PLIKOW[format])
    odpowiedz["Content-Disposition"] = f'attachment; filename="{nazwa}.{format}"'
    return odpowiedz
