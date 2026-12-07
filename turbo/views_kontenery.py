"""Strony zbiorów i kolekcji oraz lista zbiorów — adresy jak w Angularze.

- ``/community-list`` — drzewo zbiorów i kolekcji,
- ``/communities/<uuid>`` i ``/communities/<uuid>/search`` — zakładka
  wyszukiwania w zbiorze (domyślna w Angularze),
- ``/communities/<uuid>/subcoms-cols`` — podzbiory i kolekcje,
- ``/communities/<uuid>/browse/<indeks>`` — przeglądanie w zbiorze,
- to samo dla ``/collections/<uuid>`` (bez ``subcoms-cols``).

Reszta ścieżek pod zbiorem (edit, delete, auditlogs, create, …) idzie do panelu.
"""

from django.http import Http404
from django.shortcuts import render
from django.utils.translation import gettext_lazy as _

from turbo import kontenery, rest, solr, spekulacje
from turbo.baza import wiersz
from turbo.cache import cache_strony
from turbo.menu import ETYKIETY_INDEKSOW
from turbo.rekord import jako_uuid
from turbo.views import do_panelu
from turbo.views_szukaj import (
    generacja,
    kontekst_przegladania,
    kontekst_wyszukiwania,
    przekierowanie_formularzy,
)

SQL_ODCISK = """
    select coalesce(max(v.metadata_value_id), 0), count(*)
      from metadatavalue v where v.dspace_object_id = %(uuid)s
"""


def _odcisk_listy(request, *args, **kwargs):
    return generacja()


def _odcisk_kontenera(request, rodzaj, uuid, *args, **kwargs):
    """Zmiana rekordów (generacja) albo metadanych samego zbioru = nowa strona."""
    uuid = jako_uuid(uuid)
    if not uuid:
        return None
    return f"{generacja()}|{wiersz(SQL_ODCISK, {'uuid': uuid})}"


@cache_strony(_odcisk_listy, ttl=300, max_age=60)
def lista_zbiorow(request):
    return render(
        request,
        "turbo/lista_zbiorow.html",
        {"zbiory": kontenery.drzewo_zbiorow()},
    )


def _zakladki(strona):
    """Zakładki jak ComcolPageBrowseByComponent (domyślna: wyszukiwanie)."""
    zakladki = [("search", _("Search"), f"{strona.sciezka}/search")]
    if strona.rodzaj == kontenery.ZBIORY:
        zakladki.append(
            (
                "subcoms-cols",
                _("Subcommunities and Collections"),
                f"{strona.sciezka}/subcoms-cols",
            )
        )
    for indeks in solr.konfiguracja().indeksy:
        zakladki.append(
            (
                f"browse/{indeks}",
                ETYKIETY_INDEKSOW.get(indeks, indeks),
                f"{strona.sciezka}/browse/{indeks}",
            )
        )
    return zakladki


@cache_strony(_odcisk_kontenera, ttl=300, max_age=60)
def _kontener(request, rodzaj, uuid, sekcja="search", indeks=None):
    uuid = jako_uuid(uuid)
    if not uuid:
        raise Http404
    strona = kontenery.wczytaj(uuid, rodzaj)
    if strona is None:
        raise Http404
    if not strona.publiczny:
        return do_panelu(request)  # logowanie jest w panelu

    kontekst = {
        "strona": strona,
        "kontener": True,
        "znacznik_odslony": spekulacje.znacznik_odslony(
            strona.uuid, strona.typ_angulara
        ),
        "zakladki": _zakladki(strona),
        "biezaca": f"browse/{indeks}" if indeks else sekcja,
    }
    if sekcja == "search":
        kontekst.update(
            kontekst_wyszukiwania(
                request, scope=strona.uuid, konfiguracja=strona.typ_angulara
            )
        )
        kontekst["czesc"] = "turbo/_wyszukiwanie.html"
    elif sekcja == "subcoms-cols":
        if rodzaj != kontenery.ZBIORY:
            raise Http404
        kontekst["dzieci"] = kontenery.dzieci(strona.uuid)
        kontekst["czesc"] = "turbo/_zbiory_i_kolekcje.html"
    else:
        szablon, kontekst_p = kontekst_przegladania(request, indeks, scope=strona.uuid)
        kontekst.update(kontekst_p)
        kontekst["czesc"] = szablon
    kontekst["kontener"] = True
    odpowiedz = render(request, "turbo/kontener.html", kontekst)
    odpowiedz.turbo_odslona = (strona.uuid, strona.typ_angulara)
    return odpowiedz


def kontener(request, rodzaj, uuid, sekcja="search", indeks=None):
    if sekcja == "search" and (przekierowanie := przekierowanie_formularzy(request)):
        return przekierowanie
    odpowiedz = _kontener(request, rodzaj, uuid, sekcja=sekcja, indeks=indeks)
    # Angular liczy odsłonę zbioru na każdej zakładce (viewTrackerResolver).
    cel = getattr(odpowiedz, "turbo_odslona", None)
    if (
        cel
        and odpowiedz.status_code in (200, 304)
        and request.method == "GET"
        and not spekulacje.z_wyprzedzeniem(request)
    ):
        rest.zarejestruj_odslone(request, cel[0], typ=cel[1])
    return odpowiedz
