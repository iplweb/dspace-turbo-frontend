"""Dane strony rekordu: kilka zapytań SQL, zero REST-a.

Kolejność i liczba zapytań na stronę jest stała (bez N+1): podstawy, metadane,
pliki, relacje + metadane powiązanych, kolekcje + ścieżka zbiorów.
"""

import re
import uuid as uuid_mod
from collections import defaultdict
from dataclasses import dataclass, field

from django.conf import settings
from django.utils.translation import gettext, pgettext_lazy

from turbo.baza import id_pola, wiersz, wiersze
from turbo.metadane import SQL_METADANE, Wartosc, metadane_obiektu, przefiltruj
from turbo.widocznosc import (
    StanPliku,
    StanRekordu,
    WidocznoscPliku,
    embargo_pliku_sql,
    stan_pliku_sql,
    stan_rekordu_sql,
    widocznosc_z_wiersza,
)

# Jak CUSTOM_URL_VALID_PATTERN w dspace-angular (dso-route.utils.ts).
WZOR_CUSTOM_URL = re.compile(r"^[.a-zA-Z0-9\-_]+$")


def jako_uuid(tekst):
    try:
        return str(uuid_mod.UUID(tekst))
    except ValueError:
        return None


def nazwa_obiektu(md: dict[str, list[Wartosc]], typ: str | None) -> str:
    """Jak DSONameService w Angularze: osoba „Nazwisko, Imię”, reszta dc.title."""

    def pierwsza(pole):
        wartosci = md.get(pole)
        return wartosci[0].wartosc if wartosci else None

    if typ == "Person":
        nazwisko, imie = pierwsza("person.familyName"), pierwsza("person.givenName")
        if nazwisko or imie:
            return ", ".join(x for x in (nazwisko, imie) if x)
    if typ == "OrgUnit" and (nazwa := pierwsza("organization.legalName")):
        return nazwa
    return pierwsza("dc.title") or gettext("Untitled")


def sciezka_rekordu(uuid, typ=None, custom_url=None):
    """Kanoniczny adres rekordu, jak getItemPageRoute w Angularze."""
    identyfikator = custom_url or uuid
    if typ:
        return f"/entities/{typ.lower()}/{identyfikator}"
    return f"/items/{identyfikator}"


@dataclass
class Plik:
    uuid: str
    nazwa: str
    rozmiar: int
    mimetype: str | None
    format: str | None
    opis: str | None
    sekwencja: int | None
    glowny: bool
    widocznosc: WidocznoscPliku
    miniatura: str | None = None  # uuid miniatury z pakietu THUMBNAIL

    @property
    def publiczny(self):
        return self.widocznosc.stan == StanPliku.PUBLICZNY


@dataclass
class Powiazany:
    uuid: str
    nazwa: str
    typ: str | None
    data: str | None
    sciezka: str
    autorzy: list[str] = field(default_factory=list)
    abstrakt: str | None = None
    miniatura: str | None = None
    wydawca: str | None = None


@dataclass
class GrupaPowiazan:
    etykieta: str
    rekordy: list[Powiazany]
    wszystkich: int


@dataclass
class Kontener:
    uuid: str
    nazwa: str
    rodzaj: str  # "communities" albo "collections"

    @property
    def sciezka(self):
        return f"/{self.rodzaj}/{self.uuid}"


@dataclass
class Wersja:
    """Wiersz historii wersji (ds-item-versions w Angularze)."""

    id: int  # versionitem_id: adres /items/version/<id>
    numer: int
    data: object
    opis: str | None
    biezaca: bool
    # Rekord wersji w archiwum; False = w przygotowaniu (bez linku).
    w_archiwum: bool
    sciezka: str | None  # strona rekordu wersji, gdy publiczny


