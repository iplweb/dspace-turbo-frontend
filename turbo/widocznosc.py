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

from django.db import connection

READ = 0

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
        "and (r.start_date is null or r.start_date <= current_date)"
        if z_dzisiaj
        else ""
    )
    return f"""
        exists (
            select 1 from resourcepolicy r
             where r.dspace_object = {kolumna_obiektu}
               and r.action_id = {READ}
               and r.epersongroup_id in ({GRUPY_ANONIMA})
               {data_poczatku}
               and (r.end_date is null or r.end_date >= current_date)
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


SQL_STAN_REKORDOW = f"""
    select i.uuid,
           case
             when i.withdrawn then '{StanRekordu.WYCOFANY}'
             when not i.in_archive then '{StanRekordu.BRAK}'
             when {_polityka_read("i.uuid")} then '{StanRekordu.PUBLICZNY}'
             else '{StanRekordu.ZASTRZEZONY}'
           end
      from item i
"""

SQL_STAN_PLIKOW = f"""
    select b.uuid,
           case
             when b.deleted then '{StanPliku.BRAK}'
             when {_polityka_read("b.uuid")} then '{StanPliku.PUBLICZNY}'
             when {_polityka_read("b.uuid", z_dzisiaj=False)}
               then '{StanPliku.EMBARGO}'
             else '{StanPliku.ZASTRZEZONY}'
           end,
           (select min(r.start_date) from resourcepolicy r
             where r.dspace_object = b.uuid
               and r.action_id = {READ}
               and r.epersongroup_id in ({GRUPY_ANONIMA})
               and r.start_date > current_date)
      from bitstream b
"""

# Zbiory i kolekcje: jedna funkcja, bo reguła jest ta sama (READ dla anonima).
SQL_STAN_KONTENEROW = f"""
    select o.uuid,
           case when {_polityka_read("o.uuid")} then true else false end
      from (select uuid from community union all select uuid from collection) o
"""


def _wiersze(sql, parametry=None, kursor=None):
    """Wykonuje zapytanie na podanym kursorze albo na połączeniu Django."""
    if kursor is not None:
        kursor.execute(sql, parametry)
        return kursor.fetchall()
    with connection.cursor() as k:
        k.execute(sql, parametry)
        return k.fetchall()


def stan_rekordu(uuid, kursor=None) -> StanRekordu:
    wiersze = _wiersze(
        SQL_STAN_REKORDOW + " where i.uuid = %(uuid)s", {"uuid": str(uuid)}, kursor
    )
    return StanRekordu(wiersze[0][1]) if wiersze else StanRekordu.BRAK


def stany_rekordow(kursor=None) -> dict[str, StanRekordu]:
    return {
        str(u): StanRekordu(s) for u, s in _wiersze(SQL_STAN_REKORDOW, None, kursor)
    }


def _widocznosc(stan, dostepny_od):
    stan = StanPliku(stan)
    return WidocznoscPliku(stan, dostepny_od if stan == StanPliku.EMBARGO else None)


def widocznosc_pliku(uuid, kursor=None) -> WidocznoscPliku:
    wiersze = _wiersze(
        SQL_STAN_PLIKOW + " where b.uuid = %(uuid)s", {"uuid": str(uuid)}, kursor
    )
    if not wiersze:
        return WidocznoscPliku(StanPliku.BRAK)
    return _widocznosc(*wiersze[0][1:])


def widocznosc_plikow(kursor=None) -> dict[str, WidocznoscPliku]:
    return {
        str(u): _widocznosc(s, od)
        for u, s, od in _wiersze(SQL_STAN_PLIKOW, None, kursor)
    }


def kontener_publiczny(uuid, kursor=None) -> bool:
    """Zbiór albo kolekcja istnieje i anonim może je czytać."""
    wiersze = _wiersze(
        f"select * from ({SQL_STAN_KONTENEROW}) x where x.uuid = %(uuid)s",
        {"uuid": str(uuid)},
        kursor,
    )
    return bool(wiersze and wiersze[0][1])


def kontenery_publiczne(kursor=None) -> dict[str, bool]:
    return {str(u): bool(p) for u, p in _wiersze(SQL_STAN_KONTENEROW, None, kursor)}
