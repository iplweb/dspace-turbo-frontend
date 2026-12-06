"""Nagłówek ``Link`` (Signposting) rekordu z bazy, bez REST-a.

Odtwarza ``GET /server/signposting/links/<uuid>`` DSpace'a 10
(``LinksetRestController.getHeader`` → ``LinksetServiceImpl
.createLinksetNodesForSingleLinkset``) dla rekordu i domyślnej konfiguracji
``config/spring/rest/signposting.xml``. Wynik jest identyczny z tym, co
``rest.naglowek_link`` składa z odpowiedzi REST — sprawdza to
``tests/test_signposting.py`` na każdym rekordzie bazy.

Procesory rekordu DSpace wywołuje w kolejności nazw klas
(``DSpaceServiceManager.getServicesByType`` sortuje po
``getClass().getName()``), więc kolejność linków jest stała:

1. ``author`` (``ItemAuthorProcessor``): ORCID *pierwszego* autora, czyli
   rekordu z pierwszej wartości ``relation.isAuthorOfPublication`` (metadana
   wirtualna z relacji), pole ``person.identifier.orcid``, wzór
   ``http://orcid.org/{0}``. Tylko jeden link, nawet przy wielu autorach.
   DSpace nie sprawdza widoczności rekordu autora — Turbo też nie (parytet).
2. ``item`` (``ItemContentBitstreamsProcessor``): każdy plik z pakietów
   ORIGINAL, z typem MIME formatu (brak formatu = „Unknown”). Bez
   sprawdzania dostępu: DSpace podaje też pliki pod embargiem i zastrzeżone
   (sam adres i typ; pobranie i tak sprawdza uprawnienia).
3. ``describedby`` (``ItemDescribedbyProcessor``): eksport metadanych.
4. ``cite-as`` (``ItemIdentifierProcessor``): pierwsza wartość
   ``dc.identifier.uri`` (handle w postaci adresu; DOI tylko wtedy, gdy
   stoi w tym polu).
5. ``license`` (``ItemLicenseProcessor`` → ``CreativeCommonsService
   .getLicenseURL``): pierwsza wartość pola ``cc.license.uri``
   (``dc.rights.uri``). Pliku ``license_url`` z pakietu CC-LICENSE DSpace
   szuka tylko przy pustym ``cc.license.uri`` — tego Turbo nie obsługuje
   (wtedy ``TURBO_SIGNPOSTING=rest``).
6. ``linkset`` (``ItemLinksetProcessor``): dwa adresy zestawu linków.
7. ``type`` (``ItemTypeProcessor``): zawsze ``schema.org/AboutPage``, do tego
   ``dc.type`` (pierwsza wartość, pole bez kwalifikatora) zamienione na adres
   schema.org (``mapConverter-dspace-to-schema-org-uri.properties``, nieznany
   typ = ``CreativeWork``).

Gdy rekord ma co najmniej ``signposting.item.bitstreams.limit`` plików
w ORIGINAL (licząc wszystkie, także usunięte, ale wciąż w pakiecie), DSpace
pomija wszystkie procesory poza ``linkset``.

Metadane DSpace czyta tu przez ``ItemService`` bez filtrów REST-a: wszystkie
języki, bez ``metadata.hide.*`` i ``security_level``. Dlatego Turbo nie bierze
ich z ``Rekord.metadane`` (tam są już przefiltrowane dla czytelnika), tylko
jednym własnym zapytaniem.

Rekord nieodkrywalny (``discoverable = false``) dostaje od DSpace'a 403,
czyli bez nagłówka. Wycofanych i zastrzeżonych Turbo nie pyta wcale (strona
410 albo przekierowanie do panelu).
"""

import functools
import logging
import re
from pathlib import Path

from django.conf import settings

from turbo import rest
from turbo.baza import wiersz

logger = logging.getLogger(__name__)

# config/spring/rest/signposting.xml (DSpace 10, bez zmian od 7.6).
POLE_AUTORA = "relation.isAuthorOfPublication"
POLE_ORCID = "person.identifier.orcid"
WZOR_ORCID = "http://orcid.org/{0}"
POLE_IDENTYFIKATORA = "dc.identifier.uri"
# dspace.cfg: cc.license.uri
POLE_LICENCJI = "dc.rights.uri"
ABOUT_PAGE = "https://schema.org/AboutPage"
TYP_DOMYSLNY = "https://schema.org/CreativeWork"