@dataclass
class Rekord:
    uuid: str
    stan: StanRekordu
    handle: str | None
    wyszukiwalny: bool
    ostatnia_zmiana: object
    metadane: dict[str, list[Wartosc]] = field(default_factory=dict)
    pliki: list[Plik] = field(default_factory=list)
    powiazania: list[GrupaPowiazan] = field(default_factory=list)
    kolekcje: list[Kontener] = field(default_factory=list)
    okruszki: list[Kontener] = field(default_factory=list)
    wersje: list[Wersja] = field(default_factory=list)

    @property
    def najnowsza_wersja(self):
        """Najnowsza wersja, gdy ten rekord nią nie jest (komunikat na górze)."""
        if self.wersje and not self.wersje[0].biezaca:
            return self.wersje[0]
        return None

    @property
    def numer_wersji(self):
        return next((w.numer for w in self.wersje if w.biezaca), None)

    def wartosci(self, *pola):
        return [w.wartosc for p in pola for w in self.metadane.get(p, [])]

    def pierwsza(self, *pola):
        wartosci = self.wartosci(*pola)
        return wartosci[0] if wartosci else None

    @property
    def typ(self):
        return self.pierwsza("dspace.entity.type")

    @property
    def custom_url(self):
        url = self.pierwsza("dspace.customurl")
        return url if url and WZOR_CUSTOM_URL.match(url) else None

    @property
    def nazwa(self):
        return nazwa_obiektu(self.metadane, self.typ)

    @property
    def sciezka(self):
        return sciezka_rekordu(self.uuid, self.typ, self.custom_url)

    @property
    def pliki_glowne(self):
        return [p for p in self.pliki if p.widocznosc.stan != StanPliku.BRAK]

    @property
    def miniatura(self):
        for p in self.pliki:
            if p.miniatura:
                return p.miniatura
        return None


# --- rozpoznanie identyfikatora z adresu ------------------------------------

SQL_PO_CUSTOM_URL = f"""
    select v.dspace_object_id from metadatavalue v
      join item i on i.uuid = v.dspace_object_id
     where v.metadata_field_id = {id_pola("'dspace.customurl'")}
       and v.text_value = %(url)s
     limit 1
"""


def uuid_rekordu(identyfikator):
    """UUID z adresu: wprost albo przez dspace.customurl (findByIdOrCustomUrl)."""
    if u := jako_uuid(identyfikator):
        return u
    if not WZOR_CUSTOM_URL.match(identyfikator):
        return None
    w = wiersz(SQL_PO_CUSTOM_URL, {"url": identyfikator})
    return str(w[0]) if w else None


# --- odcisk zmian do klucza cache --------------------------------------------

# Bez "or": przy "or" planner skanuje wszystkie polityki i relacje
# (docs/postgresql-profile.md, ×100: 10,3 ms → 0,19 ms).
SQL_ODCISK = """
    select i.last_modified,
           (select md5(coalesce(string_agg(
                    concat_ws(':', r.policy_id, r.action_id, r.epersongroup_id,
                              r.start_date, r.end_date), ',' order by r.policy_id),
                    ''))
              from resourcepolicy r
             where r.dspace_object = any (array(
                    select i.uuid
                    union all
                    select bb.bitstream_id from item2bundle ib
                      join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
                     where ib.item_id = i.uuid))),
           (select count(*) || ':' || coalesce(max(x.id), 0) from (
                select r.id from relationship r where r.left_id = i.uuid
                union all
                select r.id from relationship r
                 where r.right_id = i.uuid and r.left_id <> i.uuid) x),
           (select count(*) || ':' || coalesce(max(w.versionitem_id), 0)
              || ':' || coalesce(max(w.version_summary), '')
              from versionitem w
             where w.versionhistory_id = (select v.versionhistory_id
                                            from versionitem v
                                           where v.item_id = i.uuid limit 1))
      from item i where i.uuid = %(uuid)s
"""


def odcisk_rekordu(uuid):
    """Zmienia się przy każdej zmianie rekordu, jego polityk, plików i relacji.

    Zmiana polityki nie zawsze podbija item.last_modified, a embargo mija
    o północy — dlatego polityki wprost i data dnia w kluczu (patrz widok).
    Nowa wersja rekordu zmienia odcisk starej (komunikat „to nie jest
    najnowsza wersja”). Zmiana nazwy powiązanego rekordu tego odcisku nie
    zmienia: łapie ją TTL.
    """
    w = wiersz(SQL_ODCISK, {"uuid": uuid})
    return "|".join(str(x) for x in w) if w else None


# --- wczytanie rekordu -------------------------------------------------------

SQL_PODSTAWY = f"""
    select i.uuid, {stan_rekordu_sql("i")}, h.handle, i.discoverable, i.last_modified
      from item i
      left join handle h on h.resource_id = i.uuid
     where i.uuid = %(uuid)s
"""

DC_TITLE = id_pola("'dc.title'")
DC_DESCRIPTION = id_pola("'dc.description'")

