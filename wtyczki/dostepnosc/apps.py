import json
import re

from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

DOZWOLONE = re.compile(r"^(data-[a-z0-9_.-]+|id|integrity|crossorigin|referrerpolicy)$")


def atrybuty(tekst: str) -> dict[str, str]:
    """TURBO_DOSTEPNOSC_ATRYBUTY → słownik; zły wpis to błąd przy starcie."""
    try:
        dane = json.loads(tekst or "{}")
    except json.JSONDecodeError as blad:
        raise ImproperlyConfigured(
            f"dostepnosc: TURBO_DOSTEPNOSC_ATRYBUTY to nie JSON ({blad})"
        ) from blad
    if not isinstance(dane, dict):
        raise ImproperlyConfigured(
            'dostepnosc: TURBO_DOSTEPNOSC_ATRYBUTY to obiekt JSON, np. {"data-account": "abc"}'
        )
    for k, v in dane.items():
        if not DOZWOLONE.match(k) or not isinstance(v, str):
            raise ImproperlyConfigured(
                f"dostepnosc: atrybut {k!r}: dozwolone data-*, id, integrity, "
                "crossorigin, referrerpolicy, z wartością tekstową"
            )
    return dane


class DostepnoscConfig(AppConfig):
    name = "wtyczki.dostepnosc"
    label = "dostepnosc"
    verbose_name = "Widżet dostępności"

    def ready(self):
        s = settings
        if not re.fullmatch(r"https://[^\s\"'<>]+", s.TURBO_DOSTEPNOSC_SKRYPT):
            raise ImproperlyConfigured(
                "dostepnosc: ustaw TURBO_DOSTEPNOSC_SKRYPT na adres https:// "
                "skryptu dostawcy widżetu"
            )
        atrybuty(s.TURBO_DOSTEPNOSC_ATRYBUTY)
        wlaczone = {w.nazwa for w in s.TURBO_WTYCZKI}
        if not s.TURBO_DOSTEPNOSC_BEZ_ZGODY and "zgoda_cookies" not in wlaczone:
            raise ImproperlyConfigured(
                "dostepnosc: skrypt pochodzi z serwera dostawcy; włącz też "
                "wtyczkę zgoda_cookies albo ustaw TURBO_DOSTEPNOSC_BEZ_ZGODY=1"
            )
