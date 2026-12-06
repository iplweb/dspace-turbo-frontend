"""Zbiory (communities) i kolekcje (collections): strony, lista zbiorów.

Co jest dzieckiem czego i w jakiej kolejności, mówi Solr — tak samo jak REST
DSpace'a 10 (``CommunityCollectionLinkRepository``,
``CommunitySubcommunityLinkRepository``, ``findAllTop``): zapytanie
``location.parent:<uuid>`` (albo ``-location.parent:*`` dla zbiorów
najwyższego poziomu), sortowanie ``dc.title_sort asc``, filtr ``read`` grupy
anonima. Treść (nazwy, opisy, logo) bierzemy z bazy, a widoczność samego
zbioru/kolekcji rozstrzyga ``widocznosc.kontener_publiczny``.

Pola metadanych jak w Angularze (``Community``/``Collection`` w core):
nazwa = ``dc.title``, krótki opis = ``dc.description.abstract``, tekst
wprowadzający = ``dc.description`` (HTML), aktualności =
``dc.description.tableofcontents`` (HTML), prawa autorskie = ``dc.rights``
(HTML). Bez filtra języka: REST zwraca dla zbiorów wszystkie wartości,
a Angular bierze pierwszą.
"""

from collections import defaultdict
from dataclasses import dataclass, field

import nh3

from turbo import solr
from turbo.baza import wiersz, wiersze
from turbo.metadane import metadane_obiektu, przefiltruj
from turbo.rekord import SQL_METADANE_WIELU, Kontener
from turbo.widocznosc import StanPliku, kontener_publiczny, stan_pliku_sql

ZBIORY = "communities"
KOLEKCJE = "collections"
TYP_SOLR = {ZBIORY: "Community", KOLEKCJE: "Collection"}
RODZAJ_Z_SOLR = {v: k for k, v in TYP_SOLR.items()}


@dataclass
class Wezel:
    """Pozycja listy zbiorów albo zakładki „Zbiory i kolekcje”."""

    uuid: str
    nazwa: str
    rodzaj: str
    krotki_opis: str | None = None
    dzieci: list[Wezel] = field(default_factory=list)

    @property
    def sciezka(self):
        return f"/{self.rodzaj}/{self.uuid}"


@dataclass
class StronaKontenera:
    uuid: str
    rodzaj: str
    publiczny: bool
    nazwa: str = ""
    handle: str | None = None
    # Stały adres: dc.identifier.uri, a bez niego /handle/<handle>.
    uri: str | None = None
    logo: str | None = None  # uuid publicznego pliku logo
    wstep: str = ""
    nowosci: str = ""
    prawa: str = ""
    okruszki: list[Kontener] = field(default_factory=list)

    @property
    def sciezka(self):
        return f"/{self.rodzaj}/{self.uuid}"

    @property
    def typ_angulara(self):
        """``community`` / ``collection`` — viewevents i konfiguracja discovery."""
        return "community" if self.rodzaj == ZBIORY else "collection"


def bezpieczny_html(tekst):
    """HTML z metadanych zbioru po oczyszczeniu (jak DomSanitizer w Angularze)."""
    return nh3.clean(tekst) if tekst else ""


# --- lista i dzieci (Solr) -----------------------------------------------------


def _z_solr(fq, wiersze_max=10000):
    dane = solr.zapytaj(
        [
            ("q", "*:*"),
            ("fl", "search.resourceid,search.resourcetype,location.parent"),
            ("fq", "search.resourcetype:(Community OR Collection)"),
            ("fq", f"read:g{solr.grupa_anonima()}"),
            *([("fq", fq)] if fq else []),
            ("sort", "dc.title_sort asc"),
            ("rows", str(wiersze_max)),
        ]
    )
    return dane["response"]["docs"]


SQL_NAZWY = SQL_METADANE_WIELU


def _wezly(dokumenty):
    uuidy = [d["search.resourceid"] for d in dokumenty]
    md = defaultdict(list)
    for u, *reszta in wiersze(
        SQL_NAZWY,
        {"uuidy": uuidy, "pola": ["dc.title", "dc.description.abstract"]},
    ):
        md[str(u)].append(reszta)
    wynik = []
    for d in dokumenty:
        u = d["search.resourceid"]
        m = przefiltruj(md[u], rekord=False)
        wynik.append(
            Wezel(
                u,
                m["dc.title"][0].wartosc if "dc.title" in m else "",
                RODZAJ_Z_SOLR[d["search.resourcetype"]],
                m["dc.description.abstract"][0].wartosc
                if "dc.description.abstract" in m
                else None,
            )
        )
    return wynik