SQL_PLIKI = f"""
    select bn.text_value, b.uuid, b.size_bytes, f.mimetype, f.short_description,
           (select v.text_value from metadatavalue v
             where v.dspace_object_id = b.uuid and v.metadata_field_id = {DC_TITLE}
             order by v.place limit 1),
           (select v.text_value from metadatavalue v
             where v.dspace_object_id = b.uuid
               and v.metadata_field_id = {DC_DESCRIPTION}
             order by v.place limit 1),
           b.sequence_id, bu.primary_bitstream_id = b.uuid,
           {stan_pliku_sql("b")}, {embargo_pliku_sql("b")}
      from item2bundle ib
      join bundle bu on bu.uuid = ib.bundle_id
      join metadatavalue bn on bn.dspace_object_id = bu.uuid
                           and bn.metadata_field_id = {DC_TITLE}
      join bundle2bitstream bb on bb.bundle_id = bu.uuid
      join bitstream b on b.uuid = bb.bitstream_id
      left join bitstreamformatregistry f
             on f.bitstream_format_id = b.bitstream_format_id
     where ib.item_id = %(uuid)s
       and bn.text_value in ('ORIGINAL', 'THUMBNAIL')
       and not b.deleted
     order by bn.text_value, bb.bitstream_order
"""


def _pliki(uuid):
    oryginaly, miniatury = [], {}
    for pakiet, b, rozmiar, mime, fmt, nazwa, opis, seq, glowny, stan, od in wiersze(
        SQL_PLIKI, {"uuid": uuid}
    ):
        widocznosc = widocznosc_z_wiersza(stan, od)
        if pakiet == "THUMBNAIL":
            # Miniatura pokazujemy tylko, gdy sama jest publiczna.
            if widocznosc.stan == StanPliku.PUBLICZNY and nazwa:
                miniatury[nazwa] = str(b)
            continue
        oryginaly.append(
            Plik(
                str(b),
                nazwa or gettext("file"),
                rozmiar or 0,
                mime,
                fmt,
                opis,
                seq,
                bool(glowny),
                widocznosc,
            )
        )
    # Miniatura DSpace'a nazywa się jak oryginał + ".jpg" (filtr ImageMagick).
    for p in oryginaly:
        p.miniatura = miniatury.get(f"{p.nazwa}.jpg")
    return oryginaly


# Widoczność, liczność i pierwsze LIMIT_W_GRUPIE w grupie liczy baza:
# osoba z 19 tys. publikacji nie ściąga metadanych wszystkich
# (docs/postgresql-profile.md, ×100: ~470 ms → ~25 ms).
SQL_RELACJE = f"""
    with rel as (
        select rt.leftward_type etykieta, r.right_id inny, r.left_place miejsce
          from relationship r join relationship_type rt on rt.id = r.type_id
         where r.left_id = %(uuid)s
        union all
        select rt.rightward_type, r.left_id, r.right_place
          from relationship r join relationship_type rt on rt.id = r.type_id
         where r.right_id = %(uuid)s and r.left_id <> %(uuid)s
    ), widoczne as (
        select rel.*,
               row_number() over (partition by etykieta order by miejsce, inny) nr,
               count(*) over (partition by etykieta) razem
          from rel join item i on i.uuid = rel.inny
         where {stan_rekordu_sql("i")} = '{StanRekordu.PUBLICZNY}'
    )
    select etykieta, inny, razem from widoczne
     where nr <= %(limit)s
     order by etykieta, nr
"""

POLA_POWIAZANYCH = (
    "dc.title",
    "person.familyName",
    "person.givenName",
    "organization.legalName",
    "dc.date.issued",
    "dspace.entity.type",
    "dspace.customurl",
)

SQL_METADANE_WIELU = SQL_METADANE.replace(
    "select s.short_id,", "select v.dspace_object_id, s.short_id,"
).replace(
    "where v.dspace_object_id = %(uuid)s",
    "where v.dspace_object_id = any(%(uuidy)s)"
    " and s.short_id || '.' || f.element || coalesce('.' || f.qualifier, '')"
    # LIKE: pola mogą mieć wzorzec (dc.contributor.% jak dc.contributor.* w Angularze).
    " like any(%(pola)s)",
)

SQL_STANY_WIELU = f"""
    select i.uuid, {stan_rekordu_sql("i")} from item i where i.uuid = any(%(uuidy)s)
"""

