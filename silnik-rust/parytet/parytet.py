"""Parytet HTTP: silnik (przed Turbo) vs samo Turbo vs REST DSpace'a.

Te same adresy × kombinacje nagłówków do dwóch stanowisk, które dzielą
jeden Redis/memcached:

- silnik  (:8350) → Turbo za silnikiem (:8351, atrapa REST-u :8363),
- Turbo sam (:8352, atrapa REST-u :8362),

i porównanie: status, nagłówki (bez Date/Server/Connection/Transfer-Encoding),
treść po rozpakowaniu, odsłony zapisane przez atrapy REST-u (viewevents).
Dla /signposting/* trzecia strona: REST DSpace'a (status, Content-Type,
treść, nagłówki CORS).

    .venv/bin/python -I silnik-rust/parytet/parytet.py [--szybko]

Stanowisko: silnik-rust/stanowisko.sh (README). Kod wyjścia 1 = różnice.
"""

import argparse
import collections
import json
import os
import re
import sys
import time
from pathlib import Path

import httpx

KORZEN = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KORZEN))

POMIJANE = {"date", "server", "connection", "transfer-encoding", "keep-alive"}
# Znacznik odsłony (signing.dumps z czasem) — inny w każdym renderze.
# Błędy REST-u (Spring) mają znacznik czasu.
ZNACZNIK = re.compile(rb'name="turbo-odslona" content="[^"]*"|"timestamp":"[^"]*"')


def django():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "turbo_site.settings")
    import django as d

    d.setup()


