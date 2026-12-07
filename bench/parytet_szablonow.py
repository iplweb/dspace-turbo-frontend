"""Parytet szablonów: zrzut HTML wielu adresów i porównanie dwóch zrzutów.

Służy do sprawdzenia, że zmiana silnika szablonów (Django → Jinja2) nie zmienia
stron. Uruchamia widoki w procesie (``django.test.Client``), bez cache stron i
bez wysyłania odsłon do DSpace'a; nic nie zapisuje w bazie.

    # zrzut (z katalogu drzewa, którego wersję zrzucamy; .env jak w make test)
    uv run python bench/parytet_szablonow.py zapisz /tmp/przed
    # ten sam zestaw adresów w innej wersji
    uv run python bench/parytet_szablonow.py zapisz /tmp/po --adresy /tmp/przed/adresy.json
    # porównanie
    uv run python bench/parytet_szablonow.py porownaj /tmp/przed /tmp/po
    # szablony z kontekstami z tests/test_szablony.py (gałęzie bez danych demo)
    uv run python bench/parytet_szablonow.py szablony /tmp/szablony-po

Konfiguracja przez zmienne środowiskowe ustawiane przed uruchomieniem, np.
motyw (``TURBO_MOTYW=motywy/przyklad``) albo katalog witryny z logo i banerem
(``TURBO_SITE_DIR=…``, ``TURBO_THEME_PICKER=1``). ``PARYTET_KOMUNIKAT=1``
podstawia komunikat systemowy z odliczaniem (stałe wartości).

Warianty każdego adresu: ``en`` (domyślny), ``pl`` (ciasteczko dsLanguage),
``ciemny`` (dsColorScheme=dark), ``htmx`` (nagłówek HX-Request) oraz, przy
TURBO_THEME_PICKER=1, ``zestaw-<id>`` (ciasteczko turboTheme).

Z wtyczkami (``TURBO_WTYCZKI=…``) zrzut obejmuje też ich adresy (cytowania,
kanały, llms.txt, Markdown rekordów) i fragmenty w slotach.
"""

import argparse
import difflib
import hashlib
import html
import json
import os
import re
import sys
import time
from collections import Counter, deque
from pathlib import Path

DRZEWO = Path.cwd()
sys.path.insert(0, str(DRZEWO))


def _wczytaj_env():
    plik = DRZEWO / ".env"
    if not plik.exists():
        return
    for linia in plik.read_text().splitlines():
        linia = linia.strip()
        if not linia or linia.startswith("#") or "=" not in linia:
            continue
        klucz, wartosc = linia.split("=", 1)
        os.environ.setdefault(klucz.strip(), wartosc.strip().strip("'\""))


def _django():
    _wczytaj_env()
    os.environ["TURBO_DEBUG"] = "0"
    os.environ["TURBO_CACHE"] = "0"
    # Statystyki włączone, żeby strony miały znacznik odsłony (meta), ale
    # wysyłka odsłon jest niżej podmieniona na nic.
    os.environ["TURBO_STATYSTYKI"] = "1"
    os.environ["DJANGO_SETTINGS_MODULE"] = "turbo_site.settings"
    import django

    django.setup()
    from django.conf import settings

    settings.ALLOWED_HOSTS = ["testserver"]

    from turbo import alert, rest, spekulacje

    rest.zarejestruj_odslone = lambda *a, **k: None
    # Signposting (nagłówek Link) nie trafia do HTML, a kosztuje żądanie REST.
    rest.naglowek_link = lambda *a, **k: None
    # Podpis znacznika zawiera czas: w zrzucie stała wartość.
    spekulacje.znacznik_odslony = lambda cel, typ="item": f"znacznik:{typ}:{cel}"
    if os.environ.get("PARYTET_KOMUNIKAT") == "1":
        from datetime import UTC, datetime

        komunikat = alert.Komunikat(
            id=1,
            tresc='<p>Planned <strong>maintenance</strong> &amp; "tests"</p>',
            odliczanie_do=datetime(2099, 1, 2, 3, 4, tzinfo=UTC),
        )
        alert.aktywny = lambda: komunikat
        alert.Komunikat.pozostalo = lambda self, teraz=None: (2, 3, 4)


# --- adresy ------------------------------------------------------------------

