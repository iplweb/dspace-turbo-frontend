"""Serwer handle Turbo: zamiennik serwera CNRI z wtyczką DSpace'a.

Jeden proces asyncio obsługuje to, co ``config.dct`` stosu ogłasza w rekordzie
site: protokół Handle po UDP i TCP (port 2641) oraz interfejs HTTP (port 8000:
wiadomości binarne ``application/x-hdl-message``, JSON ``/api/handles/…``
i przekierowanie ``/<handle>``).

Zachowanie jak serwer CNRI 9.3.2 z ``org.dspace.handle.HandlePlugin``:
handle istniejący w tabeli ``handle`` → jedna wartość URL (indeks 100,
TTL 100) na ``<dspace.ui.url>/handle/<handle>``; nieznany → RC 100; obcy
prefiks → RC 301; filtry typów i indeksów są ignorowane (wtyczka też je
ignoruje). Tylko rozwiązywanie: operacje administracyjne → RC 5.

Szybkość: zapytanie ``select 1 from handle where handle = $1`` po indeksie,
wynik w cache w pamięci (trafienia 5 min, braki 10 s), stała pula połączeń.
"""

import asyncio
import datetime
import json
import logging
import socket
import time
from collections import OrderedDict
from email.utils import formatdate
from urllib.parse import parse_qs, unquote, urlsplit

from psycopg_pool import AsyncConnectionPool

from turbo.handle import protokol as P
from turbo.handle.klucze import KonfiguracjaSerwera

logger = logging.getLogger("turbo.handle")

KOMUNIKAT_OBCY_PREFIKS = b"That prefix doesn't live here"
KOMUNIKAT_SESJA = b"Invalid session id or session time out. Please try again."
KOMUNIKAT_TYLKO_ODCZYT = b"Turbo handle server: resolution only"

TTL_WARTOSCI = 100  # jak HandlePlugin
ZNACZNIK_CZASU = 100


class CacheTTL:
    """Mały LRU z czasem życia osobno dla trafień i braków."""

    def __init__(self, rozmiar=100_000, ttl_tak=300, ttl_nie=10):
        self.d = OrderedDict()
        self.rozmiar, self.ttl_tak, self.ttl_nie = rozmiar, ttl_tak, ttl_nie

    def get(self, klucz):
        w = self.d.get(klucz)
        if w is None:
            return None
        wartosc, do = w
        if do < time.monotonic():
            del self.d[klucz]
            return None
        self.d.move_to_end(klucz)
        return wartosc

    def set(self, klucz, wartosc):
        ttl = self.ttl_tak if wartosc else self.ttl_nie
        self.d[klucz] = (wartosc, time.monotonic() + ttl)
        self.d.move_to_end(klucz)
        while len(self.d) > self.rozmiar:
            self.d.popitem(last=False)


class Rozwiazywacz:
    def __init__(
        self,
        pula: AsyncConnectionPool,
        *,
        adres_ui: str,
        prefiksy,
        cache: CacheTTL | None = None,
    ):
        self.pula = pula
        self.adres_ui = adres_ui.rstrip("/")
        self.prefiksy = set(prefiksy)
        self.cache = cache or CacheTTL()

    def nasz_prefiks(self, handle: str) -> bool:
        prefiks, ukosnik, _ = handle.partition("/")
        return bool(ukosnik) and prefiks in self.prefiksy

    async def istnieje(self, handle: str) -> bool:
        if (w := self.cache.get(handle)) is not None:
            return w
        async with self.pula.connection() as pol:
            kur = await pol.execute(
                "select 1 from handle where handle = %s limit 1", (handle,)
            )
            wynik = await kur.fetchone() is not None
        self.cache.set(handle, wynik)
        return wynik

    def url(self, handle: str) -> str:
        return f"{self.adres_ui}/handle/{handle}"

    async def rozwiaz(self, handle: str):
        """(kod, url) — kod RC_SUCCESS / RC_HANDLE_NOT_FOUND / RC_SERVER_NOT_RESP."""
        if not self.nasz_prefiks(handle):
            return P.RC_SERVER_NOT_RESP, None
        if await self.istnieje(handle):
            return P.RC_SUCCESS, self.url(handle)
        return P.RC_HANDLE_NOT_FOUND, None


