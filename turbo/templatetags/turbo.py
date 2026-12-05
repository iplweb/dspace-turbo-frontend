"""Etykiety z tymi samymi kluczami i18n co dspace-angular (turbo/angular_labels.py)."""

from django import template

from turbo.angular_labels import LABELS
from turbo.uklad import typ_encji

register = template.Library()


def angular(klucz, domyslna):
    """Tekst klucza i18n Angulara albo ``domyslna``, gdy go nie znamy."""
    tekst = LABELS.get(klucz)
    return str(tekst) if tekst is not None else domyslna


@register.filter
def etykieta_fasety(nazwa):
    """Nagłówek fasety: search.filters.filter.<nazwa>.head."""
    return angular(f"search.filters.filter.{nazwa}.head", nazwa)


@register.filter
def etykieta_filtra(nazwa):
    """Zastosowany filtr: search.filters.applied.f.<nazwa>."""
    return angular(f"search.filters.applied.f.{nazwa}", etykieta_fasety(nazwa))


@register.filter
def wartosc_fasety(wartosc, nazwa):
    """Wartość fasety: search.filters.<nazwa>.<wartość>, inaczej bez zmian."""
    return angular(f"search.filters.{nazwa}.{wartosc}", wartosc)


@register.filter
def etykieta_sortowania(pole, kierunek):
    """sorting.<pole>.<ASC|DESC>."""
    return angular(f"sorting.{pole}.{kierunek.upper()}", f"{pole} {kierunek}")


@register.filter
def etykieta_indeksu(nazwa):
    """Indeks przeglądania: browse.metadata.<id>."""
    return angular(f"browse.metadata.{nazwa}", nazwa)


@register.filter
def typ(nazwa):
    """Typ encji na etykiecie przy rekordzie."""
    return typ_encji(nazwa)