# config/crosswalks/signposting/mapConverter-dspace-to-schema-org-uri.properties
# z DSpace'a 10. Własny plik: DSPACE_SIGNPOSTING_TYPE_MAP.
MAPA_TYPOW = {
    "Animation": "https://schema.org/3DModel",
    "Article": "https://schema.org/ScholarlyArticle",
    "Book": "https://schema.org/Book",
    "Book chapter": "https://schema.org/Chapter",
    "Dataset": "https://schema.org/Dataset",
    "Learning Object": "https://schema.org/LearningResource",
    "Image": "https://schema.org/ImageObject",
    "Image, 3-D": "https://schema.org/3DModel",
    "Map": "https://schema.org/Map",
    "Musical Score": "https://schema.org/MusicComposition",
    "Plan or blueprint": "https://schema.org/Map",
    "Preprint": "https://schema.org/VisualArtwork",
    "Presentation": "https://schema.org/PresentationDigitalDocument",
    "Recording, acoustical": "https://schema.org/MusicRecording",
    "Recording, musical": "https://schema.org/MusicRecording",
    "Recording, oral": "https://schema.org/MusicRecording",
    "Software": "https://schema.org/SoftwareApplication",
    "Technical Report": "https://schema.org/Report",
    "Thesis": "https://schema.org/Thesis",
    "Video": "https://schema.org/VideoObject",
    "Working Paper": "https://schema.org/TechArticle",
    "Other": "https://schema.org/CreativeWork",
}


# Pola metadanych potrzebne nagłówkowi. Identyfikatory pól rozwiązuje jedno
# CTE na zapytanie (zamiast podzapytania na każde pole), wartości rekordu
# drugie. Pierwsza wartość pola jak ``getMetadataFirstValue(..., Item.ANY)``:
# wszystkie języki, po place, przy zdublowanym place po metadata_value_id.
POLA = [
    "dspace.entity.type",
    "dc.title",
    POLE_AUTORA,
    POLE_ORCID,
    POLE_IDENTYFIKATORA,
    POLE_LICENCJI,
    "dc.type",
]


def _id(pole):
    return f"(select p.id from pola p where p.nazwa = '{pole}')"


def _pierwsza(pole, obiekt):
    return f"""
        (select v.text_value from metadatavalue v
          where v.dspace_object_id = {obiekt} and v.metadata_field_id = {_id(pole)}
          order by v.place, v.metadata_value_id limit 1)
    """


# Pierwszy autor = pierwsza wartość wirtualnego relation.isAuthorOfPublication
# (RelationshipMetadataServiceImpl): relacje, w których rekord stoi po stronie
# zgodnej ze swoim typem encji (ItemService.getEntityType: pierwsza wartość
# dspace.entity.type, entity_type bez względu na wielkość liter), a drugi rekord
# jest „najnowszy” (latest_version_status: 0 BOTH, 1 LEFT_ONLY, 2 RIGHT_ONLY).
# Pole musi być w rejestrze, inaczej DSpace wartości nie tworzy.
SQL = f"""
    with pola as materialized (
        select s.short_id || '.' || f.element || coalesce('.' || f.qualifier, '')
                   as nazwa,
               f.metadata_field_id as id
          from metadatafieldregistry f
          join metadataschemaregistry s using (metadata_schema_id)
         where s.short_id || '.' || f.element || coalesce('.' || f.qualifier, '')
               = any(%(pola)s)
    ), encja as materialized (
        select et.id from entity_type et
         where upper(et.label) = upper({_pierwsza("dspace.entity.type", "%(uuid)s")})
         limit 1
    ), autor as materialized (
        select a.inny from (
            select r.right_id inny, r.left_place miejsce, r.id
              from relationship r
              join relationship_type rt on rt.id = r.type_id
             where r.left_id = %(uuid)s
               and rt.left_type = (select id from encja)
               and rt.leftward_type = %(relacja)s
               and r.latest_version_status <> 1
            union all
            select r.left_id, r.right_place, r.id
              from relationship r
              join relationship_type rt on rt.id = r.type_id
             where r.right_id = %(uuid)s
               and rt.right_type = (select id from encja)
               and rt.rightward_type = %(relacja)s
               and r.latest_version_status <> 2
               and not (r.left_id = %(uuid)s
                        and rt.left_type = (select id from encja))
        ) a
         where {_id(POLE_AUTORA)} is not null
         order by a.miejsce, a.id limit 1
    )
    select i.discoverable,
           {_pierwsza(POLE_ORCID, "(select inny from autor)")},
           {_pierwsza(POLE_IDENTYFIKATORA, "i.uuid")},
           {_pierwsza(POLE_LICENCJI, "i.uuid")},
           {_pierwsza("dc.type", "i.uuid")},
           array(
             select b.uuid::text || ' ' || coalesce(
                      f.mimetype,
                      (select u.mimetype from bitstreamformatregistry u
                        where u.short_description = 'Unknown' limit 1),
                      '')
               from item2bundle ib
               join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
               join bitstream b on b.uuid = bb.bitstream_id
               left join bitstreamformatregistry f
                      on f.bitstream_format_id = b.bitstream_format_id
              where ib.item_id = i.uuid
                and {_pierwsza("dc.title", "ib.bundle_id")} = 'ORIGINAL'
              order by ib.bundle_id, bb.bitstream_order
           )
      from item i where i.uuid = %(uuid)s
"""


# --- mapa dc.type → schema.org ------------------------------------------------

_ESCAPE = {"t": "\t", "n": "\n", "r": "\r", "f": "\f"}


