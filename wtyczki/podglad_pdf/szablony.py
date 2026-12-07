"""Funkcje szablonów wtyczki (FUNKCJE: nazwa → funkcja, docs/plugins.md)."""

from django.conf import settings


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


FUNKCJE = {"pdfy_do_podgladu": pdfy_do_podgladu}
