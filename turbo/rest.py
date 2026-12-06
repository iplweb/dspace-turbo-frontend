"""Klient REST DSpace'a do trzech rzeczy: viewevents, Signposting, XSRF.

Nigdy do renderowania treści strony — to robi SQL.
"""

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
from django.conf import settings

logger = logging.getLogger(__name__)

_klient = None
_blokada = threading.Lock()


def klient():
    global _klient
    with _blokada:
        if _klient is None:
            _klient = httpx.Client(
                base_url=settings.DSPACE_REST_URL,
                timeout=httpx.Timeout(3.0, connect=1.0),
                # Nowe połączenie z Solrem/REST kosztuje 25–50 ms (Jetty), samo
                # zapytanie 1 ms. Domyślne 5 s bezczynności to przy małym ruchu prawie
                # zawsze nowe połączenie; Jetty trzyma bezczynne 120 s, więc 60 s.
                limits=httpx.Limits(max_keepalive_connections=8, keepalive_expiry=60),
            )
        return _klient


# --- Signposting -------------------------------------------------------------


def naglowek_link(uuid):
    """Nagłówek ``Link`` (Signposting) dla rekordu albo None, gdy REST milczy."""
    try:
        odp = klient().get(f"/signposting/links/{uuid}")
    except httpx.HTTPError as blad:
        logger.warning("Signposting dla %s niedostępny: %s", uuid, blad)
        return None
    if odp.status_code != 200:
        return None
    linki = []
    for link in odp.json():
        czesci = [f"<{link['href']}>", f'rel="{link["rel"]}"']
        if link.get("type"):
            czesci.append(f'type="{link["type"]}"')
        if link.get("profile"):
            czesci.append(f'profile="{link["profile"]}"')
        linki.append("; ".join(czesci))
    return ", ".join(linki) or None


# --- statystyki odsłon -------------------------------------------------------


class _Xsrf:
    """Token XSRF DSpace'a: POST bez niego dostaje 403 także od anonima.

    Token to wartość ciasteczka DSPACE-XSRF-COOKIE. Nagłówek
    DSPACE-XSRF-TOKEN przychodzi tylko wtedy, gdy serwer ustawia nowe
    ciasteczko — dowolną odpowiedzią, także Signpostingu — więc czytamy
    ciasteczko, nie nagłówek.
    """

    CIASTECZKO = "DSPACE-XSRF-COOKIE"

    def __init__(self):
        self.blokada = threading.Lock()

    def pobierz(self, odswiez=False):
        with self.blokada:
            k = klient()
            if odswiez:
                k.cookies.clear()
            if not k.cookies.get(self.CIASTECZKO):
                k.get("/api")
            return k.cookies.get(self.CIASTECZKO)


_xsrf = _Xsrf()
_wysylka = ThreadPoolExecutor(max_workers=2, thread_name_prefix="viewevents")
_w_kolejce = threading.BoundedSemaphore(500)


def _wyslij_odslone(cel, typ, ip, agent, referer):
    try:
        for proba in range(2):
            odp = klient().post(
                "/api/statistics/viewevents",
                json={"targetId": cel, "targetType": typ},
                headers={
                    "X-XSRF-TOKEN": _xsrf.pobierz(odswiez=proba > 0) or "",
                    # Backend ufa X-Forwarded-For od adresów z
                    # proxies.trusted.ipranges — Turbo musi tam być.
                    "X-Forwarded-For": ip,
                    "User-Agent": agent or "",
                    "Referer": referer or "",
                },
            )
            if odp.status_code != 403:
                break
        if odp.status_code >= 300:
            logger.warning("viewevents %s %s: HTTP %s", typ, cel, odp.status_code)
    except httpx.HTTPError as blad:
        logger.warning("viewevents %s %s nie wysłane: %s", typ, cel, blad)
    finally:
        _w_kolejce.release()


def zarejestruj_odslone(request, cel, typ="item", referer=None):
    """Odsłona do statystyk DSpace'a, w tle, bez spowalniania odpowiedzi."""
    if not settings.TURBO_STATYSTYKI:
        return
    if not _w_kolejce.acquire(blocking=False):
        logger.warning("Kolejka viewevents pełna, odsłona %s pominięta", cel)
        return
    _wysylka.submit(
        _wyslij_odslone,
        cel,
        typ,
        ip_klienta(request),
        request.headers.get("User-Agent"),
        referer if referer is not None else request.headers.get("Referer"),
    )


def ip_klienta(request):
    if settings.TURBO_UFAJ_X_FORWARDED_FOR:
        xff = request.headers.get("X-Forwarded-For")
        if xff:
            return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")
