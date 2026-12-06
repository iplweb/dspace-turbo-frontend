"""Widoczność obiektów DSpace'a dla czytelnika anonimowego.

Turbo czyta bazę z pominięciem warstwy autoryzacji DSpace'a, więc odtwarza
tu jej decyzje. To jedyne miejsce, które decyduje o dostępie: widoki,
wyszukiwarka i pliki pytają ten moduł, nigdy nie składają warunków same.

Odpowiedniki w DSpace 10:
- READ = ``Constants.READ`` (0). Wycofanie rekordu zamienia jego polityki READ
  na WITHDRAWN_READ (12), więc wycofany rekord nie ma READ dla anonima.
- Grupy anonima: Anonymous oraz każda grupa, której Anonymous jest podgrupą
  (``group2groupcache``). Grupy specjalne z IPAuthentication pomijamy
  świadomie: Turbo pokazuje tylko to, co publiczne dla wszystkich.

Każda funkcja przyjmuje opcjonalny kursor DB-API, żeby testy mogły ją
wywołać w transakcji wycofywanej na końcu.
"""

import datetime
import enum
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.conf import settings

from turbo.baza import wiersze

READ = 0

# Dzisiejsza data jak w DSpace: ResourcePolicyServiceImpl.isDateValid porównuje
# daty polityk z LocalDate.now() w strefie backendu (TZ kontenera), nie z datą
# bazy w UTC. TIME_ZONE Turbo musi być tą samą strefą (TURBO_TIME_ZONE).
# ZoneInfo odrzuca nieznaną nazwę, więc literał w SQL jest bezpieczny.
DZIS = f"(now() at time zone '{ZoneInfo(settings.TIME_ZONE).key}')::date"

GRUPY_ANONIMA = """
    select g.uuid from epersongroup g where g.name = 'Anonymous'
    union
    select c.parent_id
      from group2groupcache c
      join epersongroup g on g.uuid = c.child_id
     where g.name = 'Anonymous'
"""


def _polityka_read(kolumna_obiektu, *, z_dzisiaj=True):
    """Warunek SQL: obiekt ma politykę READ dla grupy anonima.

    Z ``z_dzisiaj=False`` pomija datę początku (do wykrywania embarga).
    """
    data_poczatku = (
        f"and (r.start_date is null or r.start_date <= {DZIS})" if z_dzisiaj else ""
    )
    return f"""
        exists (
            select 1 from resourcepolicy r
             where r.dspace_object = {kolumna_obiektu}
               and r.action_id = {READ}
               and r.epersongroup_id in ({GRUPY_ANONIMA})
               {data_poczatku}
               and (r.end_date is null or r.end_date >= {DZIS})
        )
    """


class StanRekordu(enum.StrEnum):
    PUBLICZNY = "publiczny"
    # Strona „rekord wycofany” (410), bez metadanych.
    WYCOFANY = "wycofany"
    # Rekord istnieje, ale anonim nie ma READ: odsyłamy do panelu (logowanie).
    ZASTRZEZONY = "zastrzezony"
    # Nie ma takiego rekordu albo jest w trakcie deponowania (404).
    BRAK = "brak"


class StanPliku(enum.StrEnum):
    PUBLICZNY = "publiczny"
    EMBARGO = "embargo"
    ZASTRZEZONY = "zastrzezony"
    BRAK = "brak"


@dataclass(frozen=True)
class WidocznoscPliku:
    stan: StanPliku
    # Najwcześniejsza data, od której plik będzie publiczny (tylko EMBARGO).
    dostepny_od: datetime.date | None = None


def stan_rekordu_sql(i):
    """Wyrażenie SQL ze stanem rekordu; ``i`` to alias tabeli ``item``.

    Do wklejania w zapytania stron (rekord, powiązane rekordy), żeby nie liczyć
    widoczności osobnym zapytaniem.
    """
    return f"""
        case
          when {i}.withdrawn then '{StanRekordu.WYCOFANY}'
          when not {i}.in_archive then '{StanRekordu.BRAK}'
          when {_polityka_read(f"{i}.uuid")} then '{StanRekordu.PUBLICZNY}'
          else '{StanRekordu.ZASTRZEZONY}'
        end
    """


def stan_pliku_sql(b):
    """Wyrażenie SQL ze stanem pliku; ``b`` to alias tabeli ``bitstream``.

    Plik w pakiecie (bundle) bez READ dla anonima nie istnieje: REST nie
    pokazuje anonimowi takiego pakietu ani jego plików (np. ORIGINAL bez READ,
    THUMBNAIL z READ). Pobranie takiego pliku też jest zablokowane, choć REST
    sprawdza przy pobraniu tylko politykę pliku: Turbo nie wydaje plików,
    których anonim nie zobaczy na liście (docs/specification.md, rozdz. 5).
    Pliki spoza pakietów (logo zbioru) ta reguła nie dotyczy.
    """
    return f"""
        case
          when {b}.deleted then '{StanPliku.BRAK}'
          when exists (select 1 from bundle2bitstream bb
                        where bb.bitstream_id = {b}.uuid)
           and not exists (select 1 from bundle2bitstream bb
                            where bb.bitstream_id = {b}.uuid
                              and {_polityka_read("bb.bundle_id")})
            then '{StanPliku.BRAK}'
          when {_polityka_read(f"{b}.uuid")} then '{StanPliku.PUBLICZNY}'
          when {_polityka_read(f"{b}.uuid", z_dzisiaj=False)}
            then '{StanPliku.EMBARGO}'
          else '{StanPliku.ZASTRZEZONY}'
        end
    """


