from django import template
from django.conf import settings

register = template.Library()


@register.simple_tag
def pdfy_do_podgladu(rekord):
    """Pliki PDF, które anonim może pobrać (Plik.publiczny z turbo.widocznosc),
    nie większe niż TURBO_PODGLAD_PDF_MAKS_MB."""
    if rekord is None:
        return []
    maks = settings.TURBO_PODGLAD_PDF_MAKS_MB * 1024 * 1024
    return [
        p
        for p in rekord.pliki_glowne
        if p.publiczny
        and (p.mimetype or "").lower() == "application/pdf"
        and (not maks or p.rozmiar <= maks)
    ]
