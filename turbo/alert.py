"""Komunikat systemowy (system-wide alert) jak pasek w Angularze.

Administrator ustawia go w panelu (Admin → System-wide alert): treść,
opcjonalne odliczanie do chwili (np. przerwy technicznej) i czy jest aktywny.
Turbo czyta aktywny komunikat z REST (``/api/system/systemwidealerts/search/
active``, ten sam co Angular; tabela ``systemwidealert`` nie jest w uprawnieniach
roli tylko do odczytu), najwyżej raz na 30 s, i pokazuje go pod nagłówkiem na
każdej stronie.

Cache stron: klucz zawiera wersję komunikatu (``klucz_cache``), a w czasie
odliczania także bieżącą minutę, żeby strona bez JavaScriptu nie pokazywała
nieaktualnego „za 5 minut”. Z JavaScriptem odliczanie biegnie samo.
"""

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
import nh3
from django.core.cache import cache

logger = logging.getLogger(__name__)

KLUCZ = "turbo:komunikat"
CZAS = 30
BRAK = "-"  # w cache: „nie ma aktywnego komunikatu”


@dataclass(frozen=True)
class Komunikat:
    id: int
    tresc: str  # HTML po nh3 (Angular wstawia go przez [innerHTML])
    odliczanie_do: datetime | None = None

    @property
    def wersja(self):
        surowy = f"{self.id}|{self.tresc}|{self.odliczanie_do}"
        return hashlib.blake2b(surowy.encode(), digest_size=6).hexdigest()

    def pozostalo(self, teraz=None):
        """(dni, godziny, minuty) do końca odliczania albo None, gdy minęło."""
        if self.odliczanie_do is None:
            return None
        sekundy = (self.odliczanie_do - (teraz or datetime.now(UTC))).total_seconds()
        minuty = int(sekundy // 60)
        if minuty <= 0:
            return None  # Angular chowa odliczanie, gdy zostało 0 dni, godzin i minut
        return minuty // (60 * 24), minuty // 60 % 24, minuty % 60

    @property
    def odliczanie_iso(self):
        return self.odliczanie_do.isoformat() if self.odliczanie_do else ""


def _data(tekst):
    if not tekst:
        return None
    try:
        data = datetime.fromisoformat(tekst)
    except ValueError:
        logger.warning("Komunikat: zła data odliczania %r", tekst)
        return None
    # Angular: zonedTimeToUtc(countdownTo, 'UTC') — data bez strefy to UTC.
    return data if data.tzinfo else data.replace(tzinfo=UTC)


def z_json(dane):
    """Pierwszy aktywny komunikat z odpowiedzi REST (jak Angular: page[0])."""
    for a in dane.get("_embedded", {}).get("systemwidealerts", []):
        if a.get("active") and (a.get("message") or "").strip():
            return Komunikat(
                int(a.get("alertId") or 0),
                nh3.clean(a["message"]),
                _data(a.get("countdownTo")),
            )
    return None


def _pobierz():
    from turbo.rest import klient

    try:
        odp = klient().get("/api/system/systemwidealerts/search/active")
        if odp.status_code != 200:
            logger.warning("Komunikat systemowy: REST odpowiada %s", odp.status_code)
            return None
        return z_json(odp.json())
    except (httpx.HTTPError, ValueError) as blad:
        logger.warning("Komunikat systemowy niedostępny: %s", blad)
        return None


def aktywny():
    """Aktywny komunikat albo None; REST najwyżej raz na 30 s."""
    zapisany = cache.get(KLUCZ)
    if zapisany is None:
        komunikat = _pobierz()
        cache.set(KLUCZ, komunikat or BRAK, CZAS)
        return komunikat
    return None if zapisany == BRAK else zapisany


def klucz_cache(teraz=None):
    """Część klucza cache stron: wersja komunikatu (+ minuta w czasie odliczania)."""
    komunikat = aktywny()
    if komunikat is None:
        return ""
    if komunikat.pozostalo(teraz) is not None:
        minuta = (teraz or datetime.now(UTC)).strftime("%Y%m%d%H%M")
        return f"{komunikat.wersja}:{minuta}"
    return komunikat.wersja