POMIJANE = re.compile(
    r"^/(bitstreams|bitstream|static|__turbo__/(miniatura|branding|obraz|jezyk|tryb"
    r"|zestaw|odslona)|login|handle|id|items/version|panel)\b"
)
# Ile adresów najwyżej z jednej rodziny (pierwszy człon ścieżki), żeby faset
# i stron wyszukiwania nie było nieskończenie wiele.
LIMITY = {"search": 500, "browse": 500, "statistics": 120, "news": 100}
LIMIT_KONTENEROW = 600


def _rodzina(adres):
    czlon = adres.lstrip("/").split("?")[0].split("/")[0]
    return czlon


def _ziarna():
    from turbo import solr
    from turbo.widocznosc import StanRekordu, kontenery_publiczne, stany_rekordow

    stany = stany_rekordow()
    adresy = ["/home", "/community-list", "/search", "/statistics", "/news"]
    adresy += ["/info/privacy", "/info/end-user-agreement"]
    adresy += ["/nie-ma-takiej-strony", "/items/00000000-0000-0000-0000-000000000000"]
    adresy += ["/news/nie-ma-takiej-aktualnosci", "/browse/nie-ma-indeksu"]
    for uuid, stan in sorted(stany.items()):
        if stan == StanRekordu.PUBLICZNY:
            adresy += [f"/items/{uuid}", f"/items/{uuid}/full"]
        elif stan == StanRekordu.WYCOFANY:
            adresy.append(f"/items/{uuid}")
    publiczne = sorted(u for u, s in stany.items() if s == StanRekordu.PUBLICZNY)
    adresy += [f"/statistics/items/{u}" for u in publiczne[:10]]
    kontenery = sorted(u for u, p in kontenery_publiczne().items() if p)
    for uuid in kontenery[:6]:
        adresy += [f"/statistics/communities/{uuid}", f"/statistics/collections/{uuid}"]
    for uuid in kontenery:
        # Rodzaj nieznany: jeden z adresów to 404 (strona błędu).
        adresy += [f"/communities/{uuid}", f"/collections/{uuid}"]
    for indeks in solr.konfiguracja().indeksy:
        adresy.append(f"/browse/{indeks}")
    adresy += [
        "/search?query=dengue",
        "/search?query=a&spc.page=2",
        "/search?query=zzzqqqxxx",
        '/search?query="health"&spc.sf=dc.title&spc.sd=ASC',
        "/__turbo__/podpowiedzi?query=den",
        "/__turbo__/podpowiedzi?query=a",
        "/__turbo__/podpowiedzi?query=zzzqqq",
        "/__turbo__/podpowiedzi?query=<b>&",
        "/news?page=2",
        "/news?page=99",
    ]
    # Adresy wtyczek (TURBO_WTYCZKI); bez wtyczek to 404 albo panel.
    adresy += ["/__turbo__/przyklad/", "/llms.txt", "/__turbo__/kanaly/atom"]
    adresy += ["/__turbo__/kanaly/rss", "/__turbo__/kanaly/eksport.csv?query=dengue"]
    for uuid in publiczne[:15]:
        adresy += [f"/__turbo__/cytowania/{uuid}", f"/items/{uuid}.md"]
    return adresy


def _linki(tresc):
    for href in re.findall(r'href="(/[^"]*)"', tresc):
        href = html.unescape(href)
        if href.startswith("//") or POMIJANE.match(href):
            continue
        yield href


def _zbierz(klient):
    """Ziarna + linki znalezione na stronach (BFS z limitami na rodzinę)."""
    kolejka = deque(_ziarna())
    widziane = set(kolejka)
    na_rodzine = Counter()
    adresy = []
    while kolejka:
        adres = kolejka.popleft()
        adresy.append(adres)
        odp = klient.get(adres)
        if odp.status_code in (301, 302):
            nowe = [odp["Location"]]
        elif "text/html" in odp.get("Content-Type", ""):
            nowe = list(_linki(odp.content.decode()))
        else:
            nowe = []
        for n in nowe:
            if n in widziane or not n.startswith("/"):
                continue
            rodzina = _rodzina(n)
            limit = LIMITY.get(rodzina)
            if rodzina in ("communities", "collections"):
                limit = LIMIT_KONTENEROW
            if limit is not None and na_rodzine[rodzina] >= limit:
                continue
            na_rodzine[rodzina] += 1
            widziane.add(n)
            kolejka.append(n)
    return adresy


