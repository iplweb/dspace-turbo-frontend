import re

from django import template

register = template.Library()

DOI = re.compile(r"10\.\d{4,9}/\S+")


@register.simple_tag
def doi_rekordu(rekord):
    """Sam DOI (10.xxxx/...) z dc.identifier.doi, bez https://doi.org/."""
    if rekord is None:
        return None
    for wartosc in rekord.wartosci("dc.identifier.doi"):
        if m := DOI.search(wartosc):
            return m.group()
    return None
