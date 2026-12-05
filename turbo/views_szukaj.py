"""Wyszukiwarka (/search) i przeglądanie (/browse/<id>) — parametry jak w Angularze."""

from django.core.cache import cache
from django.http import Http404
from django.shortcuts import render
from django.utils.http import urlencode

from turbo import slowniki, solr
from turbo.baza import wiersz
from turbo.cache import cache_strony
from turbo.metadane import jezyk_dspace
from turbo.rekord import jako_uuid, skroty_rekordow
from turbo.templatetags.turbo import angular
from turbo.views import do_panelu

NA_STRONIE = (10, 20, 40, 60, 80, 100)


def generacja():
    """Znacznik „coś się zmieniło w repozytorium” dla cache list.

    max(item.last_modified), liczony najwyżej raz na 30 s. Zmiana dowolnego
    rekordu odświeża wyszukiwarkę i przeglądanie w ciągu pół minuty.
    """
    klucz = "turbo:generacja"
    if (g := cache.get(klucz)) is None:
        g = str(wiersz("select max(last_modified) from item")[0])
        cache.set(klucz, g, 30)
    return g


def _odcisk_listy(request, *args, **kwargs):
    return generacja()


def _liczba(get, klucz, domyslna, minimum=1, maksimum=None):
    try:
        wartosc = int(get.get(klucz, domyslna))
    except ValueError:
        return domyslna
    wartosc = max(minimum, wartosc)
    return min(wartosc, maksimum) if maksimum else wartosc


def _adres(request, **zmiany):
    """Bieżący adres ze zmienionymi parametrami (None = usuń parametr)."""
    get = request.GET.copy()
    for klucz, wartosc in zmiany.items():
        klucz = klucz.replace("__", ".")
        if wartosc is None:
            get.pop(klucz, None)
        else:
            get[klucz] = wartosc
    return f"{request.path}?{get.urlencode()}" if get else request.path


