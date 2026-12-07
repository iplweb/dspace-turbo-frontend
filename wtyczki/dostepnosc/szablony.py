"""Funkcje szablonów wtyczki (FUNKCJE: nazwa → funkcja, docs/plugins.md)."""

from django.conf import settings

from wtyczki.dostepnosc.apps import atrybuty


def widzet():
    """Adres i atrybuty skryptu do wstawienia JSON-em (json_script)."""
    return {
        "src": settings.TURBO_DOSTEPNOSC_SKRYPT,
        "atrybuty": atrybuty(settings.TURBO_DOSTEPNOSC_ATRYBUTY),
    }


FUNKCJE = {"widzet": widzet}
