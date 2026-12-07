"""Pomiar „jak robot”: każda publiczna pozycja raz, losowa kolejność, pusty cache.

Roboty (wyszukiwarki, AI, agregatory) chodzą po tysiącach różnych pozycji,
każdą odwiedzają raz — to prawie same chybienia cache. Ten skrypt odtwarza
taki ruch i mierzy czas każdej strony.

Użycie:
  python robot.py BAZA_URL --adresy adresy.txt --wspolbieznosc 8 --przebiegi 5 \
      --oproznij "polecenie czyszczące cache" --etykieta nazwa --wyniki wyniki.tsv

- Każdy przebieg: najpierw polecenie --oproznij (np. redis-cli FLUSHDB albo
  restart silnika z pustym cache), potem wszystkie adresy w nowej losowej
  kolejności (ziarno = numer przebiegu, więc kolejność jest ta sama dla
  każdego wariantu), --wspolbieznosc robotów naraz.
- Nagłówki jak robot: User-Agent Googlebota, Accept-Encoding: br, gzip.
- Zapisuje wiersz TSV na przebieg (+ wiersz „razem”): czasy w ms, req/s,
  statusy, ile trafień/chybień według X-Turbo-Cache.
"""

import argparse
import asyncio
import collections
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path

import httpx

UA = (
    "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
)


def percentyl(wartosci, p):
    if not wartosci:
        return float("nan")
    s = sorted(wartosci)
    k = max(0, min(len(s) - 1, round(p / 100 * (len(s) - 1))))
    return s[k]


async def przebieg(baza, adresy, wspolbieznosc):
    kolejka = asyncio.Queue()
    for a in adresy:
        kolejka.put_nowait(a)
    czasy, statusy, cache = [], collections.Counter(), collections.Counter()
    bledy = []
    limity = httpx.Limits(max_connections=wspolbieznosc, max_keepalive_connections=wspolbieznosc)
    async with httpx.AsyncClient(
        base_url=baza,
        headers={"User-Agent": UA, "Accept-Encoding": "br, gzip"},
        limits=limity,
        timeout=30,
        follow_redirects=False,
    ) as klient:

        async def robot():
            while True:
                try:
                    adres = kolejka.get_nowait()
                except asyncio.QueueEmpty:
                    return
                t = time.perf_counter()
                try:
                    odp = await klient.get(adres)
                    await odp.aread()
                except httpx.HTTPError as blad:
                    bledy.append(f"{adres}: {blad!r}")
                    continue
                czasy.append((time.perf_counter() - t) * 1000)
                statusy[odp.status_code] += 1
                cache[odp.headers.get("X-Turbo-Cache", "-")] += 1

        start = time.perf_counter()
        await asyncio.gather(*(robot() for _ in range(wspolbieznosc)))
        razem = time.perf_counter() - start
    return czasy, statusy, cache, bledy, razem


def wiersz(etykieta, nr, w, czasy, statusy, cache, bledy, razem):
    return "\t".join(
        str(x)
        for x in (
            etykieta,
            nr,
            w,
            len(czasy),
            f"{statistics.median(czasy):.2f}" if czasy else "nan",
            f"{percentyl(czasy, 95):.2f}",
            f"{percentyl(czasy, 99):.2f}",
            f"{max(czasy):.2f}" if czasy else "nan",
            f"{len(czasy) / razem:.1f}" if razem else "nan",
            f"{razem:.2f}",
            ",".join(f"{k}:{v}" for k, v in sorted(statusy.items())),
            ",".join(f"{k}:{v}" for k, v in sorted(cache.items())),
            len(bledy),
        )
    )


NAGLOWEK = (
    "etykieta\tprzebieg\twspolbieznosc\tn\tp50_ms\tp95_ms\tp99_ms\tmax_ms"
    "\treq_s\tczas_s\tstatusy\tx_turbo_cache\tbledy"
)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("baza")
    a.add_argument("--adresy", required=True)
    a.add_argument("--wspolbieznosc", type=int, default=8)
    a.add_argument("--przebiegi", type=int, default=5)
    a.add_argument("--oproznij", default="", help="polecenie powłoki przed każdym przebiegiem")
    a.add_argument("--etykieta", required=True)
    a.add_argument("--wyniki", required=True)
    arg = a.parse_args()

    adresy = [x for x in Path(arg.adresy).read_text().split() if x]
    wyniki = Path(arg.wyniki)
    if not wyniki.exists():
        wyniki.write_text(NAGLOWEK + "\n")
    wszystkie, st_razem, c_razem, b_razem, t_razem = [], collections.Counter(), collections.Counter(), 0, 0.0
    for nr in range(1, arg.przebiegi + 1):
        if arg.oproznij:
            subprocess.run(arg.oproznij, shell=True, check=True)
        kolejnosc = adresy[:]
        random.Random(nr).shuffle(kolejnosc)
        czasy, statusy, cache, bledy, razem = asyncio.run(
            przebieg(arg.baza, kolejnosc, arg.wspolbieznosc)
        )
        linia = wiersz(arg.etykieta, nr, arg.wspolbieznosc, czasy, statusy, cache, bledy, razem)
        print(linia, flush=True)
        with wyniki.open("a") as f:
            f.write(linia + "\n")
        for b in bledy[:5]:
            print("  błąd:", b, file=sys.stderr)
        wszystkie += czasy
        st_razem += statusy
        c_razem += cache
        b_razem += len(bledy)
        t_razem += razem
    linia = wiersz(arg.etykieta, "razem", arg.wspolbieznosc, wszystkie, st_razem, c_razem, [None] * b_razem, t_razem)
    print(linia, flush=True)
    with wyniki.open("a") as f:
        f.write(linia + "\n")


if __name__ == "__main__":
    main()