def adresy_z_bazy(ile):
    """Rekordy publiczne (różne typy encji), zastrzeżone, nieistniejący."""
    from turbo.baza import wiersze
    from turbo.rekord import sciezka_rekordu
    from turbo.widocznosc import stan_rekordu_sql

    sql = f"""
        select i.uuid, {stan_rekordu_sql("i")} as stan,
               (select v.text_value from metadatavalue v
                  join metadatafieldregistry f using (metadata_field_id)
                  join metadataschemaregistry s using (metadata_schema_id)
                 where v.dspace_object_id = i.uuid and s.short_id = 'dspace'
                   and f.element = 'entity' and f.qualifier = 'type'
                 order by v.place limit 1) as typ,
               (select count(*) from item2bundle ib
                  join bundle2bitstream bb using (bundle_id)
                 where ib.item_id = i.uuid) as pliki
          from item i order by i.uuid
    """
    rekordy = wiersze(sql)
    publiczne = [r for r in rekordy if r[1] == "publiczny"]
    # Różne typy encji i rekordy z plikami na początku.
    publiczne.sort(key=lambda r: (-(r[3] > 0), r[2] or ""))
    wybrane, typy = [], collections.Counter()
    for r in publiczne:
        if typy[r[2]] < max(2, ile // 6) and len(wybrane) < ile:
            wybrane.append(r)
            typy[r[2]] += 1
    inne = [r for r in rekordy if r[1] != "publiczny"][:3]
    strony = []
    for uuid, _, typ, _ in wybrane:
        s = sciezka_rekordu(str(uuid), typ)
        strony += [s, s + "/full"]
    strony.append(sciezka_rekordu(str(wybrane[0][0]), wybrane[0][2]) + "?x=1&y=%C5%BC")
    if wybrane[0][2]:
        strony.append(f"/items/{wybrane[0][0]}")  # 301 na /entities/...
    strony += [sciezka_rekordu(str(r[0]), r[2]) for r in inne]
    strony += [
        "/items/00000000-0000-0000-0000-000000000000",
        "/items/nie-ma-takiego-adresu",
        "/items/" + str(wybrane[0][0]).upper(),
    ]
    sp = [str(r[0]) for r in wybrane[:6]] + [str(r[0]) for r in inne[:2]]
    pliki = wiersze(
        "select bb.bitstream_id from item2bundle ib join bundle2bitstream bb "
        "using (bundle_id) where ib.item_id = %s limit 1",
        [next(r[0] for r in wybrane if r[3] > 0)],
    )
    sygnaly = []
    for u in sp:
        sygnaly += [
            f"/signposting/links/{u}",
            f"/signposting/linksets/{u}",
            f"/signposting/linksets/{u}/json",
        ]
    sygnaly += [
        f"/signposting/linksets/{sp[0].upper()}/json",
        f"/signposting/describedby/{sp[0]}",
        f"/signposting/links/{pliki[0][0]}" if pliki else "/signposting/links/x",
        "/signposting/links/00000000-0000-0000-0000-000000000000",
        "/signposting/linksets/00000000-0000-0000-0000-000000000000/json",
        "/signposting",
        "/signposting/nieznane",
    ]
    reszta = [
        "/home",
        "/robots.txt",
        "/search?query=test",
        "/items/version/1",
        "/__turbo__/zdrowie",
        "/nie-ma-takiej-strony",
        "/static/turbo/nie-ma.css",
    ]
    return strony, sygnaly, reszta


# Kombinacje nagłówków dla stron rekordów: (nazwa, nagłówki, metoda).
def kombinacje_stron(pelne):
    br = {"Accept-Encoding": "gzip, deflate, br, zstd"}
    k = [
        ("br", br, "GET"),
        ("gzip", {"Accept-Encoding": "gzip"}, "GET"),
        ("identity", {}, "GET"),
        ("pl-accept", {**br, "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8"}, "GET"),
        ("pl-ciasteczko", {**br, "Cookie": "dsLanguage=pl; inne=1"}, "GET"),
        ("ciemny", {**br, "Cookie": "dsColorScheme=dark"}, "GET"),
        ("ciemny-pl-identity", {"Cookie": "dsColorScheme=dark; dsLanguage=pl"}, "GET"),
        ("head-br", br, "HEAD"),
        ("head-identity", {}, "HEAD"),
        ("htmx", {**br, "HX-Request": "true"}, "GET"),
        ("prefetch", {**br, "Sec-Purpose": "prefetch;prerender"}, "GET"),
        (
            "referer-ua",
            {**br, "Referer": "https://example.org/x", "User-Agent": "Robot/1.0"},
            "GET",
        ),
        ("gzip-q0", {"Accept-Encoding": "gzip;q=0, deflate"}, "GET"),
        ("de-accept", {**br, "Accept-Language": "de-DE,de;q=0.9"}, "GET"),
        ("zly-host", {**br, "Host": "zly.example.org"}, "GET"),
        ("xff", {**br, "X-Forwarded-For": "203.0.113.9"}, "GET"),
    ]
    return k if pelne else k[:6]


def kombinacje_signpostingu():
    return [
        ("domyslne", {}, "GET"),
        ("linkset", {"Accept": "application/linkset"}, "GET"),
        ("linkset-json", {"Accept": "application/linkset+json"}, "GET"),
        ("json", {"Accept": "application/json"}, "GET"),
        ("hal", {"Accept": "application/hal+json"}, "GET"),
        ("html", {"Accept": "text/html"}, "GET"),
        ("gzip", {"Accept-Encoding": "gzip"}, "GET"),
        ("origin", {"Origin": "https://example.org"}, "GET"),
        ("head", {}, "HEAD"),
        ("post", {}, "POST"),
        (
            "options-cors",
            {"Origin": "https://example.org", "Access-Control-Request-Method": "GET"},
            "OPTIONS",
        ),
        ("pl", {"Accept-Language": "pl"}, "GET"),
    ]


def tresc(odp):
    """Treść po rozpakowaniu (httpx sam zdejmuje br/gzip)."""
    return odp.content


def naglowki(odp, bez_dlugosci=False):
    wynik = collections.defaultdict(list)
    for k, v in odp.headers.multi_items():
        k = k.lower()
        if k in POMIJANE or (bez_dlugosci and k == "content-length"):
            continue
        wynik[k].append(v)
    return dict(wynik)


def zadanie(klient, baza, metoda, adres, h):
    # Ten sam Host po obu stronach (adresy bezwzględne w treści zależą od niego).
    z = klient.build_request(metoda, baza + adres, headers={"Host": "localhost", **h})
    # httpx dokłada Accept-Encoding sam; bez niego w kombinacji = klient bez kompresji.
    if not any(k.lower() == "accept-encoding" for k in h):
        del z.headers["accept-encoding"]
    return klient.send(z)


# Znane, świadome różnice: (nagłówek, status, silnik, Turbo).
# hyper nie wysyła Content-Length przy 304 (RFC 9110 15.4.5: wolno tylko
# długość, jaką miałaby 200); gunicorn/Django wysyłają „0”.
ZNANE = {("content-length", 304, None, ("0",))}
znane = collections.Counter()


def porownaj(nazwa, a, b, roznice, sygnal=False):
    """a = silnik, b = Turbo sam."""
    r = []
    if a.status_code != b.status_code:
        r.append(f"status {a.status_code} vs {b.status_code}")
    # gzip Django ma losową nazwę pliku (BREACH): długość bywa różna.
    # To samo przy stronach kompresowanych w locie (404, chybienie: inny znacznik
    # odsłony w treści) — porównujemy wtedy treść po rozpakowaniu.
    bez = a.headers.get("content-encoding") == "gzip" or (
        a.headers.get("content-encoding") == "br"
        and a.headers.get("x-turbo-cache") != "hit"
    )
    na, nb = naglowki(a, bez), naglowki(b, bez)
    for k in sorted(set(na) | set(nb)):
        if na.get(k) != nb.get(k):
            if (
                k,
                a.status_code,
                *[tuple(x) if x else None for x in (na.get(k), nb.get(k))],
            ) in ZNANE:
                znane[k] += 1
                continue
            r.append(f"{k}: {na.get(k)} vs {nb.get(k)}")
    ta, tb = ZNACZNIK.sub(b"", tresc(a)), ZNACZNIK.sub(b"", tresc(b))
    if ta != tb:
        r.append(f"treść różna ({len(ta)} vs {len(tb)} B)")
    if r:
        roznice.append((nazwa, r))
    return not r


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--silnik", default="http://127.0.0.1:8350")
    p.add_argument("--python", default="http://127.0.0.1:8352")
    p.add_argument(
        "--rest",
        default=os.environ.get("REST_PRAWDZIWY", "http://localhost:8088/server"),
    )
    p.add_argument("--atrapa-silnik", default="http://127.0.0.1:8363")
    p.add_argument("--atrapa-python", default="http://127.0.0.1:8362")
    p.add_argument("--rekordy", type=int, default=12)
    p.add_argument(
        "--oproznij", default="", help="polecenie czyszczące cache (chybienia)"
    )
    p.add_argument("--szybko", action="store_true", help="mniej kombinacji")
    a = p.parse_args()

    django()
    strony, sygnaly, reszta = adresy_z_bazy(a.rekordy)
    klient = httpx.Client(timeout=30, follow_redirects=False)
    for atrapa in (a.atrapa_silnik, a.atrapa_python):
        klient.delete(atrapa + "/__odslony")
    roznice = []
    liczniki = collections.Counter()

    def para(nazwa, metoda, adres, h, sygnal=False, rozgrzej=True):
        # Turbo sam najpierw (HEAD zapisuje stronę w cache bez odsłony),
        # potem silnik i Turbo — oba trafiają w ten sam wpis.
        if rozgrzej:
            zadanie(
                klient,
                a.python,
                "HEAD",
                adres,
                {k: v for k, v in h.items() if k not in ("User-Agent",)},
            )
        s = zadanie(klient, a.silnik, metoda, adres, h)
        t = zadanie(klient, a.python, metoda, adres, h)
        liczniki["porównania"] += 1
        if "server" not in s.headers:
            liczniki["obsłużone przez silnik"] += 1
        porownaj(nazwa, s, t, roznice, sygnal)
        return s, t

    # 1. Strony rekordów: trafienia, w tym 304.
    nr = 0
    for adres in strony:
        for nazwa, h, metoda in kombinacje_stron(not a.szybko):
            nr += 1
            h = {"User-Agent": f"parytet/{nr}", **h}
            s, _ = para(f"{metoda} {adres} [{nazwa}]", metoda, adres, h)
            if nazwa in ("br", "identity") and s.headers.get("etag"):
                etag = s.headers["etag"]
                for wariant, inm in (
                    ("inm", etag),
                    ("inm-slaby", "W/" + etag.removeprefix("W/")),
                    ("inm-inny", '"inny"'),
                    ("inm-gwiazdka", "*"),
                ):
                    nr += 1
                    h2 = {**h, "User-Agent": f"parytet/{nr}", "If-None-Match": inm}
                    para(f"{metoda} {adres} [{nazwa}+{wariant}]", metoda, adres, h2)

    # 2. Chybienia: pusty cache, silnik przekazuje do Turbo.
    if a.oproznij:
        for adres in strony[:4]:
            for nazwa, h, metoda in kombinacje_stron(False)[:3]:
                nr += 1
                h = {"User-Agent": f"parytet/{nr}", **h}
                os.system(a.oproznij)
                t = zadanie(klient, a.python, metoda, adres, h)
                os.system(a.oproznij)
                s = zadanie(klient, a.silnik, metoda, adres, h)
                liczniki["porównania (chybienia)"] += 1
                porownaj(f"chybienie {metoda} {adres} [{nazwa}]", s, t, roznice)

    # 3. Signposting: silnik vs Turbo vs REST.
    trzy = collections.Counter()
    for adres in sygnaly:
        for nazwa, h, metoda in kombinacje_signpostingu():
            s, t = para(
                f"{metoda} {adres} [{nazwa}]",
                metoda,
                adres,
                h,
                sygnal=True,
                rozgrzej=False,
            )
            r = zadanie(klient, a.rest, metoda, adres, h)
            trzy["porównania z REST"] += 1
            rr = []
            if r.status_code != s.status_code:
                rr.append(f"status silnik {s.status_code}, REST {r.status_code}")
            elif s.status_code < 300:
                if ZNACZNIK.sub(b"", tresc(r)) != ZNACZNIK.sub(b"", tresc(s)):
                    rr.append("treść inna niż w REST")
                ct = lambda o: (
                    (o.headers.get("content-type") or "").replace(" ", "").lower()
                )
                if ct(r) != ct(s):
                    rr.append(f"Content-Type silnik {ct(s)}, REST {ct(r)}")
                for k in (
                    "access-control-allow-origin",
                    "access-control-allow-methods",
                    "cache-control",
                ):
                    if r.headers.get(k) != s.headers.get(k):
                        rr.append(
                            f"{k}: silnik {s.headers.get(k)}, REST {r.headers.get(k)}"
                        )
            if rr:
                roznice.append((f"REST {metoda} {adres} [{nazwa}]", rr))

    # 4. Reszta: zwykłe przekazanie do Turbo.
    for adres in reszta:
        for nazwa, h, metoda in (
            ("br", {"Accept-Encoding": "br"}, "GET"),
            ("head", {}, "HEAD"),
            ("post", {}, "POST"),
        ):
            zadanie(klient, a.python, metoda, adres, h)  # cache stron (home, search)
            s = zadanie(klient, a.silnik, metoda, adres, h)
            t = zadanie(klient, a.python, metoda, adres, h)
            liczniki["porównania"] += 1
            porownaj(f"{metoda} {adres} [{nazwa}]", s, t, roznice)

    # 5. Odsłony (async w obu): te same cele, IP, agent, referer.
    time.sleep(3)
    od = {}
    for strona, atrapa in (("silnik", a.atrapa_silnik), ("python", a.atrapa_python)):
        od[strona] = collections.Counter(
            json.dumps(o, sort_keys=True)
            for o in klient.get(atrapa + "/__odslony").json()
        )
    if od["silnik"] != od["python"]:
        roznice.append(
            (
                "odsłony",
                [
                    f"tylko silnik: {list((od['silnik'] - od['python']).elements())[:5]}",
                    f"tylko Turbo: {list((od['python'] - od['silnik']).elements())[:5]}",
                ],
            )
        )

    print(
        f"adresy: {len(strony)} stron rekordów, {len(sygnaly)} Signposting, {len(reszta)} inne"
    )
    for k, v in {**liczniki, **trzy}.items():
        print(f"{k}: {v}")
    print(
        f"odsłony: silnik {sum(od['silnik'].values())}, Turbo {sum(od['python'].values())}"
    )
    for k, v in znane.items():
        print(f"znana różnica {k} (304 bez Content-Length w silniku): {v}")
    print(f"różnice: {len(roznice)}")
    for nazwa, r in roznice:
        print(f"- {nazwa}")
        for x in r:
            print(f"    {x[:300]}")
    return 1 if roznice else 0


if __name__ == "__main__":
    sys.exit(main())
