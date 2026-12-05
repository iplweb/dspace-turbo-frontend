from django import template

from turbo.uklad import TYPY_PO_POLSKU

register = template.Library()

ETYKIETY = {
    # fasety i filtry
    "author": "Autor",
    "subject": "Temat",
    "dateIssued": "Data wydania",
    "has_content_in_original_bundle": "Ma pliki",
    "entityType": "Typ",
    "access_status": "Dostęp",
    "title": "Tytuł",
    # indeksy przeglądania
    "dateissued": "Data wydania",
    "srsc": "Kategoria tematyczna",
    # sortowania
    "score": "Trafność",
    "dc.title": "Tytuł",
    "dc.date.issued": "Data wydania",
    "dc.date.accessioned": "Data dodania",
}


@register.filter
def etykieta(nazwa):
    """Polska nazwa fasety, indeksu albo sortowania (nieznane bez zmian)."""
    return ETYKIETY.get(nazwa, nazwa)


@register.filter
def typ_pl(typ):
    return TYPY_PO_POLSKU.get(typ, typ) if typ else ""
