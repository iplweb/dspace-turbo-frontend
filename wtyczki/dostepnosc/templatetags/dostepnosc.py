from django import template
from django.conf import settings

from wtyczki.dostepnosc.apps import atrybuty

register = template.Library()


@register.simple_tag
def widzet():
    """Adres i atrybuty skryptu do wstawienia JSON-em (json_script)."""
    return {
        "src": settings.TURBO_DOSTEPNOSC_SKRYPT,
        "atrybuty": atrybuty(settings.TURBO_DOSTEPNOSC_ATRYBUTY),
    }
