"""Raporty odsłon (/statistics/...) wprost z rdzenia ``statistics`` Solra.

Te same zapytania, które składa DSpace 10 dla REST
``/api/statistics/usagereports`` (``UsageReportUtils`` →
``StatisticsDataVisits`` → ``SolrLoggerServiceImpl.query``):

- zapytanie obiektu: ``type:<T> AND  (id:<uuid> OR id:<legacy id>)``,
  dla pobrań rekordu ``type:0 AND (owningItem:<uuid> OR owningItem:<legacy>)``;
- filtry zawsze: ``-isBot:true`` (``solr-statistics.query.filter.isBot``),
  pakiety plików z ``solr-statistics.query.filter.bundles`` (ORIGINAL) i
  tylko odsłony: ``-(statistics_type:[* TO *] AND -statistics_type:view)``;
- TotalVisits: faseta ``id`` (limit 10, mincount 1), pierwsza wartość;
- TotalVisitsPerMonth: ``facet.range`` po ``time`` od ``NOW/MONTH-6MONTHS``
  do ``NOW/MONTH+1MONTH`` (``usage-statistics.start/endDateInterval``),
  mincount 0, plus filtr ``time:[…]`` liczony od lokalnej daty backendu;
- TotalDownloads: faseta ``id`` pobrań plików rekordu, nazwy plików z bazy;
- TopCountries / TopCities: faseta ``countryCode`` / ``city`` (limit 100);
- strona /statistics (Site): 10 najczęściej oglądanych rekordów (``type:2``).

Pomijamy rdzenie roczne (``statistics-YYYY`` po ``shardSolrIndex``): Turbo
pyta tylko rdzeń główny.
"""

import datetime
from dataclasses import dataclass, field

from babel import Locale, UnknownLocaleError
from django.conf import settings
from django.utils import formats, timezone
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _

from turbo import solr
from turbo.baza import id_pola, wiersze

# org.dspace.core.Constants
BITSTREAM, ITEM, COLLECTION, COMMUNITY, SITE = 0, 2, 3, 4, 5


@dataclass
class Punkt:
    id: str
    etykieta: str
    odslony: int


@dataclass
class Raport:
    typ: str  # TotalVisits, TotalVisitsPerMonth, …
    punkty: list[Punkt] = field(default_factory=list)


# Tytuły raportów jak w Angularze (statistics.table.title.*).
TYTULY = {
    "TotalVisits": _("Total visits"),
    "TotalVisitsPerMonth": _("Total visits per month"),
    "TotalDownloads": _("File Visits"),
    "TopCountries": _("Top country views"),
    "TopCities": _("Top city views"),
}


def _select(parametry):
    rdzen = settings.DSPACE_SOLR_STATISTICS_CORE
    odp = solr.klient().get(f"/{rdzen}/select", params=[*parametry, ("wt", "json")])
    odp.raise_for_status()
    return odp.json()


def _filtry():
    filtry = []
    if settings.DSPACE_STATYSTYKI_BEZ_BOTOW:
        filtry.append(("fq", "-isBot:true"))
    if pakiety := settings.DSPACE_STATYSTYKI_PAKIETY:
        # Dosłownie jak SolrLoggerServiceImpl (także brak spacji przed "-").
        warunek = " AND ".join(f"-bundleName:{p}" for p in pakiety)
        filtry.append(("fq", f"-(bundleName:[* TO *]{warunek})"))
    return filtry


TYLKO_ODSLONY = "-(statistics_type:[* TO *] AND -statistics_type:view)"


def _faseta(q, pole, limit, *, mincount=1, fq=()):
    dane = _select(
        [
            ("q", q),
            ("rows", "0"),
            ("facet", "true"),
            ("facet.field", pole),
            ("facet.limit", str(limit)),
            ("facet.mincount", str(mincount)),
            *_filtry(),
            ("fq", TYLKO_ODSLONY),
            *[("fq", f) for f in fq],
        ]
    )
    surowe = dane["facet_counts"]["facet_fields"].get(pole, [])
    return list(zip(surowe[::2], surowe[1::2]))


@dataclass
class Obiekt:
    uuid: str
    typ: int
    legacy_id: int | None
    nazwa: str


def _zapytanie(obj: Obiekt):
    # " (id:…)" ze spacją na początku, jak w StatisticsDataVisits.Query.
    return f"type:{obj.typ} AND  (id:{obj.uuid} OR id:{obj.legacy_id})"


def wizyty(obj: Obiekt) -> Raport:
    wyniki = _faseta(_zapytanie(obj), "id", 10)
    return Raport(
        "TotalVisits", [Punkt(obj.uuid, obj.nazwa, wyniki[0][1] if wyniki else 0)]
    )


