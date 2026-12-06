"""Funkcje szablonów wtyczki (FUNKCJE: nazwa → funkcja, docs/plugins.md)."""

import re

DOI = re.compile(r"10\.\d{4,9}/\S+")


def doi_rekordu(rekord):
    """Sam DOI (10.xxxx/...) z dc.identifier.doi, bez https://doi.org/."""
    if rekord is None:
        return None
    for wartosc in rekord.wartosci("dc.identifier.doi"):
        if m := DOI.search(wartosc):
            return m.group()
    return None


FUNKCJE = {"doi_rekordu": doi_rekordu}
