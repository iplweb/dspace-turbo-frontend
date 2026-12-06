"""Wyszukiwarka (/search) i przeglądanie (/browse/<id>) — parametry jak w Angularze."""

import re

import httpx
from django.conf import settings
from django.core.cache import cache
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.utils.http import urlencode

from turbo import kontenery, rest, slowniki, solr
from turbo.angular_labels import LABELS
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

# Wyników na stronie: pageSizeOptions paginacji Angulara, domyślnie 10.
NA_STRONIE_WYSZUKIWANIA = (1, 5, 10, 20, 40, 60, 80, 100)
# Fasety z polem „Wyszukaj …” (ds-search-text-filter w Angularze).
TYPY_Z_WYSZUKIWANIEM = ("text", "hierarchical")
POMIJANE = ("spc.page",)
ZAKRES = re.compile(r"\[(\S+) TO (\S+)\]")


def _ukryte(request, *pomin):
    """Parametry bieżącego adresu jako pola formularza (bez ``pomin``)."""
    return [
        (k, v)
        for k in request.GET
        if k not in (*POMIJANE, *pomin) and not k.startswith("fs.")
        for v in request.GET.getlist(k)
    ]


def przekierowanie_formularzy(request):
    """Formularze bez JS → adres w postaci Angulara (albo None).

    ``spc.sort=<pole>,<KIERUNEK>`` (lista sortowania) → ``spc.sf`` i ``spc.sd``;
    ``fs.<faseta>=<tekst>`` (pole „Wyszukaj …” fasety) → ``f.<faseta>=<tekst>,query``,
    jak ds-filter-input-suggestions po zatwierdzeniu wpisanego tekstu.
    """
    get = request.GET
    if "spc.sort" not in get and not any(k.startswith("fs.") for k in get):
        return None
    nowe = get.copy()
    if sort := nowe.pop("spc.sort", None):
        pole, _, kierunek = sort[-1].partition(",")
        nowe["spc.sf"] = pole
        nowe["spc.sd"] = (kierunek or "DESC").upper()
        nowe.pop("spc.page", None)
    for klucz in [k for k in nowe if k.startswith("fs.")]:
        tekst = " ".join(nowe.pop(klucz)).strip()
        if tekst:
            nowe.appendlist(f"f.{klucz[3:]}", f"{tekst},query")
            nowe.pop("spc.page", None)
    return HttpResponseRedirect(
        f"{request.path}?{nowe.urlencode()}" if nowe else request.path
    )


def pokazane(paginacja):
    """„Teraz wyświetlane 1 - 10 z 11171” (pagination.showing.* Angulara)."""
    zakres = f"{paginacja['od']} - {paginacja['do']}"
    return (
        str(LABELS["pagination.showing.label"]).strip()
        + " "
        + str(LABELS["pagination.showing.detail"]).format(
            range=zakres, total=paginacja["razem"]
        )
    )


def _strony_faset(get, fasety):
    """{faseta: ile stron wartości} z ``fp.<faseta>`` („Pokaż więcej”)."""
    return {
        f.nazwa: _liczba(get, f"fp.{f.nazwa}", 1, maksimum=50)
        for f in fasety
        if f"fp.{f.nazwa}" in get
    }


def zakresy_wyszukiwania():
    """Zbiory i kolekcje do listy „W całym Repozytorium…” przy polu wyszukiwania
    (wybór zakresu w ds-search-form Angulara): (uuid, nazwa z wcięciem)."""
    wynik = []

    def dodaj(wezly, glebokosc):
        for w in wezly:
            nazwa = w.nazwa if len(w.nazwa) <= 80 else w.nazwa[:79] + "…"
            wynik.append((w.uuid, "\u00a0\u00a0" * glebokosc + nazwa))
            dodaj(w.dzieci, glebokosc + 1)

    dodaj(kontenery.drzewo_zbiorow(), 0)
    return wynik


def opensearch_wlaczony():
    """websvc.opensearch.enable z REST (jak Angular: bez niego nie ma przycisku RSS).
    Pamiętane godzinę; gdy REST nie odpowiada, przycisku nie ma (i 5 minut przerwy)."""
    klucz = "turbo:opensearch"
    if (w := cache.get(klucz)) is not None:
        return w
    try:
        odp = rest.klient().get("/api/config/properties/websvc.opensearch.enable")
    except httpx.HTTPError:
        cache.set(klucz, False, 300)
        return False
    w = odp.status_code == 200 and "true" in [
        str(v).lower() for v in odp.json().get("values", [])
    ]
    cache.set(klucz, w, 3600)
    return w


