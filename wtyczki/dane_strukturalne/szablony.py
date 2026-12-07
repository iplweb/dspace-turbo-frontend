"""Funkcje szablonów wtyczki (FUNKCJE: nazwa → funkcja, docs/plugins.md)."""

from jinja2 import pass_context

from wtyczki.dane_strukturalne.jsonld import json_ld as _json_ld
from wtyczki.dane_strukturalne.jsonld import skrypt


@pass_context
def json_ld(context, rekord):
    """<script type="application/ld+json"> rekordu; "" poza stroną rekordu."""
    request = context.get("request")
    if request is None or request.path != getattr(rekord, "sciezka", None):
        return ""  # wersja /full, strona rekordu wycofanego, inne widoki
    dane = _json_ld(rekord, request.build_absolute_uri)
    return skrypt(dane) if dane else ""


FUNKCJE = {"json_ld": json_ld}
