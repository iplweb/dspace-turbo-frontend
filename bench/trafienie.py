"""Czas trafienia w cache stron w jednym procesie, bez serwera HTTP.

Woła aplikację WSGI wprost (``get_wsgi_application``), więc mierzy całą
ścieżkę Django: middleware, odcisk z bazy, odczyt z cache, kompresję.

    TURBO_CACHE_URL=redis://127.0.0.1:6379/0 TURBO_STATYSTYKI=0 \\
        uv run --env-file .env python bench/trafienie.py /items/<uuid> -n 2000

``--rozbicie`` mierzy dodatkowo, ile z tego zajmują poszczególne kroki
(odcisk SQL, odczyty z cache, GZipMiddleware); pomiar kroków sam trochę
kosztuje, więc czasy całości podaje się z przebiegu bez rozbicia.
"""

import argparse
import io
import os
import statistics
import sys
import time
from collections import defaultdict

# Kod aplikacji z bieżącego katalogu: ten sam skrypt mierzy też starą wersję.
sys.path.insert(0, os.getcwd())
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "turbo_site.settings")

import django

django.setup()

from django.core.wsgi import get_wsgi_application

KROKI = defaultdict(float)


def mierz(obiekt, nazwa, etykieta):
    """Podmienia obiekt.nazwa na wersję, która sumuje czas w KROKI[etykieta]."""
    oryginal = getattr(obiekt, nazwa)

    def opakowanie(*args, **kwargs):
        start = time.perf_counter()
        try:
            return oryginal(*args, **kwargs)
        finally:
            KROKI[etykieta(*args) if callable(etykieta) else etykieta] += (
                time.perf_counter() - start
            )

    setattr(obiekt, nazwa, opakowanie)


def wlacz_rozbicie():
    from django.core.cache import caches
    from django.middleware.gzip import GZipMiddleware

    from turbo import views

    mierz(views, "odcisk_rekordu", "odcisk SQL")
    mierz(GZipMiddleware, "process_response", "GZipMiddleware")
    backend = caches["default"]
    mierz(
        backend,
        "get",
        lambda klucz, *a: "django cache.get " + ":".join(klucz.split(":")[:2]),
    )
    try:
        from django.core.cache.backends.redis import RedisSerializer
    except ImportError:  # starsze Django bez RedisCache
        RedisSerializer = None
    if RedisSerializer is not None:
        mierz(RedisSerializer, "loads", "  w tym unpickle")
    try:
        from turbo import magazyn
    except ImportError:  # stary kod: bez własnego magazynu stron
        return
    mierz(magazyn, "pobierz", "magazyn.pobierz (strona)")


def zadanie(aplikacja, sciezka, kodowanie, metoda="GET"):
    environ = {
        "REQUEST_METHOD": metoda,
        "PATH_INFO": sciezka,
        "QUERY_STRING": "",
        "SERVER_NAME": "localhost",
        "SERVER_PORT": "80",
        "SERVER_PROTOCOL": "HTTP/1.1",
        "REMOTE_ADDR": "127.0.0.1",
        "HTTP_HOST": "localhost",
        "HTTP_ACCEPT_ENCODING": kodowanie,
        "HTTP_ACCEPT_LANGUAGE": "en",
        "wsgi.input": io.BytesIO(),
        "wsgi.errors": sys.stderr,
        "wsgi.url_scheme": "http",
        "wsgi.multithread": False,
        "wsgi.multiprocess": True,
        "wsgi.run_once": False,
        "wsgi.version": (1, 0),
    }
    stan = {}

    def start_response(status, headers, exc_info=None):
        stan["status"] = status
        stan["naglowki"] = headers

    cialo = b"".join(aplikacja(environ, start_response))
    return stan["status"], dict(stan["naglowki"]), cialo


def main():
    p = argparse.ArgumentParser()
    p.add_argument("sciezka")
    p.add_argument("-n", type=int, default=2000)
    p.add_argument("--kodowanie", default="br, gzip")
    p.add_argument("--rozbicie", action="store_true")
    a = p.parse_args()

    aplikacja = get_wsgi_application()
    status, naglowki, cialo = zadanie(aplikacja, a.sciezka, a.kodowanie)
    if not status.startswith("200"):
        sys.exit(f"{a.sciezka}: {status} {naglowki.get('Location', '')}")
    for _ in range(50):  # rozgrzewka: trafienia, połączenia z bazą i cache
        zadanie(aplikacja, a.sciezka, a.kodowanie)
    if a.rozbicie:
        wlacz_rozbicie()
    czasy = []
    for _ in range(a.n):
        start = time.perf_counter()
        status, naglowki, cialo = zadanie(aplikacja, a.sciezka, a.kodowanie)
        czasy.append((time.perf_counter() - start) * 1000)
    assert naglowki.get("X-Turbo-Cache") == "hit", naglowki
    czasy.sort()
    mediana = statistics.median(czasy)
    print(
        f"{a.sciezka} Accept-Encoding: {a.kodowanie!r}: n={a.n} "
        f"mediana {mediana:.3f} ms, p90 {czasy[int(a.n * 0.9)]:.3f} ms, "
        f"średnia {statistics.fmean(czasy):.3f} ms; "
        f"{len(cialo)} B, Content-Encoding: {naglowki.get('Content-Encoding', '-')}"
    )
    if a.rozbicie:
        for etykieta, suma in sorted(KROKI.items(), key=lambda x: -x[1]):
            print(f"  {etykieta:40s} {suma / a.n * 1000:.3f} ms/żądanie")


if __name__ == "__main__":
    main()