def wczytaj_properties(tekst):
    """Plik ``.properties`` jak ``java.util.Properties.load`` (bez sekcji)."""
    wynik = {}
    linie = tekst.splitlines()
    i = 0
    while i < len(linie):
        linia = linie[i].lstrip(" \t\f")
        i += 1
        if not linia or linia[0] in "#!":
            continue
        # Kontynuacja: nieparzysta liczba \ na końcu linii.
        while (len(linia) - len(linia.rstrip("\\"))) % 2 == 1 and i < len(linie):
            linia = linia[:-1] + linie[i].lstrip(" \t\f")
            i += 1
        klucz, wartosc = _rozdziel(linia)
        wynik[_odescapuj(klucz)] = _odescapuj(wartosc)
    return wynik


def _rozdziel(linia):
    j = 0
    while j < len(linia):
        znak = linia[j]
        if znak == "\\":
            j += 2
            continue
        if znak in "=: \t\f":
            break
        j += 1
    klucz, reszta = linia[:j], linia[j:]
    reszta = reszta.lstrip(" \t\f")
    if reszta[:1] in ("=", ":"):
        reszta = reszta[1:].lstrip(" \t\f")
    return klucz, reszta


def _odescapuj(tekst):
    return re.sub(
        r"\\(u[0-9a-fA-F]{4}|.)",
        lambda m: (
            chr(int(m.group(1)[1:], 16))
            if len(m.group(1)) == 5
            else _ESCAPE.get(m.group(1), m.group(1))
        ),
        tekst,
    )


@functools.cache
def mapa_typow():
    if plik := settings.DSPACE_SIGNPOSTING_TYPE_MAP:
        return wczytaj_properties(Path(plik).read_text(encoding="latin-1"))
    return MAPA_TYPOW


def typ_schema_org(typ):
    """``SimpleMapConverter.getValue`` z wartością domyślną CreativeWork.

    Typ spoza mapy → CreativeWork; typ z pustą wartością w mapie → sam typ.
    """
    wartosc = mapa_typow().get(typ, TYP_DOMYSLNY)
    return wartosc if wartosc.strip() else typ


# --- składanie linków ---------------------------------------------------------


def linki(uuid, dane):
    """Lista (href, rel, type, profile) z wiersza ``SQL`` albo None (403/404)."""
    if dane is None:
        return None
    wyszukiwalny, orcid, identyfikator, licencja, typ, pliki = dane
    if not wyszukiwalny:
        return None
    ui = settings.DSPACE_UI_URL
    sciezka = settings.DSPACE_SIGNPOSTING_PATH
    zestaw = f"{ui}/{sciezka}/linksets/{uuid}"
    linkset = [
        (zestaw, "linkset", "application/linkset", None),
        (zestaw + "/json", "linkset", "application/linkset+json", None),
    ]
    if len(pliki) >= settings.DSPACE_SIGNPOSTING_LIMIT_PLIKOW:
        return linkset

    wynik = []
    if orcid and orcid.strip():
        wynik.append((WZOR_ORCID.format(orcid), "author", None, None))
    for plik in pliki:
        uuid_pliku, _, mime = plik.partition(" ")
        wynik.append((f"{ui}/bitstreams/{uuid_pliku}/download", "item", mime, None))
    wynik.append(
        (
            f"{ui}/{sciezka}/describedby/{uuid}",
            "describedby",
            settings.DSPACE_SIGNPOSTING_DESCRIBEDBY_MIME,
            settings.DSPACE_SIGNPOSTING_DESCRIBEDBY_PROFILE or None,
        )
    )
    if identyfikator is not None:
        wynik.append((identyfikator, "cite-as", None, None))
    if licencja and licencja.strip():
        wynik.append((licencja, "license", None, None))
    wynik.extend(linkset)
    wynik.append((ABOUT_PAGE, "type", None, None))
    if typ and typ.strip():
        wynik.append((typ_schema_org(typ), "type", None, None))
    return wynik


def formatuj(linki_):
    """Wartość nagłówka ``Link`` — ten sam format co ``rest.naglowek_link``."""
    czesci = []
    for href, rel, typ, profil in linki_ or ():
        link = [f"<{href}>", f'rel="{rel}"']
        if typ:
            link.append(f'type="{typ}"')
        if profil:
            link.append(f'profile="{profil}"')
        czesci.append("; ".join(link))
    return ", ".join(czesci) or None


def linki_rekordu(uuid):
    """Linki z bazy: jedno zapytanie (``SQL``)."""
    parametry = {
        "uuid": uuid,
        "pola": POLA,
        "relacja": POLE_AUTORA.split(".", 1)[1],
    }
    return linki(uuid, wiersz(SQL, parametry))


def naglowek_link(uuid):
    """Nagłówek ``Link`` rekordu albo None, według ``TURBO_SIGNPOSTING``.

    ``baza`` (domyślnie): z bazy; ``rest``: z REST DSpace'a (wolniej, ale
    z każdą konfiguracją DSpace'a); ``0``: bez nagłówka (Signposting wyłączony
    w DSpace, ``signposting.enabled = false``).
    """
    match settings.TURBO_SIGNPOSTING:
        case "rest":
            return formatuj(rest.linki_signpostingu(uuid))
        case "0":
            return None
        case _:
            return formatuj(linki_rekordu(uuid))
