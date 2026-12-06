"""Wyszukiwanie i przeglądanie przez Solr DSpace'a (rdzeń ``search``).

Konwencje pól DSpace 10 (sprawdzone na żywym indeksie):
- faseta: ``<nazwa>_filter``, wartości ``"klucz\\n|||\\nwyświetlane[###authority]"``;
- filtr „równa się”: ``<nazwa>_keyword``, authority: ``<nazwa>_authority``;
- data: ``dateIssued.year``;
- przeglądanie: ``bi_<N>_dis_filter`` (lista wartości), ``bi_<N>_dis_value_filter``
  (rekordy dla wartości), ``bi_sort_<M>_sort`` (sortowanie, M = numer opcji
  sortowania z webui.itemlist.sort-option).

Solr mówi tylko, KTÓRE rekordy i ile. Treść listy bierzemy z bazy przez
``rekord.skroty_rekordow``, który drugi raz sprawdza widoczność.
"""

import logging
import re
from dataclasses import dataclass, field

import httpx
from django.conf import settings
from django.core.cache import cache

from turbo.baza import wiersz

logger = logging.getLogger(__name__)

SEPARATOR = "\n|||\n"

_klient = None


def klient():
    global _klient
    if _klient is None:
        _klient = httpx.Client(
            base_url=settings.DSPACE_SOLR_URL,
            timeout=httpx.Timeout(5.0, connect=1.0),
            # Nowe połączenie z Solrem/REST kosztuje 25–50 ms (Jetty), samo
            # zapytanie 1 ms. Domyślne 5 s bezczynności to przy małym ruchu prawie
            # zawsze nowe połączenie; Jetty trzyma bezczynne 120 s, więc 60 s.
            limits=httpx.Limits(max_keepalive_connections=8, keepalive_expiry=60),
        )
    return _klient


class BladSolr(Exception):
    pass


def zapytaj(parametry):
    """GET /search/select; listę krotek, bo parametry się powtarzają (fq)."""
    odp = klient().get("/search/select", params=[*parametry, ("wt", "json")])
    if odp.status_code == 400:
        raise BladSolr(odp.json().get("error", {}).get("msg", "błąd zapytania"))
    odp.raise_for_status()
    return odp.json()


def grupa_anonima():
    klucz = "turbo:grupa-anonima"
    if (uuid := cache.get(klucz)) is None:
        uuid = str(wiersz("select uuid from epersongroup where name = 'Anonymous'")[0])
        cache.set(klucz, uuid, 3600)
    return uuid


def filtry_stale():
    """To samo co SolrServiceImpl dokleja anonimowi: tylko publiczne rekordy."""
    return [
        ("fq", "search.resourcetype:Item"),
        ("fq", f"read:g{grupa_anonima()}"),
        ("fq", "-withdrawn:true"),
        ("fq", "-discoverable:false"),
        ("fq", "latestVersion:true"),
    ]


# --- konfiguracja z REST (raz na godzinę) -------------------------------------


@dataclass
class Faseta:
    nazwa: str
    typ: str  # text, hierarchical, date, standard
    limit: int
    otwarta: bool


@dataclass
class IndeksPrzegladania:
    id: str
    rodzaj: str  # valueList, flatBrowse, hierarchicalBrowse
    numer: int  # N z webui.browse.index.N
    numer_sortowania: int | None  # M z bi_sort_M_sort dla flatBrowse
    porzadek: str  # ASC / DESC
    typ_danych: str | None
    # hierarchicalBrowse: słownik kontrolowany i faseta do filtra wyszukiwarki
    slownik: str | None = None
    faseta: str | None = None


@dataclass
class Konfiguracja:
    fasety: list[Faseta] = field(default_factory=list)
    sortowania: list[tuple[str, str]] = field(default_factory=list)
    indeksy: dict[str, IndeksPrzegladania] = field(default_factory=dict)


