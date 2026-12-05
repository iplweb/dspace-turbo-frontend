"""Uruchamia serwer handle Turbo (UDP+TCP 2641, HTTP 8000)."""

import asyncio
import logging
import signal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from psycopg_pool import AsyncConnectionPool

from turbo.handle.klucze import wczytaj_katalog
from turbo.handle.serwer import Rozwiazywacz, SerwerHandle

logger = logging.getLogger("turbo.handle")


def conninfo():
    b = settings.DATABASES["default"]
    czesci = {
        "host": b["HOST"],
        "port": b["PORT"],
        "dbname": b["NAME"],
        "user": b["USER"],
        "password": b["PASSWORD"],
        "options": b.get("OPTIONS", {}).get("options", ""),
        "application_name": "dspace-turbo-handle",
    }
    return " ".join(
        f"{k}='{str(v).replace(chr(92), chr(92) * 2).replace(chr(39), chr(92) + chr(39))}'"
        for k, v in czesci.items()
        if v
    )


class Command(BaseCommand):
    help = "Serwer handle (zamiennik serwera CNRI z wtyczką DSpace'a)"

    def add_arguments(self, parser):
        parser.add_argument("--katalog", default=settings.TURBO_HANDLE_KATALOG)
        parser.add_argument("--adres", default=settings.TURBO_HANDLE_ADRES)
        parser.add_argument("--port", type=int, default=settings.TURBO_HANDLE_PORT)
        parser.add_argument(
            "--port-http",
            type=int,
            default=settings.TURBO_HANDLE_PORT_HTTP,
            help="0 wyłącza interfejs HTTP",
        )
        parser.add_argument("--pula", type=int, default=4, help="połączeń do bazy")

    def handle(self, *args, **o):
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s"
        )
        asyncio.run(self.glowna(o))

    async def glowna(self, o):
        konfiguracja = wczytaj_katalog(Path(o["katalog"]))
        if konfiguracja.podpisujacy is None:
            logger.warning("Brak privkey.bin: odpowiedzi nie będą podpisywane")
        async with AsyncConnectionPool(
            conninfo(), min_size=1, max_size=o["pula"], open=False
        ) as pula:
            await pula.wait()
            serwer = SerwerHandle(
                Rozwiazywacz(
                    pula,
                    adres_ui=settings.DSPACE_UI_URL,
                    prefiksy=settings.DSPACE_HANDLE_PREFIKSY,
                ),
                konfiguracja,
            )
            await serwer.uruchom(o["adres"], o["port"], o["port_http"])
            stop = asyncio.Event()
            petla = asyncio.get_running_loop()
            for s in (signal.SIGTERM, signal.SIGINT):
                petla.add_signal_handler(s, stop.set)
            await stop.wait()
            logger.info("Koniec; obsłużone: %s", serwer.statystyki)