def kanal_wyszukiwania(get, scope, pole_sort, kierunek, na_stronie):
    """Adres kanału Atom OpenSearch DSpace'a dla bieżącego wyszukiwania, jak
    przycisk RSS w Angularze (rss.component.ts: formulateRoute)."""
    if not opensearch_wlaczony():
        return None
    parametry = [("format", "atom")]
    if scope:
        parametry.append(("scope", scope))
    parametry += [("sort", pole_sort), ("sort_direction", kierunek.upper())]
    parametry.append(("query", get.get("query") or "*"))
    parametry += [(k, v) for k in get if k.startswith("f.") for v in get.getlist(k)]
    parametry.append(("rpp", str(na_stronie)))
    return f"{settings.DSPACE_REST_PUBLIC_URL}/opensearch/search?{urlencode(parametry)}"


def kontekst_wyszukiwania(
    request, *, scope=None, konfiguracja="default", wybor_zakresu=False
):
    """Wyniki, fasety, filtry, ustawienia i paginacja jak w ds-search Angulara.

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
    porzadki = dict(kfg.sortowania)
    pole_sort = get.get("spc.sf") or kfg.sortowania[0][0]
    if pole_sort not in porzadki:
        pole_sort = kfg.sortowania[0][0]
    kierunek = (get.get("spc.sd") or porzadki.get(pole_sort, "desc")).lower()
    kierunek = "asc" if kierunek == "asc" else "desc"
    strony_faset = _strony_faset(get, kfg.fasety)

    wynik = solr.szukaj(
        zapytanie=zapytanie,
        filtry=filtry,
        scope=scope,
        strona=strona,
        na_stronie=na_stronie,
        sortowanie=f"{solr.pole_sortowania(pole_sort)} {kierunek}",
        strony_faset=strony_faset,
        konfiguracja_discovery=konfiguracja,
    )
    skroty = skroty_rekordow(
        wynik.uuidy, jezyk_dspace(request.LANGUAGE_CODE), z_opisem=True
    )

    def bez_filtra(f):
        get2 = request.GET.copy()
        get2.pop("spc.page", None)
        if f.wartosc.startswith("[") and (
            f"f.{f.nazwa}.min" in get2 or f"f.{f.nazwa}.max" in get2
        ):
            get2.pop(f"f.{f.nazwa}.min", None)
            get2.pop(f"f.{f.nazwa}.max", None)
        else:
            klucz, wartosc = f.parametr
            pozostale = [
                v for v in get2.getlist(klucz) if v not in (wartosc, f.wartosc)
            ]
            get2.setlist(klucz, pozostale)
        return f"{request.path}?{get2.urlencode()}" if get2 else request.path

    def z_filtrem(faseta, wartosc):
        get2 = request.GET.copy()
        get2.pop("spc.page", None)
        if faseta.typ == "date" and (m := ZAKRES.fullmatch(wartosc)):
            # Przedział lat jak w Angularze: f.<faseta>.min / .max.
            get2[f"f.{faseta.nazwa}.min"], get2[f"f.{faseta.nazwa}.max"] = m.groups()
        else:
            get2.appendlist(f"f.{faseta.nazwa}", f"{wartosc},equals")
        return f"{request.path}?{get2.urlencode()}"

    wyniki_faset = {wf.faseta.nazwa: wf for wf in wynik.fasety}
    fasety = []
    for f in kfg.fasety:
        wf = wyniki_faset.get(f.nazwa)
        wybrane = [x for x in filtry if x.nazwa == f.nazwa]
        if wf is None and not wybrane:
            continue  # Angular nie pokazuje pustej fasety
        # Zaznaczone na górze (odznaczenie = adres bez filtra), potem reszta.
        juz = {
            x.wartosc: solr.WartoscFasety(x.wartosc, x.etykieta, None) for x in wybrane
        }
        wartosci = [(juz[x.wartosc], bez_filtra(x), True) for x in wybrane]
        for w in wf.wartosci if wf else []:
            if w.wartosc in juz:
                juz[w.wartosc].liczba = w.liczba
            else:
                wartosci.append((w, z_filtrem(f, w.wartosc), False))
        stron = strony_faset.get(f.nazwa, 1)
        pole = {f"fp__{f.nazwa}": None}
        fasety.append(
            {
                "nazwa": f.nazwa,
                "typ": f.typ,
                "otwarta": f.otwarta or bool(wybrane) or f"fp.{f.nazwa}" in get,
                "wartosci": wartosci,
                "wiecej": _adres(request, **{f"fp__{f.nazwa}": str(stron + 1)})
                if wf and wf.wiecej
                else None,
                "mniej": _adres(request, **pole) if stron > 1 else None,
                "wyszukiwanie": f.typ in TYPY_Z_WYSZUKIWANIEM,
                "zakres": {
                    "min": get.get(f"f.{f.nazwa}.min", ""),
                    "max": get.get(f"f.{f.nazwa}.max", ""),
                    "ukryte": _ukryte(request, f"f.{f.nazwa}.min", f"f.{f.nazwa}.max"),
                }
                if f.typ == "date"
                else None,
            }
        )

    widok = "grid" if get.get("view") == "grid" else "list"
    sortowania = [
        (
            f"{n},{k.upper()}",
            n,
            k,
            _adres(request, spc__sf=n, spc__sd=k.upper(), spc__page=None),
            n == pole_sort and k.lower() == kierunek,
        )
        for n, k in kfg.sortowania
    ]
    if not any(s[4] for s in sortowania):
        # Kierunek spoza konfiguracji (np. z adresu Angulara): też na liście.
        sortowania.append(
            (
                f"{pole_sort},{kierunek.upper()}",
                pole_sort,
                kierunek,
                request.get_full_path(),
                True,
            )
        )
    paginacja = _paginacja(request, "spc", strona, na_stronie, wynik.razem)
    return {
        "akcja": request.path,
        "pokazane": pokazane(paginacja),
        "zapytanie": zapytanie,
        "scope": scope,
        "wyniki": [skroty[u] for u in wynik.uuidy if u in skroty],
        "fasety": fasety,
        "filtry": [(f, bez_filtra(f)) for f in filtry],
        "bez_filtrow": _adres(
            request,
            **{k.replace(".", "__"): None for k in get if k.startswith(("f.", "fp."))},
            spc__page=None,
        ),
        "paginacja": paginacja,
        "sortowania": sortowania,
        "na_stronie": [
            (n, _adres(request, spc__rpp=str(n), spc__page=None), n == na_stronie)
            for n in sorted({*NA_STRONIE_WYSZUKIWANIA, na_stronie})
        ],
        "widok": widok,
        "widoki": {
            "list": _adres(request, view=None),
            "grid": _adres(request, view="grid"),
        },
        "ukryte": _ukryte(request, "query", *(("scope",) if wybor_zakresu else ())),
        "zakresy": zakresy_wyszukiwania() if wybor_zakresu else None,
        "kanal": kanal_wyszukiwania(get, scope, pole_sort, kierunek, na_stronie),
        "ukryte_sortowania": _ukryte(request, "spc.sf", "spc.sd", "spc.sort"),
        "ukryte_na_stronie": _ukryte(request, "spc.rpp"),
        "ukryte_fasety": _ukryte(request),
    }


@cache_strony(_odcisk_listy, ttl=300, max_age=30)
def _szukaj(request, configuration=None):
    scope = jako_uuid(request.GET.get("scope", "")) or None
    return render(
        request,
        "turbo/szukaj.html",
        kontekst_wyszukiwania(request, scope=scope, wybor_zakresu=True),
    )


def szukaj(request, configuration=None):
    if configuration not in (None, "default"):
        # Inne konfiguracje discovery (workspace, workflow, …) są w panelu.
        return do_panelu(request)
    return przekierowanie_formularzy(request) or _szukaj(request, configuration)


@cache_strony(_odcisk_listy, ttl=300, max_age=30)
def podpowiedzi_fasety(request, nazwa):
    """Lista pod polem „Wyszukaj …” fasety (HTMX): wartości z prefiksem."""
    kfg = solr.konfiguracja(request.GET.get("configuration") or "default")
    faseta = next((f for f in kfg.fasety if f.nazwa == nazwa), None)
    if faseta is None or faseta.typ not in TYPY_Z_WYSZUKIWANIEM:
        raise Http404
    tekst = request.GET.get(f"fs.{nazwa}", "").strip()[:200]
    wartosci = []
    if tekst:
        sciezka = request.GET.get("sciezka") or "/search"
        if not sciezka.startswith("/") or sciezka.startswith("//"):
            sciezka = "/search"
        parametry = request.GET.copy()
        for k in ("sciezka", "configuration", f"fs.{nazwa}", "spc.page"):
            parametry.pop(k, None)
        for w in solr.podpowiedzi_fasety(
            nazwa,
            tekst,
            zapytanie=request.GET.get("query", ""),
            filtry=solr.filtry_z_adresu(parametry),
            scope=jako_uuid(request.GET.get("scope", "")) or None,
        ):
            p2 = parametry.copy()
            p2.appendlist(f"f.{nazwa}", f"{w.wartosc},equals")
            wartosci.append((w, f"{sciezka}?{p2.urlencode()}"))
    return render(
        request,
        "turbo/_podpowiedzi_fasety.html",
        {"nazwa": nazwa, "wartosci": wartosci},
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