# Etykiety relacji z typowej konfiguracji encji DSpace'a.
ETYKIETY_RELACJI = {
    "isAuthorOfPublication": pgettext_lazy("relation", "Authors"),
    "isPublicationOfAuthor": pgettext_lazy("relation", "Publications"),
    "isOrgUnitOfPublication": pgettext_lazy("relation", "Organizational units"),
    "isPublicationOfOrgUnit": pgettext_lazy("relation", "Publications of the unit"),
    "isProjectOfPublication": pgettext_lazy("relation", "Projects"),
    "isPublicationOfProject": pgettext_lazy("relation", "Publications of the project"),
    "isProjectOfPerson": pgettext_lazy("relation", "Projects"),
    "isPersonOfProject": pgettext_lazy("relation", "People"),
    "isOrgUnitOfPerson": pgettext_lazy("relation", "Organizational units"),
    "isPersonOfOrgUnit": pgettext_lazy("relation", "People"),
    "isOrgUnitOfProject": pgettext_lazy("relation", "Organizational units"),
    "isProjectOfOrgUnit": pgettext_lazy("relation", "Projects"),
    "isParentOrgUnitOf": pgettext_lazy("relation", "Child units"),
    "isChildOrgUnitOf": pgettext_lazy("relation", "Parent unit"),
    "isJournalIssueOfPublication": pgettext_lazy("relation", "Journal issue"),
    "isPublicationOfJournalIssue": pgettext_lazy("relation", "Articles"),
    "isJournalVolumeOfIssue": pgettext_lazy("relation", "Volume"),
    "isIssueOfJournalVolume": pgettext_lazy("relation", "Issues"),
    "isJournalOfVolume": pgettext_lazy("relation", "Journal"),
    "isVolumeOfJournal": pgettext_lazy("relation", "Volumes"),
    "isFundingAgencyOfProject": pgettext_lazy("relation", "Funding agency"),
    "isProjectOfFundingAgency": pgettext_lazy("relation", "Funded projects"),
}

LIMIT_W_GRUPIE = 25


# Autorzy w wierszu wyniku jak searchResult.authorMetadata Angulara
# (default-app-config.ts): dc.contributor.author, dc.creator, dc.contributor.*.
POLA_AUTOROW = ("dc.contributor.author", "dc.creator", "dc.contributor.%")
# Wartość zastępcza relacji, którą Angular pomija (PLACEHOLDER_VALUE).
ZASTEPCZA = "#PLACEHOLDER_PARENT_METADATA_VALUE#"

POLA_OPISU = (
    *POLA_AUTOROW,
    "dc.description.abstract",
    "dc.publisher",
)

SQL_MINIATURY_WIELU = f"""
    select distinct on (ib.item_id) ib.item_id, b.uuid
      from item2bundle ib
      join metadatavalue bn on bn.dspace_object_id = ib.bundle_id
                           and bn.metadata_field_id = {DC_TITLE}
                           and bn.text_value = 'THUMBNAIL'
      join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
      join bitstream b on b.uuid = bb.bitstream_id
     where ib.item_id = any(%(uuidy)s)
       and {stan_pliku_sql("b")} = '{StanPliku.PUBLICZNY}'
     order by ib.item_id, bb.bitstream_order
"""


def autorzy_wyniku(md) -> list[str]:
    """Osoby w wierszu wyniku w kolejności Angulara (Metadata.all z kluczami
    searchResult.authorMetadata): najpierw dc.contributor.author, potem
    dc.creator, potem pozostałe dc.contributor.* w kolejności kluczy z REST
    (alfabetycznej); w polu po kolei (place), bez wartości zastępczej."""
    klucze = ["dc.contributor.author", "dc.creator"] + sorted(
        k
        for k in md
        if k.startswith("dc.contributor.") and k != "dc.contributor.author"
    )
    return [w.wartosc for k in klucze for w in md.get(k, []) if w.wartosc != ZASTEPCZA]


