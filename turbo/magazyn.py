"""Magazyn stron z cache: same bajty, bez pickle.

``django.core.cache`` pickluje każdą wartość (poza int), więc strony idą
obok niego: wprost do Redisa (redis-py, bez dekodowania), memcached
(pymemcache, bez serde) albo — bez ``TURBO_CACHE_URL``, tylko dev i testy —
do słownika w procesie. Format wartości: ``turbo.cache``.

Niedostępny Redis/memcached to nie błąd strony: odczyt daje brak (strona
renderuje się od nowa), zapis się pomija; oba z ostrzeżeniem w logu.
"""

import logging
import threading
import time
from collections import OrderedDict
from functools import lru_cache
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache.backends.memcached import PyMemcacheCache

logger = logging.getLogger(__name__)

# Limit wpisu memcached to 1 MiB razem z kluczem i narzutem; większej
# wartości nie zapisujemy w żadnym magazynie (strona i tak by się nie zmieściła).
MAKS_WPISU = 1_000_000


class Lokalny:
    """Słownik w procesie, LRU z limitem wpisów i bajtów (każdy worker osobno)."""

    def __init__(self, maks_wpisow=5000, maks_bajtow=256 * 1024 * 1024):
        self.maks_wpisow = maks_wpisow
        self.maks_bajtow = maks_bajtow
        self._wpisy = OrderedDict()  # klucz -> (wygasa, wartosc)
        self._bajty = 0
        self._blokada = threading.Lock()

    def pobierz(self, klucz):
        with self._blokada:
            wpis = self._wpisy.get(klucz)
            if wpis is None:
                return None
            if wpis[0] < time.monotonic():
                self._usun(klucz)
                return None
            self._wpisy.move_to_end(klucz)
            return wpis[1]

    def zapisz(self, klucz, wartosc, ttl):
        with self._blokada:
            if klucz in self._wpisy:
                self._usun(klucz)
            self._wpisy[klucz] = (time.monotonic() + ttl, wartosc)
            self._bajty += len(wartosc)
            while self._wpisy and (
                len(self._wpisy) > self.maks_wpisow or self._bajty > self.maks_bajtow
            ):
                self._usun(next(iter(self._wpisy)))

    def wyczysc(self):
        with self._blokada:
            self._wpisy.clear()
            self._bajty = 0

    def _usun(self, klucz):
        self._bajty -= len(self._wpisy.pop(klucz)[1])


class Redis:
    def __init__(self, url):
        import redis

        self._bledy = (redis.RedisError, OSError)
        # Bez decode_responses: wartości to bajty; krótkie limity czasu, żeby
        # zawieszony Redis nie wstrzymał stron dłużej niż ich wyrenderowanie.
        self.klient = redis.Redis.from_url(
            url, socket_timeout=0.5, socket_connect_timeout=0.5
        )

    def pobierz(self, klucz):
        try:
            return self.klient.get(klucz)
        except self._bledy as blad:
            logger.warning("Redis: odczyt %s nieudany: %s", klucz, blad)
            return None

    def zapisz(self, klucz, wartosc, ttl):
        try:
            self.klient.set(klucz, wartosc, ex=ttl)
        except self._bledy as blad:
            logger.warning("Redis: zapis %s nieudany: %s", klucz, blad)


class Memcached:
    def __init__(self, serwery):
        from pymemcache import MemcacheError
        from pymemcache.client.hash import HashClient

        self._bledy = (MemcacheError, OSError)
        # Pula połączeń: klient pymemcache nie jest bezpieczny dla wątków
        # (workery gthread). Bez serde: get/set przyjmują i zwracają bajty.
        self.klient = HashClient(
            serwery,
            use_pooling=True,
            connect_timeout=0.5,
            timeout=0.5,
            no_delay=True,
            default_noreply=False,
        )

    def pobierz(self, klucz):
        try:
            return self.klient.get(klucz)
        except self._bledy as blad:
            logger.warning("memcached: odczyt %s nieudany: %s", klucz, blad)
            return None

    def zapisz(self, klucz, wartosc, ttl):
        try:
            self.klient.set(klucz, wartosc, expire=ttl)
        except self._bledy as blad:
            logger.warning("memcached: zapis %s nieudany: %s", klucz, blad)


def serwery_memcached(url):
    """``memcached://host:port[,host:port]`` → lista ``host:port``."""
    czesci = urlsplit(url)
    return [s.strip() for s in czesci.netloc.split(",") if s.strip()]


@lru_cache(maxsize=4)
def _dla(url):
    if not url:
        return Lokalny()
    schemat = urlsplit(url).scheme
    if schemat in ("redis", "rediss", "unix"):
        return Redis(url)
    if schemat == "memcached":
        return Memcached(serwery_memcached(url))
    raise ValueError(f"TURBO_CACHE_URL: nieznany schemat {schemat!r}")


def magazyn():
    """Magazyn według ``TURBO_CACHE_URL``, jeden na proces i adres."""
    return _dla(settings.TURBO_CACHE_URL)


def pobierz(klucz):
    return magazyn().pobierz(klucz)


def zapisz(klucz, wartosc, ttl):
    if len(wartosc) > MAKS_WPISU:
        logger.info("Strona %s: %d B, za duża do cache", klucz, len(wartosc))
        return
    magazyn().zapisz(klucz, wartosc, ttl)


class PyMemcacheTrwaly(PyMemcacheCache):
    """Cache Django na memcached z połączeniami trwałymi między żądaniami.

    ``BaseMemcachedCache.close`` (sygnał request_finished) rozłącza wszystko
    po każdym żądaniu: przy 4000 req/s to tysiące nowych połączeń TCP na
    sekundę, gniazda w TIME_WAIT i przepustowość spadająca o połowę
    (bench/README.md). pymemcache sam łączy się ponownie po zerwaniu.
    """

    def close(self, **kwargs):
        return  # połączenia zostają otwarte (patrz wyżej)