def _paginacja(request, prefiks, strona, na_stronie, razem):
    ostatnia = max(1, (razem + na_stronie - 1) // na_stronie)
    okno = range(max(1, strona - 2), min(ostatnia, strona + 2) + 1)
    return {
        "strona": strona,
        "ostatnia": ostatnia,
        "razem": razem,
        "od": (strona - 1) * na_stronie + 1 if razem else 0,
        "do": min(strona * na_stronie, razem),
        "poprzednia": _adres(request, **{f"{prefiks}__page": str(strona - 1)})
        if strona > 1
        else None,
        "nastepna": _adres(request, **{f"{prefiks}__page": str(strona + 1)})
        if strona < ostatnia
        else None,
        "strony": [
            (n, _adres(request, **{f"{prefiks}__page": str(n)}), n == strona)
            for n in okno
        ],
    }


# --- wyszukiwarka ------------------------------------------------------------------


def kontekst_wyszukiwania(request, *, scope=None, konfiguracja="default"):
    """Wyniki, fasety, filtry i paginacja jak w ds-search Angulara.

    ``scope``: UUID zbioru albo kolekcji (strony zbiorów podają go same, jak
    Angular z ``hideScopeInUrl``; /search bierze go z adresu).
    ``konfiguracja``: konfiguracja discovery (sortowanie domyślne).
    """
    get = request.GET
    kfg = solr.konfiguracja(konfiguracja)
    zapytanie = get.get("query", "")
    filtry = solr.filtry_z_adresu(get)
    strona = _liczba(get, "spc.page", 1)
    na_stronie = _liczba(get, "spc.rpp", 10, maksimum=100)
    # Jak Angular: domyślnie pierwsza opcja sortowania konfiguracji.
    pole_sort = get.get("spc.sf") or kfg.sortowania[0][0]
    if pole_sort not in [n for n, _ in kfg.sortowania]:
        pole_sort = kfg.sortowania[0][0]
    kierunek = (
        get.get("spc.sd") or dict(kfg.sortowania).get(pole_sort, "desc")
    ).lower()
    kierunek = "asc" if kierunek == "asc" else "desc"

    wynik = solr.szukaj(
        zapytanie=zapytanie,
        filtry=filtry,
        scope=scope,
        strona=strona,
        na_stronie=na_stronie,
        sortowanie=f"{solr.pole_sortowania(pole_sort)} {kierunek}",
        rozwin=get.get("rozwin"),
        konfiguracja_discovery=konfiguracja,
    )
    skroty = skroty_rekordow(
        wynik.uuidy, jezyk_dspace(request.LANGUAGE_CODE), z_opisem=True
    )

    aktywne = {(f.nazwa, f.wartosc) for f in filtry}
    fasety = []
    for wf in wynik.fasety:
        wartosci = []
        for w in wf.wartosci:
            wybrana = (wf.faseta.nazwa, w.wartosc) in aktywne
            get2 = request.GET.copy()
            get2.pop("spc.page", None)
            if not wybrana:
                get2.appendlist(f"f.{wf.faseta.nazwa}", f"{w.wartosc},equals")
            wartosci.append((w, f"{request.path}?{get2.urlencode()}", wybrana))
        rozwin = _adres(request, rozwin=wf.faseta.nazwa) if wf.wiecej else None
        fasety.append((wf.faseta.nazwa, wartosci, rozwin))

    def bez_filtra(f):
        get2 = request.GET.copy()
        get2.pop("spc.page", None)
        if f.wartosc.startswith("[") and f"f.{f.nazwa}.min" in get2:
            get2.pop(f"f.{f.nazwa}.min", None)
            get2.pop(f"f.{f.nazwa}.max", None)
        else:
            klucz, wartosc = f.parametr
            pozostale = [
                v for v in get2.getlist(klucz) if v not in (wartosc, f.wartosc)
            ]
            get2.setlist(klucz, pozostale)
        return f"{request.path}?{get2.urlencode()}" if get2 else request.path

    return {
        "akcja": request.path,
        "zapytanie": zapytanie,
        "scope": scope,
        "wyniki": [skroty[u] for u in wynik.uuidy if u in skroty],
        "fasety": fasety,
        "filtry": [(f, bez_filtra(f)) for f in filtry],
        "paginacja": _paginacja(request, "spc", strona, na_stronie, wynik.razem),
        "sortowania": [
            (
                n,
                k,
                _adres(request, spc__sf=n, spc__sd=k.upper(), spc__page=None),
                n == pole_sort and k == kierunek,
            )
            for n, domyslny in kfg.sortowania
            for k in (("desc",) if n == "score" else ("asc", "desc"))
        ],
        "ukryte": [
            (k, v)
            for k in request.GET
            if k not in ("query", "spc.page")
            for v in request.GET.getlist(k)
        ],
    }


@cache_strony(_odcisk_listy, ttl=300, max_age=30)
def szukaj(request, configuration=None):
    if configuration not in (None, "default"):
        # Inne konfiguracje discovery (workspace, workflow, …) są w panelu.
        return do_panelu(request)
    scope = jako_uuid(request.GET.get("scope", "")) or None
    return render(
        request, "turbo/szukaj.html", kontekst_wyszukiwania(request, scope=scope)
    )


# --- przeglądanie -------------------------------------------------------------------

LITERY = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def kontekst_przegladania(request, id, *, scope=None):
    """(szablon częściowy, kontekst) dla indeksu ``id``; 404 dla nieznanego.

    ``scope``: zbiór albo kolekcja (zakładka „Przeglądaj” na ich stronach).
    """
    kfg = solr.konfiguracja()
    indeks = kfg.indeksy.get(id)
    if indeks is None:
        raise Http404
    jezyk = jezyk_dspace(request.LANGUAGE_CODE)
    if indeks.rodzaj == "hierarchicalBrowse":
        return "turbo/_przegladaj_drzewo.html", {
            "indeks": indeks,
            "scope": scope,
            "drzewo": slowniki.drzewo(indeks.slownik),
            "faseta": indeks.faseta,
        }
    get = request.GET
    strona = _liczba(get, "bbm.page", 1)
    na_stronie = _liczba(get, "bbm.rpp", 20, maksimum=100)
    malejaco = (get.get("bbm.sd") or indeks.porzadek).upper() == "DESC"
    prefiks = (get.get("startsWith") or "").strip() or None
    wartosc = get.get("value")
    kontekst = {
        "indeks": indeks,
        "scope": scope,
        "prefiks": prefiks,
        "wartosc": wartosc,
        "litery": [
            (lit, _adres(request, startsWith=lit, bbm__page=None)) for lit in LITERY
        ],
        "bez_prefiksu": _adres(request, startsWith=None, bbm__page=None),
        "wszystkie_wartosci": _adres(
            request, value=None, authority=None, bbm__page=None
        ),
        "kierunki": [
            (
                angular("sorting.ASC", "Ascending"),
                _adres(request, bbm__sd="ASC", bbm__page=None),
                not malejaco,
            ),
            (
                angular("sorting.DESC", "Descending"),
                _adres(request, bbm__sd="DESC", bbm__page=None),
                malejaco,
            ),
        ],
    }

    if indeks.rodzaj == "valueList" and wartosc is None:
        # Lista wartości: facet.offset zamiast numeru strony.
        wartosci, wiecej = solr.wartosci_indeksu(
            indeks,
            od=(strona - 1) * na_stronie,
            ile=na_stronie,
            prefiks=prefiks,
            scope=scope,
        )
        kontekst["wartosci"] = [
            (w, _adres(request, value=w.wartosc, startsWith=None, bbm__page=None))
            for w in wartosci
        ]
        kontekst["paginacja"] = {
            "strona": strona,
            "poprzednia": _adres(request, bbm__page=str(strona - 1))
            if strona > 1
            else None,
            "nastepna": _adres(request, bbm__page=str(strona + 1)) if wiecej else None,
        }
        return "turbo/_przegladaj_wartosci.html", kontekst

    uuidy, razem = solr.rekordy_indeksu(
        indeks,
        wartosc=wartosc,
        prefiks=prefiks,
        strona=strona,
        na_stronie=na_stronie,
        malejaco=malejaco,
        scope=scope,
    )
    skroty = skroty_rekordow(uuidy, jezyk, z_opisem=True)
    kontekst["wyniki"] = [skroty[u] for u in uuidy if u in skroty]
    kontekst["paginacja"] = _paginacja(request, "bbm", strona, na_stronie, razem)
    kontekst["lata"] = indeks.typ_danych == "date"
    return "turbo/_przegladaj_rekordy.html", kontekst


@cache_strony(_odcisk_listy, ttl=300, max_age=30)
def przegladaj(request, id):
    # Angular przyjmuje zakres także w adresie (?scope=<uuid>).
    scope = jako_uuid(request.GET.get("scope", "")) or None
    szablon, kontekst = kontekst_przegladania(request, id, scope=scope)
    kontekst["czesc"] = szablon
    return render(request, "turbo/przegladaj.html", kontekst)


# --- podpowiedzi przy pisaniu (nagłówek i strona główna) ---------------------------


@cache_strony(_odcisk_listy, ttl=300, max_age=30)
def podpowiedzi(request):
    tekst = request.GET.get("query", "").strip()[:200]
    if len(tekst) < 2:
        return render(request, "turbo/_podpowiedzi.html", {"tekst": tekst})
    uuidy, razem, autorzy = solr.podpowiedzi(tekst)
    skroty = skroty_rekordow(uuidy, jezyk_dspace(request.LANGUAGE_CODE))
    return render(
        request,
        "turbo/_podpowiedzi.html",
        {
            "tekst": tekst,
            "rekordy": [skroty[u] for u in uuidy if u in skroty],
            "razem": razem,
            "autorzy": [
                (a, f"/browse/author?{urlencode({'value': a.wartosc})}")
                for a in autorzy
            ],
            "wszystkie": f"/search?{urlencode({'query': tekst})}",
        },
    )
