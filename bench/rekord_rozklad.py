"""Rozkład czasu ``wczytaj_rekord`` w jednym procesie (bez cache, bez statystyk).

Dla każdego rekordu: czas całości (mediana, p90) oraz osobno
- wykonanie zapytań (``cursor.execute``: sieć + praca bazy + odbiór wyniku przez libpq),
- pobranie wierszy (``fetchall``: zamiana wyniku na obiekty Pythona),
- reszta = budowa rekordu w Pythonie (łącznie z parsowaniem JSON-a),
- planowanie i wykonanie po stronie serwera z ``EXPLAIN (ANALYZE, SERIALIZE)``
  dla tych samych zapytań (EXPLAIN planuje zawsze; przygotowane zapytanie
  planowania już nie płaci).

    set -a; . ./.env; set +a
    TURBO_CACHE=0 TURBO_STATYSTYKI=0 TURBO_REKORD_SQL=json TURBO_DB_PREPARE_THRESHOLD=5 \
      uv run python bench/rekord_rozklad.py [n] [uuid...]

Z ``--strona`` mierzy też całe żądanie przez klienta testowego Django
(z nagłówkiem Signpostingu według TURBO_SIGNPOSTING).
"""

import os
import statistics
import sys
import time
from pathlib import Path

import django

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "turbo_site.settings")
django.setup()

from django.conf import settings
from django.db import connection

import turbo.baza
import turbo.metadane
import turbo.rekord

REKORDY = {
    "publikacja": "0157eef4-2dc8-4ddd-8124-94cdabc15f6e",
    "osoba (190 publikacji)": "b1b2c768-bda1-448a-a073-fc541e8b24d9",
    "rekord z plikami": "88f120ef-deed-4bee-80a0-73ba55e61e25",
}

argumenty = [a for a in sys.argv[1:] if not a.startswith("--")]
n = int(argumenty[0]) if argumenty else 1000
if argumenty[1:]:
    REKORDY = {u: u for u in argumenty[1:]}
STRONA = "--strona" in sys.argv


def procentyl(czasy, p):
    czasy = sorted(czasy)
    return czasy[min(len(czasy) - 1, int(p * len(czasy)))]


# --- licznik: execute i fetchall osobno ---------------------------------------

licznik = {"execute": 0.0, "fetch": 0.0}
zapytania = []
oryginalne_wiersze = turbo.baza.wiersze


def wiersze_mierzone(sql, parametry=None, kursor=None):
    assert kursor is None
    with connection.cursor() as k:
        t0 = time.perf_counter()
        k.execute(sql, parametry)
        t1 = time.perf_counter()
        wynik = k.fetchall()
        t2 = time.perf_counter()
    licznik["execute"] += t1 - t0
    licznik["fetch"] += t2 - t1
    zapytania.append((sql, parametry))
    return wynik


def wiersz_mierzony(sql, parametry=None, kursor=None):
    wynik = wiersze_mierzone(sql, parametry, kursor)
    return wynik[0] if wynik else None


def podmien(wiersze_f, wiersz_f):
    for modul in (turbo.baza, turbo.rekord, turbo.metadane):
        if hasattr(modul, "wiersze"):
            modul.wiersze = wiersze_f
        if hasattr(modul, "wiersz"):
            modul.wiersz = wiersz_f


def czas_serwera(sql, parametry, powtorzen=200):
    """Mediany ``Planning Time`` i ``Execution Time`` z EXPLAIN ANALYZE (ms),
    wykonanie z serializacją wyniku."""
    czasy, plany = [], []
    with connection.cursor() as k:
        for _ in range(powtorzen):
            k.execute(
                "explain (analyze, serialize text, timing off, format json) " + sql,
                parametry,
            )
            plan = k.fetchone()[0]
            plan = plan[0] if isinstance(plan, list) else plan
            czasy.append(plan["Execution Time"])
            plany.append(plan["Planning Time"])
    return statistics.median(plany), statistics.median(czasy)


def pomiar(uuid):
    wczytaj = turbo.rekord.wczytaj_rekord
    for _ in range(50):  # rozgrzewka: zapytania przygotowane po 5 wykonaniach
        wczytaj(uuid, jezyk="en")

    calosc = []
    for _ in range(n):
        t0 = time.perf_counter()
        wczytaj(uuid, jezyk="en")
        calosc.append((time.perf_counter() - t0) * 1000)

    podmien(wiersze_mierzone, wiersz_mierzony)
    try:
        for _ in range(20):
            wczytaj(uuid, jezyk="en")
        ex, fe, reszta = [], [], []
        for _ in range(n):
            licznik["execute"] = licznik["fetch"] = 0.0
            zapytania.clear()
            t0 = time.perf_counter()
            wczytaj(uuid, jezyk="en")
            t = time.perf_counter() - t0
            ex.append(licznik["execute"] * 1000)
            fe.append(licznik["fetch"] * 1000)
            reszta.append((t - licznik["execute"] - licznik["fetch"]) * 1000)
        ostatnie = list(zapytania)
    finally:
        podmien(oryginalne_wiersze, turbo.baza.wiersz)
    serwer = [czas_serwera(sql, p) for sql, p in ostatnie]
    return {
        "zapytan": len(ostatnie),
        "calosc": (statistics.median(calosc), procentyl(calosc, 0.9)),
        "execute": statistics.median(ex),
        "fetch": statistics.median(fe),
        "python": statistics.median(reszta),
        "planowanie": sum(x[0] for x in serwer),
        "serwer": sum(x[1] for x in serwer),
    }


def pomiar_strony(uuid):
    from django.test import Client

    klient = Client(SERVER_NAME="127.0.0.1")
    rekord = turbo.rekord.wczytaj_rekord(uuid, jezyk="en")
    sciezka = rekord.sciezka

    def strona():
        odp = klient.get(sciezka)
        assert odp.status_code == 200, odp.status_code

    for _ in range(50):
        strona()
    czasy = []
    for _ in range(n):
        t0 = time.perf_counter()
        strona()
        czasy.append((time.perf_counter() - t0) * 1000)
    return statistics.median(czasy), procentyl(czasy, 0.9)


print(
    f"wariant={getattr(settings, 'TURBO_REKORD_SQL', 'wiersze')} n={n} "
    f"load={os.getloadavg()[0]:.2f} cache={settings.TURBO_CACHE} "
    f"statystyki={settings.TURBO_STATYSTYKI} prepare_threshold="
    f"{settings.DATABASES['default']['OPTIONS'].get('prepare_threshold')}"
)
for nazwa, uuid in REKORDY.items():
    w = pomiar(uuid)
    p50, p90 = w["calosc"]
    print(
        f"{nazwa}: wczytaj_rekord p50 {p50:.3f} ms p90 {p90:.3f} ms | "
        f"zapytań {w['zapytan']}, execute {w['execute']:.3f}, "
        f"fetchall {w['fetch']:.3f}, Python {w['python']:.3f}, "
        f"serwer (EXPLAIN): planowanie {w['planowanie']:.3f}, "
        f"wykonanie {w['serwer']:.3f} ms"
    )
    if STRONA:
        s50, s90 = pomiar_strony(uuid)
        print(f"{nazwa}: całe żądanie (test client) p50 {s50:.3f} ms p90 {s90:.3f} ms")