def _filtr_czasu(dzis):
    """``time:[…]`` z StatisticsSolrDateFilter: miesiące od lokalnej daty."""
    poczatek = dzis.replace(day=1)

    def przesun(data, miesiace):
        m = data.month - 1 + miesiace
        return data.replace(year=data.year + m // 12, month=m % 12 + 1)

    od = przesun(poczatek, settings.DSPACE_STATYSTYKI_MIESIACE_OD)
    do = przesun(poczatek, settings.DSPACE_STATYSTYKI_MIESIACE_DO)
    return f"time:[{od.isoformat()}T00:00:00Z TO {do.isoformat()}T00:00:00Z]"


def wizyty_miesiecznie(obj: Obiekt) -> Raport:
    od = settings.DSPACE_STATYSTYKI_MIESIACE_OD
    do = settings.DSPACE_STATYSTYKI_MIESIACE_DO
    czas = _filtr_czasu(timezone.localdate())
    q = _zapytanie(obj)
    # DSpace bierze najczęstszą wartość fasety id (mincount 0) i liczy
    # miesiące dla „id:<ta wartość> AND <zapytanie>”: gdy obiekt nie ma
    # odsłon w oknie, wychodzą same zera.
    najczestsze = _faseta(q, "id", 10, mincount=0, fq=[czas])
    q_mies = f"id:{najczestsze[0][0]} AND {q}" if najczestsze else q
    dane = _select(
        [
            ("q", q_mies),
            ("rows", "0"),
            ("facet", "true"),
            ("facet.mincount", "0"),
            ("facet.range", "time"),
            ("f.time.facet.range.start", f"NOW/MONTH{od:+d}MONTHS"),
            ("f.time.facet.range.end", f"NOW/MONTH{do:+d}MONTH"),
            ("f.time.facet.range.gap", "+1MONTH"),
            *_filtry(),
            ("fq", TYLKO_ODSLONY),
            ("fq", czas),
        ]
    )
    surowe = dane["facet_counts"]["facet_ranges"]["time"]["counts"]
    punkty = []
    for wartosc, liczba in zip(surowe[::2], surowe[1::2]):
        data = datetime.datetime.fromisoformat(wartosc)
        punkty.append(Punkt(f"{data:%Y-%m}", formats.date_format(data, "F Y"), liczba))
    return Raport("TotalVisitsPerMonth", punkty)


SQL_NAZWY_PLIKOW = f"""
    select b.uuid::text, b.bitstream_id, v.text_value from bitstream b
      left join lateral (
        select v.text_value from metadatavalue v
         where v.dspace_object_id = b.uuid
           and v.metadata_field_id = {id_pola("'dc.title'")}
         order by v.place limit 1) v on true
     where b.uuid::text = any(%(id)s) or b.bitstream_id::text = any(%(id)s)
"""


def pobrania(obj: Obiekt) -> Raport:
    q = f"type:{BITSTREAM} AND (owningItem:{obj.uuid} OR owningItem:{obj.legacy_id})"
    wyniki = _faseta(q, "id", 10)
    nazwy = {}
    for u, legacy, nazwa in wiersze(SQL_NAZWY_PLIKOW, {"id": [i for i, _n in wyniki]}):
        nazwy[u] = nazwy[str(legacy)] = nazwa
    return Raport("TotalDownloads", [Punkt(i, nazwy.get(i) or i, n) for i, n in wyniki])


def _nazwa_kraju(kod):
    """Nazwa kraju w języku czytelnika (REST: Locale.getDefault() serwera)."""
    try:
        jezyk = Locale.parse(get_language() or settings.LANGUAGE_CODE, sep="-")
    except ValueError, UnknownLocaleError:
        jezyk = Locale("en")
    return jezyk.territories.get(kod.upper(), kod)


def kraje(obj: Obiekt) -> Raport:
    wyniki = _faseta(_zapytanie(obj), "countryCode", settings.DSPACE_STATYSTYKI_KRAJE)
    return Raport("TopCountries", [Punkt(k, _nazwa_kraju(k), n) for k, n in wyniki])


def miasta(obj: Obiekt) -> Raport:
    wyniki = _faseta(_zapytanie(obj), "city", settings.DSPACE_STATYSTYKI_MIASTA)
    return Raport("TopCities", [Punkt(m, m, n) for m, n in wyniki])


def najczesciej_ogladane() -> list[tuple[str, int]]:
    """(uuid rekordu, odsłony) dla strony /statistics (raport Site)."""
    return _faseta(f"type:{ITEM}", "id", settings.DSPACE_STATYSTYKI_REKORDY)


def raporty(obj: Obiekt) -> list[Raport]:
    """Raporty w kolejności strony Angulara (pobrania tylko dla rekordów)."""
    wynik = [wizyty(obj), wizyty_miesiecznie(obj)]
    if obj.typ == ITEM:
        wynik.append(pobrania(obj))
    return wynik + [kraje(obj), miasta(obj)]
