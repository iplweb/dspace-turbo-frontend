"""Metadane obiektu DSpace'a widoczne dla anonima.

Odtwarza to, co REST DSpace'a 10 zwraca anonimowi dla obiektu, w tej samej
kolejności kroków co ``ItemConverter`` → ``MetadataSecurityServiceImpl``
→ ``MetadataConverter``:

1. Filtr języka, tylko dla rekordów (``getPermissionAndLangFilteredMetadataFields``
   → ``DSpaceObjectServiceImpl.getFilteredMetadataValuesByLanguage``), osobno
   dla każdego pola — patrz ``filtruj_jezyk``.
2. Filtry bezpieczeństwa:
- pola ukryte konfiguracją ``metadata.hide.*`` (settings.DSPACE_UKRYTE_POLA)
  znikają w całości;
- dla rekordów (Item) wartość z ``security_level`` 1 (grupa Trusted) albo 2
  (administrator i właściciel) jest niewidoczna. ``NULL`` i 0 są publiczne.
  Dla zbiorów i kolekcji DSpace ``security_level`` ignoruje.

3. Jedna wartość na (pole, place): REST DSpace'a (``MetadataConverter``) wkłada
wartości do ``TreeSet`` porównywanego po ``place``, więc przy zdublowanym
``place`` (zdarza się w danych, np. demo) pokazuje tylko jedną — którą, zależy
od kolejności wierszy z bazy. Turbo bierze deterministycznie tę o najniższym
``metadata_value_id``.

Metadane wirtualne (encje, ``authority`` = ``virtual::<id>``) nie leżą w bazie;
składa je osobny moduł w fazie 1.
"""

from dataclasses import dataclass

from django.conf import settings

from turbo.baza import wiersze


@dataclass(frozen=True)
class Wartosc:
    wartosc: str
    jezyk: str | None
    authority: str | None
    confidence: int
    place: int
    poziom_bezpieczenstwa: int | None = None


SQL_METADANE = """
    select s.short_id, f.element, f.qualifier,
           v.text_value, v.text_lang, v.authority, v.confidence, v.place,
           v.security_level
      from metadatavalue v
      join metadatafieldregistry f on f.metadata_field_id = v.metadata_field_id
      join metadataschemaregistry s on s.metadata_schema_id = f.metadata_schema_id
     where v.dspace_object_id = %(uuid)s
     order by s.short_id, f.element, f.qualifier nulls first, v.place,
              v.metadata_value_id
"""


def nazwa_pola(schemat, element, kwalifikator):
    return ".".join(x for x in (schemat, element, kwalifikator) if x)


def jezyk_dspace(jezyk=None):
    """Język, jakiego DSpace użyłby dla czytelnika (``I18nUtil.getSupportedLocale``).

    Obsługiwany język czytelnika (także po obcięciu ``pl_PL`` → ``pl``), inaczej
    ``default.locale``.
    """
    obslugiwane = settings.DSPACE_JEZYKI
    for kandydat in (jezyk, (jezyk or "").split("_")[0]):
        if kandydat and kandydat in obslugiwane:
            return kandydat
    return settings.DSPACE_JEZYK_DOMYSLNY


def filtruj_jezyk(wartosci, jezyk, obslugiwane):
    """Wartości jednego pola po filtrze języka DSpace'a 10.

    Kopia ``DSpaceObjectServiceImpl.filterMetadataValuesByLanguage``:
    pierwszy niepusty wynik z kolejnych prób, a gdy wszystkie puste — wszystko.
    Skutek: wartości bez języka znikają, jeśli pole ma choć jedną wartość
    w pasującym języku.
    """

    def z_jezykiem(kod):
        return [w for w in wartosci if w.jezyk is not None and w.jezyk == kod]

    proby = []
    if jezyk in obslugiwane:
        proby.append(jezyk)
    if jezyk.split("_")[0] in obslugiwane:
        proby.append(jezyk.split("_")[0])
    proby.extend(obslugiwane)
    proby.append(jezyk)
    for kod in proby:
        if trafione := z_jezykiem(kod):
            return trafione
    return wartosci


def metadane_obiektu(
    uuid, *, rekord=True, jezyk=None, kursor=None
) -> dict[str, list[Wartosc]]:
    """Słownik ``schemat.element[.kwalifikator]`` → wartości w kolejności place.

    ``jezyk``: język interfejsu czytelnika (dla rekordów wpływa na wynik).
    """
    return przefiltruj(
        wiersze(SQL_METADANE, {"uuid": str(uuid)}, kursor), rekord=rekord, jezyk=jezyk
    )


def przefiltruj(wiersze_metadanych, *, rekord, jezyk=None):
    """Wiersze jak z ``SQL_METADANE`` (bez uuid) → metadane widoczne dla anonima."""
    pola: dict[str, list[Wartosc]] = {}
    for (
        schemat,
        element,
        kwal,
        tekst,
        jez,
        auth,
        conf,
        place,
        poziom,
    ) in wiersze_metadanych:
        pola.setdefault(nazwa_pola(schemat, element, kwal), []).append(
            Wartosc(tekst, jez, auth, conf if conf is not None else -1, place, poziom)
        )

    ukryte = set(settings.DSPACE_UKRYTE_POLA)
    jezyk = jezyk_dspace(jezyk)
    wynik: dict[str, list[Wartosc]] = {}
    for pole, wartosci in pola.items():
        if pole in ukryte:
            continue
        if rekord:
            wartosci = filtruj_jezyk(wartosci, jezyk, settings.DSPACE_JEZYKI)
            # security_level: NULL i 0 publiczne; 1 i 2 nie dla anonima.
            wartosci = [w for w in wartosci if not w.poziom_bezpieczenstwa]
        jedna_na_place = []
        for w in wartosci:
            if jedna_na_place and jedna_na_place[-1].place == w.place:
                continue  # zdublowany place: jak REST, jedna wartość
            jedna_na_place.append(w)
        if jedna_na_place:
            wynik[pole] = jedna_na_place
    return wynik