class SerwerHandle:
    def __init__(self, rozwiazywacz: Rozwiazywacz, konfiguracja: KonfiguracjaSerwera):
        self.r = rozwiazywacz
        self.k = konfiguracja
        self.statystyki = {"udp": 0, "tcp": 0, "http": 0, "bledy": 0}
        self.zegar = time.time  # testy podstawiają stały czas

    # --- wspólne dla UDP/TCP/HTTP ---------------------------------------------

    async def odpowiedz_na(self, dane: bytes) -> tuple[P.Koperta, bytes] | None:
        """Pełna wiadomość (koperta + treść) → koperta i wiadomość odpowiedzi."""
        koperta = P.Koperta.z_bajtow(dane)
        if koperta.flagi & (P.ENV_ZASZYFROWANA | P.ENV_SKOMPRESOWANA):
            raise P.BladProtokolu("szyfrowanie/kompresja nieobsługiwane")
        wiadomosc = dane[P.KOPERTA : P.KOPERTA + koperta.dlugosc]
        zadanie = P.dekoduj_zadanie(koperta, wiadomosc)
        op = zadanie.naglowek.opcode
        if koperta.sesja != 0:
            # Bez OC_SESSION_SETUP nie ma sesji: jak CNRI dla nieznanej sesji.
            odp = P.odpowiedz_bledu(op, 500, KOMUNIKAT_SESJA)
        elif op == P.OC_RESOLUTION:
            odp = await self._rozwiazanie(zadanie)
        elif op == P.OC_GET_SITE_INFO:
            odp = P.odpowiedz_site_info(self.k.rekord_site)
        else:
            odp = P.odpowiedz_bledu(
                op, P.RC_OPERATION_NOT_SUPPORTED, KOMUNIKAT_TYLKO_ODCZYT
            )
        return P.koduj_odpowiedz(
            zadanie,
            odp,
            numer_site=self.k.numer_site,
            podpisz=self.k.podpisujacy,
            teraz=self.zegar(),
        )

    async def _rozwiazanie(self, zadanie: P.Zadanie) -> P.Odpowiedz:
        try:
            handle = zadanie.handle.decode("utf-8")
        except UnicodeDecodeError:
            return P.odpowiedz_bledu(
                P.OC_RESOLUTION, P.RC_SERVER_NOT_RESP, KOMUNIKAT_OBCY_PREFIKS
            )
        kod, url = await self.r.rozwiaz(handle)
        if kod == P.RC_SUCCESS:
            wartosc = P.koduj_wartosc(
                100,
                b"URL",
                url.encode(),
                ttl=TTL_WARTOSCI,
                znacznik_czasu=ZNACZNIK_CZASU,
            )
            return P.odpowiedz_rozwiazania(zadanie.handle, [wartosc])
        if kod == P.RC_SERVER_NOT_RESP:
            return P.odpowiedz_bledu(P.OC_RESOLUTION, kod, KOMUNIKAT_OBCY_PREFIKS)
        return P.odpowiedz_bledu(P.OC_RESOLUTION, kod)

    # --- UDP --------------------------------------------------------------------

    class _ProtokolUdp(asyncio.DatagramProtocol):
        def __init__(self, serwer):
            self.serwer = serwer
            self.transport = None

        def connection_made(self, transport):
            self.transport = transport

        def datagram_received(self, dane, adres):
            asyncio.get_running_loop().create_task(self.serwer._udp(self, dane, adres))

    async def _udp(self, proto, dane, adres):
        self.statystyki["udp"] += 1
        try:
            if len(dane) < P.KOPERTA:
                return
            k = P.Koperta.z_bajtow(dane)
            if k.flagi & P.ENV_OBCIETA or len(dane) - P.KOPERTA < k.dlugosc:
                # Żądania rozwiązania mieszczą się w jednym pakiecie; dłuższe
                # klient wyśle po TCP, gdy UDP nie odpowie.
                return
            wynik = await self.odpowiedz_na(dane)
        except P.BladProtokolu as blad:
            self.statystyki["bledy"] += 1
            logger.info("UDP %s: zła wiadomość: %s", adres[0], blad)
            return
        for pakiet in P.pakiety_udp(*wynik):
            proto.transport.sendto(pakiet, adres)

    # --- TCP --------------------------------------------------------------------

    async def _tcp(self, czytnik: asyncio.StreamReader, pisarz: asyncio.StreamWriter):
        self.statystyki["tcp"] += 1
        try:
            while True:
                koperta_b = await asyncio.wait_for(czytnik.readexactly(P.KOPERTA), 30)
                k = P.Koperta.z_bajtow(koperta_b)
                reszta = await asyncio.wait_for(czytnik.readexactly(k.dlugosc), 30)
                dane = koperta_b + reszta
                wynik = await self.odpowiedz_na(dane)
                pisarz.write(P.ramka_tcp(*wynik))
                await pisarz.drain()
                naglowek = P.Naglowek.z_bajtow(reszta)
                if not naglowek.flagi & P.F_KPAL:
                    break
        except asyncio.IncompleteReadError, TimeoutError, ConnectionError:
            pass  # klient zamknął połączenie albo zamilkł: zwykłe zakończenie
        except P.BladProtokolu as blad:
            self.statystyki["bledy"] += 1
            logger.info("TCP: zła wiadomość: %s", blad)
        finally:
            pisarz.close()

    # --- HTTP -------------------------------------------------------------------

    async def _http(self, czytnik: asyncio.StreamReader, pisarz: asyncio.StreamWriter):
        self.statystyki["http"] += 1
        try:
            while True:
                naglowki_b = await asyncio.wait_for(czytnik.readuntil(b"\r\n\r\n"), 30)
                if len(naglowki_b) > 16384:
                    break
                linie = naglowki_b.decode("latin-1").split("\r\n")
                metoda, cel, wersja = (linie[0].split(" ") + ["", ""])[:3]
                naglowki = {}
                for linia in linie[1:]:
                    if ":" in linia:
                        n, _, w = linia.partition(":")
                        naglowki[n.strip().lower()] = w.strip()
                dlugosc = int(naglowki.get("content-length") or 0)
                if dlugosc > P.MAKS_WIADOMOSC:
                    break
                cialo = await czytnik.readexactly(dlugosc) if dlugosc else b""
                status, typ, tresc, dodatkowe = await self._obsluz_http(
                    metoda, cel, naglowki, cialo
                )
                zostaw = naglowki.get("connection", "").lower() != "close" and (
                    wersja == "HTTP/1.1"
                )
                odp = [
                    f"HTTP/1.1 {status}",
                    f"Content-Type: {typ}",
                    f"Content-Length: {len(tresc)}",
                    *dodatkowe,
                    f"Date: {formatdate(usegmt=True)}",
                    "Server: dspace-turbo-frontend",
                ]
                if not zostaw:
                    odp.append("Connection: close")
                pisarz.write(("\r\n".join(odp) + "\r\n\r\n").encode() + tresc)
                await pisarz.drain()
                if not zostaw:
                    break
        except (
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
            TimeoutError,
            ConnectionError,
            ValueError,
        ):
            pass  # zły albo przerwany request HTTP: zamykamy połączenie
        finally:
            pisarz.close()

    async def _obsluz_http(self, metoda, cel, naglowki, cialo):
        if metoda == "POST" and naglowki.get("content-type", "").startswith(
            "application/x-hdl-message"
        ):
            try:
                k, w = await self.odpowiedz_na(cialo)
            except P.BladProtokolu as blad:
                return "400 Bad Request", "text/plain", str(blad).encode(), []
            return "200 OK", "application/x-hdl-message", P.ramka_tcp(k, w), []
        if metoda not in ("GET", "HEAD"):
            return "405 Method Not Allowed", "text/plain", b"", []
        url = urlsplit(cel)
        sciezka = unquote(url.path)
        zapytanie = parse_qs(url.query, keep_blank_values=True)
        if sciezka.startswith("/api/handles/"):
            return await self._api_json(sciezka[len("/api/handles/") :], zapytanie)
        handle = sciezka.lstrip("/")
        if not handle:
            return "200 OK", "text/html;charset=utf-8", STRONA_GLOWNA, []
        kod, adres = await self.r.rozwiaz(handle)
        if kod == P.RC_SUCCESS and "noredirect" not in zapytanie:
            wygasa = formatdate(time.time() + TTL_WARTOSCI, usegmt=True)
            html = (
                f'<html><head><title>Handle Redirect</title></head>\n<body><a href="'
                f'{_html(adres)}">{_html(adres)}</a></body></html>'
            ).encode()
            return (
                "302 Found",
                "text/html;charset=utf-8",
                html,
                [
                    f"Location: {adres}",
                    f"Expires: {wygasa}",
                ],
            )
        if kod == P.RC_SUCCESS:
            return await self._api_json(handle, {"pretty": [""]})
        return (
            "404 Not Found",
            "text/html;charset=utf-8",
            (
                f"<!DOCTYPE html><title>Not Found</title><h3>Error - Not Found</h3>"
                f"<p>The handle you requested -- <b>{_html(handle)}</b> -- cannot be "
                f"found.</p>"
            ).encode(),
            [],
        )

    async def _api_json(self, handle, zapytanie):
        kod, adres = await self.r.rozwiaz(handle)
        if kod == P.RC_SUCCESS:
            status = "200 OK"
            dane = {
                "responseCode": 1,
                "handle": handle,
                "values": [
                    {
                        "index": 100,
                        "type": "URL",
                        "data": {"format": "string", "value": adres},
                        "permissions": "1010",
                        "ttl": TTL_WARTOSCI,
                        "timestamp": datetime.datetime.fromtimestamp(
                            ZNACZNIK_CZASU, datetime.UTC
                        ).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    }
                ],
            }
        elif kod == P.RC_HANDLE_NOT_FOUND:
            status, dane = "404 Not Found", {"responseCode": 100, "handle": handle}
        else:
            status = "400 Bad Request"
            dane = {
                "responseCode": 301,
                "message": KOMUNIKAT_OBCY_PREFIKS.decode(),
                "handle": handle,
            }
        if "pretty" in zapytanie:
            tresc = json.dumps(dane, indent=2, ensure_ascii=False)
        else:
            tresc = json.dumps(dane, separators=(",", ":"), ensure_ascii=False)
        return status, "application/json;charset=utf-8", tresc.encode(), []

    # --- start ------------------------------------------------------------------

    async def uruchom(self, adres="0.0.0.0", port=2641, port_http=8000):
        petla = asyncio.get_running_loop()
        gniazdo = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        gniazdo.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        gniazdo.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        gniazdo.bind((adres, port))
        await petla.create_datagram_endpoint(
            lambda: self._ProtokolUdp(self), sock=gniazdo
        )
        serwery = [await asyncio.start_server(self._tcp, adres, port, backlog=512)]
        if port_http:
            serwery.append(
                await asyncio.start_server(self._http, adres, port_http, backlog=512)
            )
        logger.info(
            "Serwer handle: UDP+TCP %s:%s, HTTP %s, prefiksy %s, URL %s",
            adres,
            port,
            port_http or "wyłączony",
            sorted(self.r.prefiksy),
            self.r.adres_ui,
        )
        return serwery


def _html(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


STRONA_GLOWNA = b"""<!DOCTYPE html>
<html lang="en"><meta charset="utf-8"><title>Handle Proxy</title>
<h3>Resolve a Handle</h3>
<form onsubmit="location.href='/'+document.getElementById('h').value;return false">
<input id="h" size="40" placeholder="prefix/suffix"> <button>Resolve</button>
</form>
"""