def skroty_rekordow(uuidy, jezyk, *, z_opisem=False) -> dict[str, Powiazany]:
    """Nazwa, typ, data i adres wielu rekordów — tylko publicznych.

    ``z_opisem``: także autorzy, abstrakt i miniatura (listy wyników).
    Stała liczba zapytań niezależnie od liczby rekordów.
    """
    uuidy = sorted({str(u) for u in uuidy})
    if not uuidy:
        return {}
    publiczne = sorted(
        str(u)
        for u, s in wiersze(SQL_STANY_WIELU, {"uuidy": uuidy})
        if s == StanRekordu.PUBLICZNY
    )
    pola = list(POLA_POWIAZANYCH) + (list(POLA_OPISU) if z_opisem else [])
    md_wiersze = defaultdict(list)
    for u, *reszta in wiersze(SQL_METADANE_WIELU, {"uuidy": publiczne, "pola": pola}):
        md_wiersze[str(u)].append(reszta)
    miniatury = (
        {str(i): str(b) for i, b in wiersze(SQL_MINIATURY_WIELU, {"uuidy": publiczne})}
        if z_opisem
        else {}
    )
    wynik = {}
    for u in publiczne:
        md = przefiltruj(md_wiersze[u], rekord=True, jezyk=jezyk)

        def pierwsza(pole, md=md):
            return md[pole][0].wartosc if pole in md else None

        typ = pierwsza("dspace.entity.type")
        url = pierwsza("dspace.customurl")
        url = url if url and WZOR_CUSTOM_URL.match(url) else None
        wynik[u] = Powiazany(
            u,
            nazwa_obiektu(md, typ),
            typ,
            pierwsza("dc.date.issued"),
            sciezka_rekordu(u, typ, url),
            autorzy=autorzy_wyniku(md),
            abstrakt=pierwsza("dc.description.abstract"),
            miniatura=miniatury.get(u),
            wydawca=pierwsza("dc.publisher") if z_opisem else None,
        )
    return wynik


def _powiazania(uuid, jezyk):
    relacje = wiersze(SQL_RELACJE, {"uuid": uuid, "limit": LIMIT_W_GRUPIE})
    if not relacje:
        return []
    skroty = skroty_rekordow((r[1] for r in relacje), jezyk)
    grupy: dict[str, list[Powiazany]] = defaultdict(list)
    liczby: dict[str, int] = {}
    for etykieta, inny, razem in relacje:
        liczby[etykieta] = razem
        if (skrot := skroty.get(str(inny))) is not None:
            grupy[etykieta].append(skrot)
    return [
        GrupaPowiazan(str(ETYKIETY_RELACJI.get(e, e)), grupy[e], liczby[e])
        for e in grupy
    ]


def ostatnie_rekordy(jezyk, limit=40) -> list[Powiazany]:
    # Z Solra: sortowanie po item.last_modified w SQL (bez indeksu, z
    # widocznością liczoną dla każdego wiersza) kosztowało ~135 ms przy 49 tys.
    # rekordów. Skróty i tak przechodzą przez widoczność z bazy.
    from turbo.solr import ostatnio_dodane

    uuidy = ostatnio_dodane(limit)
    skroty = skroty_rekordow(uuidy, jezyk, z_opisem=True)
    return [skroty[u] for u in uuidy if u in skroty]


SQL_KOLEKCJE = f"""
    select c.uuid, (select v.text_value from metadatavalue v
                     where v.dspace_object_id = c.uuid
                       and v.metadata_field_id = {DC_TITLE}
                     order by v.place limit 1),
           c.uuid = i.owning_collection
      from collection2item ci
      join collection c on c.uuid = ci.collection_id
      join item i on i.uuid = ci.item_id
     where ci.item_id = %(uuid)s
     order by 3 desc, 2
"""

SQL_OKRUSZKI = f"""
    with recursive sciezka(uuid, poziom) as (
        select cc.community_id, 1 from community2collection cc
         where cc.collection_id = %(kolekcja)s
        union all
        select c2c.parent_comm_id, s.poziom + 1 from community2community c2c
          join sciezka s on s.uuid = c2c.child_comm_id
         where s.poziom < 20
    )
    select s.uuid, (select v.text_value from metadatavalue v
                     where v.dspace_object_id = s.uuid
                       and v.metadata_field_id = {DC_TITLE}
                     order by v.place limit 1)
      from sciezka s order by s.poziom desc
"""


