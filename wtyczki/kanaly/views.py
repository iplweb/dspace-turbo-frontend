"""Kanały i eksport wyników. Rekordy tylko z wyszukiwarki (solr.szukaj: filtr
widoczności jak na /search) i turbo.wtyczki.rekordy_publiczne."""

import csv
import datetime
import io

from django.conf import settings
from django.http import Http404, HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.feedgenerator import Atom1Feed, Rss201rev2Feed
from django.utils.translation import gettext as _

from turbo import solr
from turbo.cache import cache_strony
from turbo.kontenery import wczytaj as wczytaj_kontener
from turbo.rekord import jako_uuid
from turbo.views_szukaj import generacja
from turbo.wtyczki import rekordy_publiczne
from wtyczki.cytowania import csl as C
from wtyczki.cytowania import formaty as F

FORMATY = {
    "bib": ("application/x-bibtex; charset=utf-8", "bib"),
    "ris": ("application/x-research-info-systems; charset=utf-8", "ris"),
    "csv": ("text/csv; charset=utf-8", "csv"),
}
KOLUMNY = (
    ("uri", lambda r, d: r.pierwsza("dc.identifier.uri")),
    ("title", lambda r, d: d.get("title")),
    (
        "authors",
        lambda r, d: "; ".join(r.wartosci("dc.contributor.author", "dc.creator")),
    ),
    ("editors", lambda r, d: "; ".join(r.wartosci("dc.contributor.editor"))),
    ("date", lambda r, d: r.pierwsza("dc.date.issued")),
    ("type", lambda r, d: "; ".join(r.wartosci("dc.type"))),
    ("container", lambda r, d: d.get("container-title")),
    ("publisher", lambda r, d: d.get("publisher")),
    ("doi", lambda r, d: d.get("DOI")),
    ("isbn", lambda r, d: d.get("ISBN")),
    ("issn", lambda r, d: d.get("ISSN")),
    ("language", lambda r, d: d.get("language")),
    ("keywords", lambda r, d: "; ".join(r.wartosci("dc.subject"))),
    ("abstract", lambda r, d: d.get("abstract")),
)


def _odcisk(request, *args, **kwargs):
    return generacja()


def _zakres(request):
    """Publiczny zbiór albo kolekcja z ?scope=; None bez parametru."""
    if not (surowy := request.GET.get("scope")):
        return None
    uuid = jako_uuid(surowy)
    for rodzaj in ("communities", "collections"):
        if uuid and (strona := wczytaj_kontener(uuid, rodzaj)) is not None:
            if not strona.publiczny:
                break
            return strona
    raise Http404


@cache_strony(_odcisk, ttl=600, max_age=300)
def kanal(request, format):
    zakres = _zakres(request)
    wynik = solr.szukaj(
        scope=zakres.uuid if zakres else None,
        na_stronie=settings.TURBO_KANALY_LICZBA,
        sortowanie="dc.date.accessioned_dt desc",
    )
    rekordy = rekordy_publiczne(wynik.uuidy, request)
    klasa = Atom1Feed if format == "atom" else Rss201rev2Feed
    tytul = " · ".join(
        x for x in (zakres.nazwa if zakres else None, settings.TURBO_NAZWA) if x
    )
    kanal = klasa(
        title=tytul,
        link=request.build_absolute_uri(zakres.sciezka if zakres else "/"),
        description=_("Recent items"),
        language=request.LANGUAGE_CODE,
        feed_url=request.build_absolute_uri(),
    )
    for r in rekordy:
        dodano = r.pierwsza("dc.date.accessioned")
        kanal.add_item(
            title=r.pierwsza("dc.title") or r.uuid,
            link=request.build_absolute_uri(r.sciezka),
            unique_id=request.build_absolute_uri(r.sciezka),
            description=r.pierwsza("dc.description.abstract") or "",
            author_name="; ".join(r.wartosci("dc.contributor.author", "dc.creator"))
            or None,
            pubdate=_data(dodano),
            updateddate=r.ostatnia_zmiana,
            categories=r.wartosci("dc.subject"),
        )
    odpowiedz = HttpResponse(content_type=kanal.content_type)
    kanal.write(odpowiedz, "utf-8")
    return odpowiedz


