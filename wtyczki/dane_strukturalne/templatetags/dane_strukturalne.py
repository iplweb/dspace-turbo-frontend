from django import template

from wtyczki.dane_strukturalne.jsonld import json_ld as _json_ld
from wtyczki.dane_strukturalne.jsonld import skrypt

register = template.Library()


@register.simple_tag(takes_context=True)
def json_ld(context, rekord):
    """<script type="application/ld+json"> rekordu; "" poza stroną rekordu."""
    request = context.get("request")
    if request is None or request.path != getattr(rekord, "sciezka", None):
        return ""  # wersja /full, strona rekordu wycofanego, inne widoki
    dane = _json_ld(rekord, request.build_absolute_uri)
    return skrypt(dane) if dane else ""
