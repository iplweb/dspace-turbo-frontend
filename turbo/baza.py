"""Wspólne pomocniki do zapytań na bazie DSpace'a."""

from django.db import connection


def wiersze(sql, parametry=None, kursor=None):
    """Wykonuje zapytanie na podanym kursorze albo na połączeniu Django."""
    if kursor is not None:
        kursor.execute(sql, parametry)
        return kursor.fetchall()
    with connection.cursor() as k:
        k.execute(sql, parametry)
        return k.fetchall()


def wiersz(sql, parametry=None, kursor=None):
    wynik = wiersze(sql, parametry, kursor)
    return wynik[0] if wynik else None


# Identyfikator pola metadanych po nazwie "schemat.element[.kwalifikator]".
SQL_ID_POLA = """
    (select f.metadata_field_id
       from metadatafieldregistry f
       join metadataschemaregistry s using (metadata_schema_id)
      where s.short_id || '.' || f.element || coalesce('.' || f.qualifier, '')
            = {nazwa})
"""


def id_pola(nazwa_sql):
    """Podzapytanie zwracające metadata_field_id; ``nazwa_sql`` to literał SQL."""
    return SQL_ID_POLA.format(nazwa=nazwa_sql)