def metadane_pliku_sql(b):
    """Warunek SQL: anonim widzi metadane pliku rekordu, który sam może czytać.

    ``BitstreamMetadataReadPermissionEvaluatorPlugin
    .metadataReadPermissionOnBitstream`` DSpace'a 10 (zestawy linków
    Signpostingu): plik usunięty, READ na pliku albo — przy READ na rekordzie —
    READ na pierwszym pakiecie pliku. Plik pod embargiem w publicznym pakiecie
    przechodzi. Gdy plik leży w kilku pakietach, wymaga READ na każdym
    (DSpace bierze „pierwszy”, którego kolejności baza nie wyznacza) — ale
    widoki Signpostingu takie rekordy i tak oddają REST-owi
    (``signposting.plik_w_kilku_pakietach``), więc odpowiedź jest z DSpace'a.
    Wywołujący odpowiada za READ na rekordzie (StanRekordu.PUBLICZNY).
    """
    return f"""
        ({b}.deleted
         or {_polityka_read(f"{b}.uuid")}
         or (exists (select 1 from bundle2bitstream bb
                      where bb.bitstream_id = {b}.uuid)
             and not exists (select 1 from bundle2bitstream bb
                              where bb.bitstream_id = {b}.uuid
                                and not {_polityka_read("bb.bundle_id")})))
    """


def embargo_pliku_sql(b):
    """Wyrażenie SQL: najwcześniejsza przyszła data READ dla anonima."""
    return f"""
        (select min(r.start_date) from resourcepolicy r
          where r.dspace_object = {b}.uuid
            and r.action_id = {READ}
            and r.epersongroup_id in ({GRUPY_ANONIMA})
            and r.start_date > {DZIS})
    """


SQL_STAN_REKORDOW = f"select i.uuid, {stan_rekordu_sql('i')} from item i"

SQL_STAN_PLIKOW = f"""
    select b.uuid, {stan_pliku_sql("b")}, {embargo_pliku_sql("b")} from bitstream b
"""

# Zbiory i kolekcje: jedna funkcja, bo reguła jest ta sama (READ dla anonima).
SQL_STAN_KONTENEROW = f"""
    select o.uuid,
           case when {_polityka_read("o.uuid")} then true else false end
      from (select uuid from community union all select uuid from collection) o
"""


def stan_rekordu(uuid, kursor=None) -> StanRekordu:
    wynik = wiersze(
        SQL_STAN_REKORDOW + " where i.uuid = %(uuid)s", {"uuid": str(uuid)}, kursor
    )
    return StanRekordu(wynik[0][1]) if wynik else StanRekordu.BRAK


def stany_rekordow(kursor=None) -> dict[str, StanRekordu]:
    return {str(u): StanRekordu(s) for u, s in wiersze(SQL_STAN_REKORDOW, None, kursor)}


def widocznosc_z_wiersza(stan, dostepny_od) -> WidocznoscPliku:
    stan = StanPliku(stan)
    return WidocznoscPliku(stan, dostepny_od if stan == StanPliku.EMBARGO else None)


def widocznosc_pliku(uuid, kursor=None) -> WidocznoscPliku:
    wynik = wiersze(
        SQL_STAN_PLIKOW + " where b.uuid = %(uuid)s", {"uuid": str(uuid)}, kursor
    )
    if not wynik:
        return WidocznoscPliku(StanPliku.BRAK)
    return widocznosc_z_wiersza(*wynik[0][1:])


def widocznosc_plikow(kursor=None) -> dict[str, WidocznoscPliku]:
    return {
        str(u): widocznosc_z_wiersza(s, od)
        for u, s, od in wiersze(SQL_STAN_PLIKOW, None, kursor)
    }


def kontener_publiczny(uuid, kursor=None) -> bool:
    """Zbiór albo kolekcja istnieje i anonim może je czytać."""
    wynik = wiersze(
        f"select * from ({SQL_STAN_KONTENEROW}) x where x.uuid = %(uuid)s",
        {"uuid": str(uuid)},
        kursor,
    )
    return bool(wynik and wynik[0][1])


def kontenery_publiczne(kursor=None) -> dict[str, bool]:
    return {str(u): bool(p) for u, p in wiersze(SQL_STAN_KONTENEROW, None, kursor)}