def _warianty(adresy):
    """(wariant, adres): wszystko po angielsku i po polsku, część w innych."""
    from django.conf import settings

    wynik = [("en", a) for a in adresy] + [("pl", a) for a in adresy]
    po_rodzinie = Counter()
    for a in adresy:
        rodzina = _rodzina(a)
        po_rodzinie[rodzina] += 1
        if po_rodzinie[rodzina] <= 15:
            wynik.append(("ciemny", a))
            if rodzina in ("search", "browse", "communities", "collections"):
                wynik.append(("htmx", a))
    if settings.TURBO_THEME_PICKER:
        from turbo.wyglad import motyw as M

        wybrane = [a for a in adresy if _rodzina(a) in ("home", "search")][:3]
        wybrane += [a for a in adresy if _rodzina(a) == "entities"][:2]
        for zestaw in M.zestawy():
            wynik += [(f"zestaw-{zestaw}", a) for a in wybrane]
            wynik += [(f"zestaw-{zestaw}-ciemny", a) for a in wybrane[:1]]
    return wynik


def _zadanie(klient, wariant, adres):
    from turbo.wyglad import CIASTECZKO_TRYBU, CIASTECZKO_ZESTAWU

    klient.cookies.clear()
    naglowki = {}
    if wariant == "pl":
        klient.cookies["dsLanguage"] = "pl"
    if wariant.endswith("ciemny"):
        klient.cookies[CIASTECZKO_TRYBU] = "dark"
    if wariant == "htmx":
        naglowki["HX-Request"] = "true"
    if wariant.startswith("zestaw-"):
        klient.cookies[CIASTECZKO_ZESTAWU] = wariant.removeprefix(
            "zestaw-"
        ).removesuffix("-ciemny")
    return klient.get(adres, headers=naglowki)


def _klucz(wariant, adres):
    return hashlib.blake2b(f"{wariant} {adres}".encode(), digest_size=10).hexdigest()


def zapisz(katalog, plik_adresow):
    _django()
    from django.test import Client

    klient = Client(raise_request_exception=False)
    katalog.mkdir(parents=True, exist_ok=True)
    if plik_adresow:
        adresy = json.loads(Path(plik_adresow).read_text())
    else:
        start = time.perf_counter()
        adresy = _zbierz(klient)
        print(f"{len(adresy)} adresów ({time.perf_counter() - start:.0f} s)")
    (katalog / "adresy.json").write_text(json.dumps(adresy, indent=0))
    indeks = {}
    start = time.perf_counter()
    for wariant, adres in _warianty(adresy):
        odp = _zadanie(klient, wariant, adres)
        klucz = _klucz(wariant, adres)
        typ = odp.get("Content-Type", "")
        # Tekst (HTML, XML, Markdown, BibTeX...), bez plików binarnych.
        binarny = typ.startswith(("image/", "application/pdf", "font/"))
        tresc = b"" if binarny or getattr(odp, "streaming", False) else odp.content
        (katalog / f"{klucz}.html").write_bytes(tresc)
        indeks[klucz] = {
            "wariant": wariant,
            "adres": adres,
            "status": odp.status_code,
            "typ": typ,
            "location": odp.get("Location", ""),
        }
    (katalog / "indeks.json").write_text(json.dumps(indeks, indent=1))
    print(f"{len(indeks)} odpowiedzi w {katalog} ({time.perf_counter() - start:.0f} s)")


def szablony(katalog, plik_kontekstow):
    """Szablony z kontekstami z ``konteksty()`` (tests/test_szablony.py):
    gałęzie, których dane demo nie mają (wersje, embargo, wycofany, 500...)."""
    _django()
    import importlib.util

    from django.template.loader import render_to_string
    from django.test import RequestFactory, override_settings
    from django.utils import translation

    spec = importlib.util.spec_from_file_location("konteksty", plik_kontekstow)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    katalog.mkdir(parents=True, exist_ok=True)
    indeks = {}
    with override_settings(TURBO_APPEARANCE="dspace"):
        for szablon, lista in modul.konteksty().items():
            for i, (adres, kontekst) in enumerate(lista):
                for jezyk in ("en", "pl"):
                    with translation.override(jezyk):
                        html = render_to_string(
                            szablon, kontekst, request=RequestFactory().get(adres)
                        )
                    klucz = _klucz(jezyk, f"{szablon}#{i}")
                    (katalog / f"{klucz}.html").write_text(html)
                    indeks[klucz] = {
                        "wariant": jezyk,
                        "adres": f"{szablon}#{i}",
                        "status": 200,
                        "typ": "text/html",
                        "location": "",
                    }
    (katalog / "indeks.json").write_text(json.dumps(indeks, indent=1))
    print(f"{len(indeks)} szablonów w {katalog}")