def _kolekcje_i_okruszki(uuid):
    kolekcje = [
        Kontener(str(u), nazwa or gettext("Collection"), "collections")
        for u, nazwa, _glowna in wiersze(SQL_KOLEKCJE, {"uuid": uuid})
    ]
    if not kolekcje:
        return [], []
    okruszki = [
        Kontener(str(u), nazwa or gettext("Community"), "communities")
        for u, nazwa in wiersze(SQL_OKRUSZKI, {"kolekcja": kolekcje[0].uuid})
    ]
    return kolekcje, okruszki + [kolekcje[0]]


# Kolejność jak VersionDAOImpl.findVersionsWithItems: numer malejąco,
# tylko wersje z rekordem. Pierwsza = najnowsza (VersionHistoryService).
SQL_WERSJE = f"""
    select w.versionitem_id, w.version_number, w.version_date, w.version_summary,
           w.item_id = %(uuid)s, i.in_archive and not i.withdrawn, i.uuid,
           {stan_rekordu_sql("i")},
           (select v.text_value from metadatavalue v
             where v.dspace_object_id = i.uuid
               and v.metadata_field_id = {id_pola("'dspace.entity.type'")}
             order by v.place limit 1)
      from versionitem w
      join item i on i.uuid = w.item_id
     where w.versionhistory_id = (select v.versionhistory_id from versionitem v
                                   where v.item_id = %(uuid)s limit 1)
     order by w.version_number desc
"""


def wersje_rekordu(uuid, kursor=None) -> list[Wersja]:
    if settings.DSPACE_WERSJE_TYLKO_ADMIN:
        return []
    return [
        Wersja(
            id_,
            numer,
            data,
            opis,
            biezaca,
            w_archiwum,
            sciezka_rekordu(str(u), typ) if stan == StanRekordu.PUBLICZNY else None,
        )
        for id_, numer, data, opis, biezaca, w_archiwum, u, stan, typ in wiersze(
            SQL_WERSJE, {"uuid": uuid}, kursor
        )
    ]


SQL_PODSTAWY_WIELU = SQL_PODSTAWY.replace(
    "where i.uuid = %(uuid)s", "where i.uuid = any(%(uuidy)s)"
)
SQL_WSZYSTKIE_METADANE_WIELU = SQL_METADANE.replace(
    "select s.short_id,", "select v.dspace_object_id, s.short_id,"
).replace(
    "where v.dspace_object_id = %(uuid)s", "where v.dspace_object_id = any(%(uuidy)s)"
)


def rekordy_z_metadanymi(uuidy, *, jezyk=None) -> list[Rekord]:
    """Publiczne rekordy z wszystkimi widocznymi metadanymi (bez plików,
    powiązań i wersji), w kolejności ``uuidy``; niepubliczne pominięte.

    Dwa zapytania niezależnie od liczby rekordów (kanały, eksport wyników).
    """
    uuidy = [str(u) for u in uuidy]
    if not uuidy:
        return []
    rekordy = {
        str(w[0]): Rekord(str(w[0]), StanRekordu(w[1]), w[2], w[3], w[4])
        for w in wiersze(SQL_PODSTAWY_WIELU, {"uuidy": uuidy})
        if w[1] == StanRekordu.PUBLICZNY
    }
    md_wiersze = defaultdict(list)
    for u, *reszta in wiersze(SQL_WSZYSTKIE_METADANE_WIELU, {"uuidy": list(rekordy)}):
        md_wiersze[str(u)].append(reszta)
    for u, r in rekordy.items():
        r.metadane = przefiltruj(md_wiersze[u], rekord=True, jezyk=jezyk)
    return [rekordy[u] for u in uuidy if u in rekordy]


def wczytaj_rekord(uuid, *, jezyk=None, pelny=True) -> Rekord | None:
    """Rekord do wyświetlenia. Dla niepublicznego tylko podstawy (bez treści)."""
    w = wiersz(SQL_PODSTAWY, {"uuid": uuid})
    if not w:
        return None
    rekord = Rekord(str(w[0]), StanRekordu(w[1]), w[2], w[3], w[4])
    if rekord.stan != StanRekordu.PUBLICZNY or not pelny:
        return rekord
    rekord.metadane = metadane_obiektu(rekord.uuid, jezyk=jezyk)
    rekord.pliki = _pliki(rekord.uuid)
    rekord.powiazania = _powiazania(rekord.uuid, jezyk)
    rekord.kolekcje, rekord.okruszki = _kolekcje_i_okruszki(rekord.uuid)
    rekord.wersje = wersje_rekordu(rekord.uuid)
    return rekord