def konfiguracja(nazwa="default") -> Konfiguracja:
    """Fasety, sortowania i indeksy przeglądania danej instalacji DSpace'a.

    ``nazwa``: konfiguracja discovery (``default``, a na stronach zbiorów
    i kolekcji ``community`` / ``collection`` — inne domyślne sortowanie).
    To konfiguracja, nie dane na żądanie: pobieramy z REST raz na godzinę.
    """
    klucz = f"turbo:konfiguracja-discovery:{nazwa}"
    if (k := cache.get(klucz)) is not None:
        return k
    from turbo.rest import klient as rest

    k = Konfiguracja()
    fasety = rest().get("/api/discover/facets", params={"configuration": nazwa})
    fasety.raise_for_status()
    for f in fasety.json()["_embedded"]["facets"]:
        k.fasety.append(
            Faseta(
                f["name"],
                f["facetType"],
                f.get("facetLimit") or 5,
                bool(f.get("openByDefault")),
            )
        )
    szukaj = rest().get("/api/discover/search", params={"configuration": nazwa}).json()
    k.sortowania = [
        (s["name"], s.get("sortOrder", "desc")) for s in szukaj["sortOptions"]
    ]
    przegladanie = rest().get("/api/discover/browses").json()["_embedded"]["browses"]
    for numer, b in enumerate(przegladanie, start=1):
        sortowania = [s["name"] for s in b.get("sortOptions", [])]
        k.indeksy[b["id"]] = IndeksPrzegladania(
            b["id"],
            b["browseType"],
            numer,
            sortowania.index(b["id"]) + 1 if b["id"] in sortowania else None,
            (b.get("order") or "ASC").upper(),
            b.get("dataType"),
            b.get("vocabulary"),
            b.get("facetType"),
        )
    cache.set(klucz, k, 3600)
    return k


# --- parametry adresu (zgodne z Angularem) -------------------------------------


@dataclass
class Filtr:
    nazwa: str
    wartosc: str
    operator: str = "equals"

    @property
    def parametr(self):
        """Postać do adresu, jak w Angularze."""
        return (f"f.{self.nazwa}", f"{self.wartosc},{self.operator}")

    @property
    def etykieta(self):
        if m := re.fullmatch(r"\[(\S+) TO (\S+)\]", self.wartosc):
            od, do = m.groups()
            return od if od == do else f"{od.replace('*', '…')}–{do.replace('*', '…')}"
        return self.wartosc


OPERATORY = (
    "equals",
    "notequals",
    "authority",
    "notauthority",
    "contains",
    "notcontains",
    "query",
)


def filtry_z_adresu(get) -> list[Filtr]:
    """``f.author=Wartość,equals`` i ``f.dateIssued.min/.max`` z query stringu."""
    filtry = []
    zakresy = {}
    for klucz in get:
        if not klucz.startswith("f."):
            continue
        nazwa = klucz[2:]
        if nazwa.endswith((".min", ".max")):
            zakresy.setdefault(nazwa[:-4], {})[nazwa[-3:]] = get.get(klucz) or "*"
            continue
        for surowa in get.getlist(klucz):
            wartosc, _, operator = surowa.rpartition(",")
            if operator not in OPERATORY:
                wartosc, operator = surowa, "equals"
            if wartosc:
                filtry.append(Filtr(nazwa, wartosc, operator))
    for nazwa, z in zakresy.items():
        filtry.append(Filtr(nazwa, f"[{z.get('min', '*')} TO {z.get('max', '*')}]"))
    return filtry


ZNAKI_SPECJALNE = re.compile(r'([+\-!(){}\[\]^"~*?:\\/]|&&|\|\|)')


def ucieknij(tekst):
    return ZNAKI_SPECJALNE.sub(r"\\\1", tekst)


def fq_filtra(f: Filtr) -> str:
    nie = f.operator.startswith("not")
    op = f.operator.removeprefix("not")
    if f.nazwa == "dateIssued" and (
        m := re.fullmatch(r"\[(\S+) TO (\S+)\]", f.wartosc)
    ):
        od, do = (x if x == "*" else ucieknij(x) for x in m.groups())
        warunek = f"dateIssued.year:[{od} TO {do}]"
    elif op == "authority":
        warunek = f"{{!term f={f.nazwa}_authority}}{f.wartosc}"
    elif op in ("contains", "query"):
        warunek = f"{f.nazwa}:({ucieknij(f.wartosc)})"
    else:
        warunek = f"{{!term f={f.nazwa}_keyword}}{f.wartosc}"
    if nie:
        # Zapytanie z lokalnymi parametrami nie da się zanegować samym "-".
        return (
            f"*:* -_query_:{_cytuj(warunek)}"
            if warunek.startswith("{!")
            else (f"-{warunek}")
        )
    return warunek