def _data(tekst):
    if tekst and (d := parse_datetime(tekst)):
        return d if timezone.is_aware(d) else timezone.make_aware(d, datetime.UTC)
    return None


def _parametry_wyszukiwania(request):
    get = request.GET
    kfg = solr.konfiguracja("default")
    pole = get.get("spc.sf") or kfg.sortowania[0][0]
    if pole not in [n for n, _ in kfg.sortowania]:
        pole = kfg.sortowania[0][0]
    kierunek = "asc" if (get.get("spc.sd") or "").lower() == "asc" else "desc"
    return {
        "zapytanie": get.get("query", ""),
        "filtry": solr.filtry_z_adresu(get),
        "sortowanie": f"{solr.pole_sortowania(pole)} {kierunek}",
    }


@cache_strony(_odcisk, ttl=600, max_age=60)
def eksport(request, format):
    if format not in FORMATY:
        raise Http404
    zakres = _zakres(request)
    wynik = solr.szukaj(
        scope=zakres.uuid if zakres else None,
        na_stronie=settings.TURBO_KANALY_EKSPORT_MAKS,
        **_parametry_wyszukiwania(request),
    )
    rekordy = rekordy_publiczne(wynik.uuidy, request)
    pary = [(r, C.rekord_csl(r)) for r in rekordy]
    if format == "bib":
        tresc = _bibtex(pary)
    elif format == "ris":
        tresc = "".join(F.ris(d) for _r, d in pary)
    else:
        tresc = _csv(pary, request)
    typ, rozszerzenie = FORMATY[format]
    odpowiedz = HttpResponse(tresc, content_type=typ)
    odpowiedz["Content-Disposition"] = f'attachment; filename="wyniki.{rozszerzenie}"'
    if wynik.razem > len(wynik.uuidy):
        # Ile pominięto przez limit (TURBO_KANALY_EKSPORT_MAKS).
        odpowiedz["X-Turbo-Eksport"] = f"{len(wynik.uuidy)}/{wynik.razem}"
    return odpowiedz


def _komorka(wartosc):
    """Tekst do CSV; formuła (=, +, -, @ na początku) jako tekst: arkusz jej nie
    wykona (CSV injection)."""
    wartosc = wartosc or ""
    return "'" + wartosc if wartosc[:1] in ("=", "+", "-", "@", "\t", "\r") else wartosc


def _bibtex(pary):
    """Wpisy BibTeX z unikalnymi kluczami (Nowak2020, Nowak2020a, ...)."""
    wpisy, uzyte = [], set()
    for r, d in pary:
        wpis = F.bibtex(d, r.pierwsza("dc.type") or "")
        naglowek, _, reszta = wpis.partition(",")
        typ, _, klucz = naglowek.partition("{")
        nowy, n = klucz, 0
        while nowy in uzyte:
            nowy = (
                klucz
                + "abcdefghijklmnopqrstuvwxyz"[n % 26]
                + ("" if n < 26 else str(n // 26))
            )
            n += 1
        uzyte.add(nowy)
        wpisy.append(f"{typ}{{{nowy},{reszta}")
    return "\n".join(wpisy)


def _csv(pary, request):
    bufor = io.StringIO()
    zapis = csv.writer(bufor)
    zapis.writerow(["url", *(k for k, _f in KOLUMNY)])
    for r, d in pary:
        zapis.writerow(
            [
                request.build_absolute_uri(r.sciezka),
                *(_komorka(f(r, d)) for _k, f in KOLUMNY),
            ]
        )
    # BOM: Excel inaczej czyta polskie znaki jako cp1250.
    return "﻿" + bufor.getvalue()
