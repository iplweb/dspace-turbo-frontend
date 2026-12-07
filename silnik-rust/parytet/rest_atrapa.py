"""Atrapa REST-u DSpace'a do parytetu i pomiarów.

Odsłony (``POST /server/api/statistics/viewevents``) tylko zapisuje i
odpowiada 201 — nic nie trafia do statystyk prawdziwego DSpace'a. Resztę
(``GET /server/api`` po token XSRF, ``/server/signposting/...``) przekazuje
bez zmian do prawdziwego REST-u.

    python rest_atrapa.py PORT http://localhost:8088/server

``GET /__odslony`` zwraca zapisane odsłony (JSON), ``DELETE /__odslony`` czyści.
"""

import http.client
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

PORT = int(sys.argv[1])
REST = urlsplit(sys.argv[2])
odslony = []
blokada = threading.Lock()
POMIJANE = {"connection", "keep-alive", "transfer-encoding", "host", "content-length"}


class Atrapa(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass  # bez logu każdego żądania

    def _odpowiedz(self, status, tresc=b"", typ="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(tresc)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(tresc)

    def _tresc(self):
        dlugosc = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(dlugosc) if dlugosc else b""

    def _obsluz(self):
        tresc = self._tresc()
        if self.path == "/__odslony":
            with blokada:
                if self.command == "DELETE":
                    odslony.clear()
                dane = json.dumps(odslony).encode()
            return self._odpowiedz(200, dane)
        if self.path.endswith("/api/statistics/viewevents") and self.command == "POST":
            cel = json.loads(tresc)
            with blokada:
                odslony.append(
                    {
                        "cel": cel.get("targetId"),
                        "typ": cel.get("targetType"),
                        "ip": self.headers.get("X-Forwarded-For"),
                        "agent": self.headers.get("User-Agent"),
                        "referer": self.headers.get("Referer"),
                        "token": bool(self.headers.get("X-XSRF-TOKEN")),
                    }
                )
            return self._odpowiedz(201)
        polaczenie = http.client.HTTPConnection(
            REST.hostname, REST.port or 80, timeout=10
        )
        naglowki = {k: v for k, v in self.headers.items() if k.lower() not in POMIJANE}
        naglowki["Host"] = REST.netloc
        try:
            polaczenie.request(
                self.command, self.path, body=tresc or None, headers=naglowki
            )
            odp = polaczenie.getresponse()
            dane = odp.read()
        except OSError as blad:
            return self._odpowiedz(502, str(blad).encode(), "text/plain")
        finally:
            polaczenie.close()
        self.send_response(odp.status)
        for k, v in odp.getheaders():
            if k.lower() not in POMIJANE:
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(dane)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(dane)

    do_GET = do_POST = do_HEAD = do_OPTIONS = do_PUT = do_DELETE = do_PATCH = _obsluz


ThreadingHTTPServer(("127.0.0.1", PORT), Atrapa).serve_forever()
