"""Testy Turbo działają na prawdziwej bazie DSpace'a (lokalny stos dspace-iplweb).

- Zwykłe testy łączą się rolą ``dspace_turbo`` (tylko odczyt), jak aplikacja.
- Testy przypadków brzegowych potrzebują zapisu: łączą się jako właściciel bazy
  w transakcji, którą fixture zawsze wycofuje. DSN właściciela:
  ``TURBO_TEST_OWNER_DSN``; bez niego te testy są pomijane.
- Test parytetu pyta REST DSpace'a (``DSPACE_REST_URL``) jako anonim.
"""

import os
import time

import django
import httpx
import psycopg
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "turbo_site.settings")
django.setup()

from django.conf import settings

from turbo import magazyn


@pytest.fixture(autouse=True)
def _pusty_magazyn_stron():
    """Cache stron w procesie (bez TURBO_CACHE_URL) pusty na start każdego testu."""
    if isinstance(m := magazyn.magazyn(), magazyn.Lokalny):
        m.wyczysc()


@pytest.fixture
def kursor_wlasciciela():
    dsn = os.environ.get("TURBO_TEST_OWNER_DSN")
    if not dsn:
        pytest.skip("brak TURBO_TEST_OWNER_DSN (zapis do bazy w transakcji testu)")
    with psycopg.connect(dsn, autocommit=False) as polaczenie:
        try:
            with polaczenie.cursor() as kursor:
                yield kursor
        finally:
            polaczenie.rollback()


class KlientRest:
    """Anonimowy klient REST DSpace'a z ponawianiem po HTTP 429."""

    def __init__(self, baza):
        self.baza = baza
        self.http = httpx.Client(timeout=30)

    def get(self, sciezka):
        return self._zadanie("GET", sciezka)

    def head(self, sciezka):
        return self._zadanie("HEAD", sciezka)

    def _zadanie(self, metoda, sciezka):
        for proba in range(8):
            odpowiedz = self.http.request(metoda, f"{self.baza}/api/{sciezka}")
            if odpowiedz.status_code != 429:
                return odpowiedz
            time.sleep(float(odpowiedz.headers.get("Retry-After", 2**proba / 4)))
        raise RuntimeError(f"REST wciąż odpowiada 429: {sciezka}")


@pytest.fixture(scope="session")
def rest():
    klient = KlientRest(settings.DSPACE_REST_URL)
    try:
        klient.http.get(f"{settings.DSPACE_REST_URL}/api").raise_for_status()
    except httpx.HTTPError as blad:
        pytest.skip(f"REST DSpace'a niedostępny ({settings.DSPACE_REST_URL}): {blad}")
    yield klient
    klient.http.close()
