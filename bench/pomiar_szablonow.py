"""Pomiar: czas renderowania szablonu i całego widoku bez cache.

Ten sam skrypt działa w każdej wersji Turbo (szablony Django albo Jinja2),
więc porównanie „przed/po” to dwa uruchomienia w dwóch drzewach:

    cd <drzewo> && TURBO_CACHE=0 TURBO_STATYSTYKI=0 uv run --env-file .env \\
        python <ścieżka>/bench/pomiar_szablonow.py

Jeden proces, bez gunicorna i HTTP (``django.test.Client``), DEBUG=False.
Dla każdej strony: widok zapisuje szablon i kontekst (podmienione ``render``
w modułach widoków), potem
- render: ``get_template(nazwa).render(kontekst, request)`` (z procesorami
  kontekstu, jak w widoku), rozgrzewka, N_RENDER przebiegów;
- widok: ``Client.get(adres)`` bez cache stron, N_WIDOK przebiegów.
Mediana i p95 w ms. Nic nie zapisuje (TURBO_STATYSTYKI=0).
"""

import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "turbo_site.settings")
if os.environ.get("TURBO_CACHE") != "0" or os.environ.get("TURBO_STATYSTYKI") != "0":
    sys.exit("Ustaw TURBO_CACHE=0 i TURBO_STATYSTYKI=0.")
os.environ["TURBO_DEBUG"] = "0"

import django

django.setup()

from django.conf import settings
from django.template.loader import get_template
from django.test import Client
from django.utils import translation

from turbo import views, views_szukaj

settings.ALLOWED_HOSTS = ["testserver", "localhost"]
STRONY = [
    ("publikacja", "/entities/publication/0157eef4-2dc8-4ddd-8124-94cdabc15f6e"),
    ("osoba", "/entities/person/b1b2c768-bda1-448a-a073-fc541e8b24d9"),
    ("szukaj dengue", "/search?query=dengue"),
    ("strona główna", "/home"),
]
N_RENDER = int(os.environ.get("N_RENDER", "1000"))
N_WIDOK = int(os.environ.get("N_WIDOK", "200"))
ROZGRZEWKA = 50

zapisane = {}


def _zapisujacy(oryginal):
    def render(request, nazwa, kontekst=None, *args, **kwargs):
        zapisane["ostatni"] = (nazwa, dict(kontekst or {}), request)
        return oryginal(request, nazwa, kontekst, *args, **kwargs)

    return render


for modul in (views, views_szukaj):
    modul.render = _zapisujacy(modul.render)


def _czasy(funkcja, n):
    for _ in range(ROZGRZEWKA):
        funkcja()
    wynik = []
    for _ in range(n):
        start = time.perf_counter_ns()
        funkcja()
        wynik.append((time.perf_counter_ns() - start) / 1e6)
    wynik.sort()
    return statistics.median(wynik), wynik[int(len(wynik) * 0.95) - 1]


def main():
    klient = Client(HTTP_ACCEPT_ENCODING="gzip")
    silnik = settings.TEMPLATES[0]["BACKEND"].rsplit(".", 1)[-1]
    print(f"silnik: {silnik}, N_RENDER={N_RENDER}, N_WIDOK={N_WIDOK}")
    print("| strona | render mediana / p95 | widok mediana / p95 | HTML |")
    print("|---|---:|---:|---:|")
    for nazwa, adres in STRONY:
        odp = klient.get(adres)
        assert odp.status_code == 200, (adres, odp.status_code)
        szablon_nazwa, kontekst, request = zapisane["ostatni"]
        szablon = get_template(szablon_nazwa)
        with translation.override(request.LANGUAGE_CODE):
            html = szablon.render(kontekst, request)
            render = _czasy(
                lambda s=szablon, k=kontekst, r=request: s.render(k, r), N_RENDER
            )
        widok = _czasy(lambda a=adres: klient.get(a), N_WIDOK)
        print(
            f"| {nazwa} | {render[0]:.3f} / {render[1]:.3f} ms "
            f"| {widok[0]:.2f} / {widok[1]:.2f} ms | {len(html) / 1000:.1f} kB |"
        )


if __name__ == "__main__":
    main()