def _cytuj(tekst):
    return '"' + tekst.replace("\\", "\\\\").replace('"', '\\"') + '"'


def fq_zakresu(scope):
    """``scope`` z Angulara: UUID zbioru albo kolekcji."""
    return f"location.comm:{scope} OR location.coll:{scope}"


# --- wyszukiwanie ----------------------------------------------------------------


@dataclass
class WartoscFasety:
    wartosc: str  # do filtra (wyświetlana albo zakres)
    etykieta: str
    liczba: int
    authority: str | None = None


@dataclass
class WynikFasety:
    faseta: Faseta
    wartosci: list[WartoscFasety]
    wiecej: bool


@dataclass
class Wynik:
    uuidy: list[str]
    razem: int
    fasety: list[WynikFasety]


def _wartosc_fasety(surowa, liczba):
    _, _, wyswietlana = surowa.rpartition(SEPARATOR)
    wyswietlana, _, authority = wyswietlana.partition("###")
    return WartoscFasety(wyswietlana, wyswietlana, liczba, authority or None)


def _zakresy_lat(pary, limit):
    """Lata z fasety ``dateIssued.year`` w przedziały, najnowsze na górze.

    Jak DSpace: przy rozpiętości do 10 lat — pojedyncze lata, dalej dekady.
    """
    lata = {int(r): n for r, n in pary if r.isdigit()}
    if not lata:
        return []
    najstarszy, najnowszy = min(lata), max(lata)
    if najnowszy - najstarszy < 10:
        przedzialy = [(r, r) for r in range(najnowszy, najstarszy - 1, -1)]
    else:
        przedzialy = [
            (d, d + 9) for d in range(najnowszy // 10 * 10, najstarszy - 1, -10)
        ]
    wynik = []
    for od, do in przedzialy:
        liczba = sum(n for r, n in lata.items() if od <= r <= do)
        if liczba:
            zakres = f"[{od} TO {do}]"
            wynik.append(
                WartoscFasety(zakres, str(od) if od == do else f"{od}–{do}", liczba)
            )
    return wynik[: max(limit, 10)]


def szukaj(
    *,
    zapytanie="",
    filtry=(),
    scope=None,
    strona=1,
    na_stronie=10,
    sortowanie=None,
    strony_faset=None,
    konfiguracja_discovery="default",
) -> Wynik:
    """``strony_faset``: {faseta: ile stron wartości pokazać} („Pokaż więcej”
    w Angularze dokłada po ``facetLimit`` wartości)."""
    kfg = konfiguracja(konfiguracja_discovery)
    strony_faset = strony_faset or {}
    parametry = [
        ("q", zapytanie.strip() or "*:*"),
        ("fl", "search.resourceid"),
        ("start", str((strona - 1) * na_stronie)),
        ("rows", str(na_stronie)),
        *filtry_stale(),
        ("facet", "true"),
        ("facet.mincount", "1"),
    ]
    if scope:
        parametry.append(("fq", fq_zakresu(scope)))
    for f in filtry:
        parametry.append(("fq", fq_filtra(f)))
    if sortowanie:
        parametry.append(("sort", sortowanie))
    for f in kfg.fasety:
        if f.typ == "date":
            parametry += [
                ("facet.field", "dateIssued.year"),
                ("f.dateIssued.year.facet.limit", "-1"),
            ]
        else:
            limit = f.limit * strony_faset.get(f.nazwa, 1)
            parametry += [
                ("facet.field", f"{f.nazwa}_filter"),
                (f"f.{f.nazwa}_filter.facet.limit", str(limit + 1)),
            ]
    try:
        dane = zapytaj(parametry)
    except BladSolr:
        if not zapytanie.strip():
            raise
        # Składnia Lucene z błędem (np. niedomknięty nawias): szukamy dosłownie.
        parametry[0] = ("q", ucieknij(zapytanie.strip()))
        dane = zapytaj(parametry)

    pola = dane.get("facet_counts", {}).get("facet_fields", {})
    fasety = []
    for f in kfg.fasety:
        if f.typ == "date":
            surowe = pola.get("dateIssued.year", [])
            wartosci = _zakresy_lat(zip(surowe[::2], surowe[1::2]), f.limit)
            wiecej = False
        else:
            surowe = pola.get(f"{f.nazwa}_filter", [])
            wartosci = [
                _wartosc_fasety(w, n) for w, n in zip(surowe[::2], surowe[1::2])
            ]
            limit = f.limit * strony_faset.get(f.nazwa, 1)
            wiecej = len(wartosci) > limit
            wartosci = wartosci[:limit]
        if wartosci:
            fasety.append(WynikFasety(f, wartosci, wiecej))
    return Wynik(
        [d["search.resourceid"] for d in dane["response"]["docs"]],
        dane["response"]["numFound"],
        fasety,
    )


def podpowiedzi_fasety(
    nazwa, prefiks, *, zapytanie="", filtry=(), scope=None, ile=10
) -> list[WartoscFasety]:
    """Wartości fasety zaczynające się od ``prefiks`` w bieżących wynikach.

    Jak podpowiedzi pola „Wyszukaj autora” w Angularze
    (``/discover/facets/<nazwa>?prefix=``): pole ``<nazwa>_prefix`` (małe
    litery), liczby w zakresie bieżącego zapytania i filtrów.
    """
    parametry = [
        ("q", zapytanie.strip() or "*:*"),
        ("rows", "0"),
        *filtry_stale(),
        ("facet", "true"),
        ("facet.mincount", "1"),
        ("facet.field", f"{nazwa}_prefix"),
        ("facet.prefix", prefiks.lower()),
        ("facet.limit", str(ile)),
        ("facet.sort", "count"),
    ]
    if scope:
        parametry.append(("fq", fq_zakresu(scope)))
    for f in filtry:
        parametry.append(("fq", fq_filtra(f)))
    try:
        dane = zapytaj(parametry)
    except BladSolr:
        if not zapytanie.strip():
            raise
        parametry[0] = ("q", ucieknij(zapytanie.strip()))
        dane = zapytaj(parametry)
    surowe = dane["facet_counts"]["facet_fields"].get(f"{nazwa}_prefix", [])
    return [_wartosc_fasety(w, n) for w, n in zip(surowe[::2], surowe[1::2])]


def pole_sortowania(nazwa):
    """Pole Solra dla opcji sortowania DSpace'a (dc.title → dc.title_sort)."""
    if nazwa == "score":
        return "score"
    return f"{nazwa}_dt" if ".date." in nazwa else f"{nazwa}_sort"


# --- przeglądanie ------------------------------------------------------------------


@dataclass
class WartoscIndeksu:
    wartosc: str
    liczba: int
    authority: str | None = None


def wartosci_indeksu(
    indeks: IndeksPrzegladania,
    *,
    od=0,
    ile=20,
    prefiks=None,
    malejaco=False,
    scope=None,
):
    """Lista wartości (autorzy, tematy) alfabetycznie, z liczbą rekordów."""
    pole = f"bi_{indeks.numer}_dis_filter"
    parametry = [
        ("q", "*:*"),
        ("rows", "0"),
        *filtry_stale(),
        ("facet", "true"),
        ("facet.field", pole),
        ("facet.sort", "index"),
        ("facet.mincount", "1"),
        ("facet.offset", str(od)),
        ("facet.limit", str(ile + 1)),
    ]
    if prefiks:
        parametry.append(("facet.prefix", prefiks.lower()))
    if scope:
        parametry.append(("fq", fq_zakresu(scope)))
    surowe = zapytaj(parametry)["facet_counts"]["facet_fields"][pole]
    wartosci = []
    for w, n in zip(surowe[::2], surowe[1::2]):
        fw = _wartosc_fasety(w, n)
        wartosci.append(WartoscIndeksu(fw.wartosc, n, fw.authority))
    # facet.sort=index nie ma kierunku: malejąco = odwrócenie strony.
    wiecej = len(wartosci) > ile
    wartosci = wartosci[:ile]
    return (list(reversed(wartosci)) if malejaco else wartosci), wiecej


def rekordy_indeksu(
    indeks: IndeksPrzegladania,
    *,
    wartosc=None,
    prefiks=None,
    strona=1,
    na_stronie=20,
    malejaco=False,
    scope=None,
):
    """Rekordy: dla wartości (autor X) albo cały indeks płaski (tytuł, data)."""
    numer_sortowania = indeks.numer_sortowania or 1
    pole_sort = f"bi_sort_{numer_sortowania}_sort"
    parametry = [
        ("q", "*:*"),
        ("fl", "search.resourceid"),
        *filtry_stale(),
        ("start", str((strona - 1) * na_stronie)),
        ("rows", str(na_stronie)),
        ("sort", f"{pole_sort} {'desc' if malejaco else 'asc'}"),
    ]
    if scope:
        parametry.append(("fq", fq_zakresu(scope)))
    if wartosc is not None:
        parametry.append(
            ("fq", f"{{!term f=bi_{indeks.numer}_dis_value_filter}}{wartosc}")
        )
    elif prefiks:
        if indeks.typ_danych == "date" and prefiks.isdigit():
            if malejaco:
                parametry.append(
                    ("fq", f"{pole_sort}:[* TO {prefiks}-12-31T23:59:59Z]")
                )
            else:
                parametry.append(
                    ("fq", f"{pole_sort}:[{prefiks}-01-01T00:00:00Z TO *]")
                )
        else:
            parametry.append(("fq", f"{pole_sort}:[{ucieknij(prefiks.lower())} TO *]"))
    dane = zapytaj(parametry)
    return (
        [d["search.resourceid"] for d in dane["response"]["docs"]],
        dane["response"]["numFound"],
    )


# --- podpowiedzi przy pisaniu ---------------------------------------------------


def ostatnio_dodane(limit=20) -> list[str]:
    """UUID-y ostatnio dodanych rekordów, jak „Recent submissions” w Angularze.

    Ten sam filtr widoczności co wyszukiwarka (filtry_stale), sortowanie po
    dc.date.accessioned malejąco (homePage.recentSubmissions w Angularze).
    """
    dane = zapytaj(
        [
            ("q", "*:*"),
            ("fl", "search.resourceid"),
            ("rows", str(limit)),
            ("sort", "dc.date.accessioned_dt desc"),
            *filtry_stale(),
        ]
    )
    return [d["search.resourceid"] for d in dane["response"]["docs"]]


def zapytanie_podpowiedzi(tekst):
    """„deng fev” → ``deng AND fev*``: ostatnie słowo jako prefiks."""
    slowa = [s for s in tekst.split() if s]
    if not slowa:
        return None
    czesci = [ucieknij(s) for s in slowa[:-1]]
    ostatnie = ucieknij(slowa[-1].lower())
    # Pełne słowo albo jego początek (słowo w trakcie pisania).
    czesci.append(f"({ostatnie} OR {ostatnie}*)")
    return " AND ".join(czesci)


def podpowiedzi(tekst, *, rekordow=6, autorow=4):
    """Najlepsze rekordy (uuid), ich liczba i autorzy zaczynający się od tekstu."""
    q = zapytanie_podpowiedzi(tekst)
    if q is None:
        return [], 0, []
    parametry = [
        ("q", q),
        ("fl", "search.resourceid"),
        ("rows", str(rekordow)),
        *filtry_stale(),
    ]
    try:
        dane = zapytaj(parametry)
    except BladSolr:
        return [], 0, []
    # Autorzy: z całego repozytorium, nie tylko z trafionych rekordów.
    autorzy_dane = zapytaj(
        [
            ("q", "*:*"),
            ("rows", "0"),
            *filtry_stale(),
            ("facet", "true"),
            ("facet.field", "author_filter"),
            ("facet.limit", str(autorow)),
            ("facet.mincount", "1"),
            ("facet.prefix", tekst.strip().lower()),
        ]
    )
    surowe = autorzy_dane["facet_counts"]["facet_fields"]["author_filter"]
    autorzy = [_wartosc_fasety(w, n) for w, n in zip(surowe[::2], surowe[1::2])]
    return (
        [d["search.resourceid"] for d in dane["response"]["docs"]],
        dane["response"]["numFound"],
        autorzy,
    )