# --- porównanie ---------------------------------------------------------------

# Ten sam znak, inna encja: Django escape'uje ' i " jako &#x27; i &quot;,
# sam MarkupSafe (Jinja2) jako &#39; i &#34;. turbo/jinja2_env.py escape'uje
# jak Django, więc takich stron ma nie być; liczone osobno, gdyby wróciły.
ENCJE = [("&#39;", "&#x27;"), ("&#34;", "&quot;")]


def normalizuj(tekst, encje=True):
    if encje:
        for z, na in ENCJE:
            tekst = tekst.replace(z, na)
    return tekst


def porownaj(a, b, pokaz):
    ia = json.loads((a / "indeks.json").read_text())
    ib = json.loads((b / "indeks.json").read_text())
    brak = sorted(set(ia) ^ set(ib))
    rozne_status = []
    tylko_encje = []
    rozne = []
    identyczne = 0
    for klucz in sorted(set(ia) & set(ib)):
        ea, eb = ia[klucz], ib[klucz]
        if (ea["status"], ea["location"]) != (eb["status"], eb["location"]):
            rozne_status.append((ea, eb))
            continue
        ta = (a / f"{klucz}.html").read_text()
        tb = (b / f"{klucz}.html").read_text()
        if ta == tb:
            identyczne += 1
            continue
        if normalizuj(ta) == normalizuj(tb):
            tylko_encje.append(ea)
            continue
        rozne.append((ea, ta, tb))
    statusy = Counter(e["status"] for e in ia.values())
    html_ow = sum(1 for e in ia.values() if "text/html" in e["typ"])
    print(f"odpowiedzi: {len(ia)} ({html_ow} HTML), statusy: {dict(statusy)}")
    print(f"adresy bez pary: {len(brak)}")
    print(f"inny status/przekierowanie: {len(rozne_status)}")
    print(f"identyczne bajt w bajt: {identyczne}")
    print(f"różne tylko encjami (&#39;/&#x27;, &#34;/&quot;): {len(tylko_encje)}")
    print(f"różne: {len(rozne)}")
    for ea, eb in rozne_status[:pokaz]:
        print(
            f"  status {ea['wariant']} {ea['adres']}: {ea['status']} {ea['location']}"
            f" → {eb['status']} {eb['location']}"
        )
    for e, ta, tb in rozne[:pokaz]:
        print(f"\n=== {e['wariant']} {e['adres']}")
        la = normalizuj(ta).replace(">", ">\n").splitlines()
        lb = normalizuj(tb).replace(">", ">\n").splitlines()
        for linia in list(difflib.unified_diff(la, lb, lineterm="", n=1))[2:40]:
            print("  " + linia[:200])
    return 1 if (brak or rozne_status or rozne) else 0


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    pod = p.add_subparsers(dest="polecenie", required=True)
    z = pod.add_parser("zapisz")
    z.add_argument("katalog", type=Path)
    z.add_argument("--adresy", help="adresy.json z wcześniejszego zrzutu")
    t = pod.add_parser("szablony")
    t.add_argument("katalog", type=Path)
    t.add_argument(
        "--konteksty",
        default=str(Path(__file__).parent.parent / "tests" / "test_szablony.py"),
    )
    c = pod.add_parser("porownaj")
    c.add_argument("a", type=Path)
    c.add_argument("b", type=Path)
    c.add_argument("--pokaz", type=int, default=10)
    arg = p.parse_args()
    if arg.polecenie == "zapisz":
        zapisz(arg.katalog, arg.adresy)
        return 0
    if arg.polecenie == "szablony":
        szablony(arg.katalog, arg.konteksty)
        return 0
    return porownaj(arg.a, arg.b, arg.pokaz)


if __name__ == "__main__":
    sys.exit(main())