def _zbiory_najpierw(wezly):
    """Angular pokazuje najpierw podzbiory, potem kolekcje (każde po tytule)."""
    return [w for w in wezly if w.rodzaj == ZBIORY] + [
        w for w in wezly if w.rodzaj == KOLEKCJE
    ]


def drzewo_zbiorow() -> list[Wezel]:
    """Zbiory najwyższego poziomu z całym poddrzewem (/community-list).

    Jedno zapytanie do Solra i jedno do bazy niezależnie od wielkości drzewa.
    Obiekt pod niewidocznym rodzicem nie trafia do drzewa (w Angularze też nie
    da się do niego dojść z listy).
    """
    dokumenty = _z_solr(None)
    wezly = {w.uuid: w for w in _wezly(dokumenty)}
    korzenie = []
    for d in dokumenty:
        w = wezly[d["search.resourceid"]]
        rodzic = d.get("location.parent")
        if rodzic is None:
            if w.rodzaj == ZBIORY:
                korzenie.append(w)
        elif rodzic in wezly:
            wezly[rodzic].dzieci.append(w)
    for w in wezly.values():
        w.dzieci = _zbiory_najpierw(w.dzieci)
    return korzenie


def zbiory_glowne() -> list[Wezel]:
    """Zbiory najwyższego poziomu (findAllTop), po tytule — strona główna."""
    return _wezly(_z_solr("-location.parent:* AND search.resourcetype:Community"))


def dzieci(uuid) -> list[Wezel]:
    """Podzbiory i kolekcje zbioru (zakładka „Zbiory i kolekcje”)."""
    return _zbiory_najpierw(_wezly(_z_solr(f"location.parent:{uuid}")))


# --- strona zbioru / kolekcji (baza) -------------------------------------------

SQL_PODSTAWY = f"""
    select o.uuid, o.rodzaj,
           (select h.handle from handle h where h.resource_id = o.uuid
             order by h.handle_id limit 1),
           (select b.uuid from bitstream b
             where b.uuid = o.logo
               and {stan_pliku_sql("b")} = '{StanPliku.PUBLICZNY}')
      from (select uuid, 'communities' rodzaj, logo_bitstream_id logo
              from community
            union all
            select uuid, 'collections', logo_bitstream_id from collection) o
     where o.uuid = %(uuid)s
"""

# Ścieżka zbiorów nad zbiorem albo kolekcją, od najwyższego poziomu.
SQL_OKRUSZKI = """
    with recursive sciezka(uuid, poziom) as (
        select cc.community_id, 1 from community2collection cc
         where cc.collection_id = %(uuid)s
        union all
        select c2c.parent_comm_id, 1 from community2community c2c
         where c2c.child_comm_id = %(uuid)s
        union all
        select c2c.parent_comm_id, s.poziom + 1 from community2community c2c
          join sciezka s on s.uuid = c2c.child_comm_id
         where s.poziom < 20
    )
    select s.uuid from sciezka s order by s.poziom desc
"""


def _pierwsza(md, pole):
    return md[pole][0].wartosc if pole in md else ""


def wczytaj(uuid, rodzaj) -> StronaKontenera | None:
    """Zbiór albo kolekcja danego rodzaju; None, gdy takiego obiektu nie ma."""
    w = wiersz(SQL_PODSTAWY, {"uuid": uuid})
    if not w or w[1] != rodzaj:
        return None
    strona = StronaKontenera(str(w[0]), w[1], kontener_publiczny(uuid))
    if not strona.publiczny:
        return strona
    strona.handle, strona.logo = w[2], (str(w[3]) if w[3] else None)
    md = metadane_obiektu(strona.uuid, rekord=False)
    strona.nazwa = _pierwsza(md, "dc.title")
    strona.uri = _pierwsza(md, "dc.identifier.uri") or (
        f"/handle/{strona.handle}" if strona.handle else None
    )
    strona.wstep = bezpieczny_html(_pierwsza(md, "dc.description"))
    strona.nowosci = bezpieczny_html(_pierwsza(md, "dc.description.tableofcontents"))
    strona.prawa = bezpieczny_html(_pierwsza(md, "dc.rights"))
    sciezka = [str(u) for (u,) in wiersze(SQL_OKRUSZKI, {"uuid": strona.uuid})]
    surowe = defaultdict(list)
    for u, *reszta in wiersze(SQL_NAZWY, {"uuidy": sciezka, "pola": ["dc.title"]}):
        surowe[str(u)].append(reszta)
    strona.okruszki = [
        Kontener(u, _pierwsza(przefiltruj(surowe[u], rekord=False), "dc.title"), ZBIORY)
        for u in sciezka
    ]
    return strona
