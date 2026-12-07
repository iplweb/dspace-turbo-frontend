"""Cache stron (turbo/cache.py, turbo/magazyn.py): skompresowane bajty bez pickle."""

import gzip
import os

import brotli
import pytest
from django.http import HttpResponse
from django.test import Client, RequestFactory, override_settings

from turbo import alert, cache, magazyn, rest
from turbo.widocznosc import StanRekordu, stany_rekordow

TRESC = ("<p>Strona testowa zażółć gęślą jaźń</p>\n" * 200).encode()


@pytest.fixture(autouse=True)
def bez_komunikatu(monkeypatch):
    monkeypatch.setattr(alert, "aktywny", lambda: None)


def _widok(licznik, **naglowki):
    def widok(request):
        licznik.append(1)
        odp = HttpResponse(TRESC, content_type="text/html; charset=utf-8")
        for nazwa, wartosc in naglowki.items():
            odp[nazwa.replace("_", "-")] = wartosc
        odp.turbo_odslona = ("abc-uuid", "community")
        return odp

    return cache.cache_strony(lambda request: "stan", ttl=60, max_age=30)(widok)


def _zadanie(metoda="get", kodowanie="br, gzip", **extra):
    z = getattr(RequestFactory(), metoda)(
        "/strona", HTTP_ACCEPT_ENCODING=kodowanie, **extra
    )
    z.LANGUAGE_CODE = "en"
    return z


def _rozpakuj(odp):
    kodowanie = odp.get("Content-Encoding")
    if kodowanie == "br":
        return brotli.decompress(odp.content)
    if kodowanie == "gzip":
        return gzip.decompress(odp.content)
    assert kodowanie is None
    return odp.content


@pytest.mark.parametrize(
    "naglowek, kodowanie",
    [
        ("br, gzip", "br"),
        ("gzip, deflate, br, zstd", "br"),
        ("gzip", "gzip"),
        ("br;q=0, gzip", "gzip"),
        ("BR;q=0.5", "br"),
        ("x-gzip", "gzip"),
        ("*", "br"),
        ("*;q=0, gzip", "gzip"),
        ("identity", ""),
        ("deflate", ""),
        ("", ""),
        (None, ""),
        ("br;q=zle", ""),
    ],
)
def test_wybor_kodowania(naglowek, kodowanie):
    assert cache.akceptowane(naglowek) == kodowanie


VARY = ["Cookie", "Accept-Language", "HX-Request"]


def _vary(odp):
    return [v.strip() for v in odp["Vary"].split(",")]


@pytest.mark.parametrize(
    "kodowanie, oczekiwane",
    [("br, gzip", "br"), ("gzip", "gzip"), ("identity", None), ("", None)],
)
def test_chybienie_i_trafienie_w_kazdym_kodowaniu(kodowanie, oczekiwane):
    licznik = []
    widok = _widok(licznik, Link='<https://x.test/a>; rel="cite-as"')
    with override_settings(TURBO_CACHE=True):
        pierwsza = widok(_zadanie(kodowanie=kodowanie))
        druga = widok(_zadanie(kodowanie=kodowanie))
    assert len(licznik) == 1
    assert pierwsza["X-Turbo-Cache"] == "miss" and druga["X-Turbo-Cache"] == "hit"
    for odp in (pierwsza, druga):
        assert odp.status_code == 200
        assert odp.get("Content-Encoding") == oczekiwane
        assert _rozpakuj(odp) == TRESC
        assert odp["Content-Type"] == "text/html; charset=utf-8"
        assert odp["Link"] == '<https://x.test/a>; rel="cite-as"'
        assert odp["Cache-Control"] == (
            "public, max-age=30, stale-while-revalidate=300"
        )
        assert cache.ODSLONA not in odp
        assert odp.turbo_odslona == ("abc-uuid", "community")
        # Jak GZipMiddleware: skompresowana ma słaby ETag i Vary: Accept-Encoding;
        # bez kompresji Vary uzupełnia samo middleware (test przez stos niżej).
        if oczekiwane:
            assert _vary(odp) == [*VARY, "Accept-Encoding"]
            assert odp["ETag"].startswith('W/"')
        else:
            assert _vary(odp) == VARY
            assert odp["ETag"].startswith('"')
    assert dict(pierwsza.items()) | {"X-Turbo-Cache": "hit"} == dict(druga.items())


def test_inne_kodowanie_z_tego_samego_wpisu():
    licznik = []
    widok = _widok(licznik)
    with override_settings(TURBO_CACHE=True):
        br = widok(_zadanie(kodowanie="br"))
        gz = widok(_zadanie(kodowanie="gzip"))
        bez = widok(_zadanie(kodowanie=""))
    assert len(licznik) == 1
    assert [o["X-Turbo-Cache"] for o in (br, gz, bez)] == ["miss", "hit", "hit"]
    assert len(br.content) < len(gz.content) < len(bez.content)
    assert _rozpakuj(br) == _rozpakuj(gz) == bez.content == TRESC
    assert br["ETag"] == gz["ETag"] == "W/" + bez["ETag"]


@pytest.mark.parametrize("trafienie", [False, True])
def test_304_jak_dotad(trafienie):
    widok = _widok([])
    with override_settings(TURBO_CACHE=True):
        etag = widok(_zadanie(kodowanie="identity"))["ETag"]
        if not trafienie:
            magazyn.magazyn().wyczysc()
        odp = widok(_zadanie(HTTP_IF_NONE_MATCH="W/" + etag))
    assert odp.status_code == 304 and odp.content == b""
    # Mocny ETag i Vary widoku, bez X-Turbo-Cache — jak przed zmianą
    # (get_conditional_response przed GZipMiddleware). Z celem odsłony:
    # Angular liczy każde wyświetlenie, także z pamięci przeglądarki.
    assert odp["ETag"] == etag and _vary(odp) == VARY
    assert "X-Turbo-Cache" not in odp
    assert getattr(odp, "turbo_odslona", None) is not None


@pytest.mark.parametrize(
    "tresc",
    [b"krotka", os.urandom(5000)],
    ids=["ponizej-200-B", "nie-do-skompresowania"],
)
def test_bez_kompresji_gdy_gzip_middleware_by_nie_kompresowal(tresc):
    licznik = []

    def widok(request):
        licznik.append(1)
        return HttpResponse(tresc, content_type="application/octet-stream")

    w = cache.cache_strony(lambda request: "stan", ttl=60)(widok)
    with override_settings(TURBO_CACHE=True):
        w(_zadanie())
        odp = w(_zadanie())
    assert len(licznik) == 1 and odp["X-Turbo-Cache"] == "hit"
    assert odp.content == tresc and "Content-Encoding" not in odp
    assert odp["ETag"].startswith('"') and _vary(odp) == VARY


def test_head():
    licznik = []
    widok = _widok(licznik, X_Wlasny="tak")
    with override_settings(TURBO_CACHE=True):
        widok(_zadanie("head"))
        odp = widok(_zadanie("head"))
    assert len(licznik) == 1
    assert odp["X-Turbo-Cache"] == "hit" and odp["X-Wlasny"] == "tak"
    assert odp["Content-Encoding"] == "br"


def test_odslona_rekordu_napis():
    def widok(request):
        odp = HttpResponse("x" * 300)
        odp.turbo_odslona = "uuid-rekordu"
        return odp

    w = cache.cache_strony(lambda request: "stan", ttl=60)(widok)
    with override_settings(TURBO_CACHE=True):
        w(_zadanie())
        assert w(_zadanie()).turbo_odslona == "uuid-rekordu"


def test_bez_odslony_bez_atrybutu():
    w = cache.cache_strony(lambda request: "stan", ttl=60)(
        lambda request: HttpResponse("x")
    )
    with override_settings(TURBO_CACHE=True):
        w(_zadanie())
        odp = w(_zadanie())
    assert odp["X-Turbo-Cache"] == "hit" and not hasattr(odp, "turbo_odslona")


@pytest.mark.parametrize(
    "odpowiedz",
    [
        lambda: HttpResponse("nie ma", status=404),
        lambda: _z_ciasteczkiem(),
    ],
    ids=["404", "ciasteczko"],
)
def test_nie_zapisuje(odpowiedz):
    licznik = []

    def widok(request):
        licznik.append(1)
        return odpowiedz()

    w = cache.cache_strony(lambda request: "stan", ttl=60)(widok)
    with override_settings(TURBO_CACHE=True):
        w(_zadanie())
        odp = w(_zadanie())
    assert len(licznik) == 2 and "X-Turbo-Cache" not in odp


def _z_ciasteczkiem():
    odp = HttpResponse("x")
    odp.set_cookie("osobiste", "1")
    return odp


def test_wpis_innej_wersji_formatu_to_chybienie():
    licznik = []
    widok = _widok(licznik)
    with override_settings(TURBO_CACHE=True):
        widok(_zadanie())
        m = magazyn.magazyn()
        for klucz, (wygasa, dane) in list(m._wpisy.items()):
            m._wpisy[klucz] = (wygasa, bytes([cache.WERSJA + 1]) + dane[1:])
        assert widok(_zadanie())["X-Turbo-Cache"] == "miss"
    assert len(licznik) == 2


def test_za_duza_strona_nie_trafia_do_magazynu(monkeypatch):
    monkeypatch.setattr(magazyn, "MAKS_WPISU", 100)
    licznik = []
    widok = _widok(licznik)
    with override_settings(TURBO_CACHE=True):
        assert widok(_zadanie())["X-Turbo-Cache"] == "miss"
        odp = widok(_zadanie())
    assert odp["X-Turbo-Cache"] == "miss" and _rozpakuj(odp) == TRESC


def test_magazyn_lokalny_lru_i_ttl(monkeypatch):
    m = magazyn.Lokalny(maks_wpisow=2, maks_bajtow=10)
    m.zapisz("a", b"1234", 60)
    m.zapisz("b", b"5678", 60)
    assert m.pobierz("a") == b"1234"  # "a" świeższe niż "b"
    m.zapisz("c", b"90", 60)
    assert m.pobierz("b") is None and m.pobierz("a") == b"1234"
    m.zapisz("d", b"123456", 60)  # limit bajtów: wypada najstarsze "c"
    assert m.pobierz("c") is None and m.pobierz("d") == b"123456"
    m.zapisz("f", b"1", 60)
    assert m.pobierz("a") is None and m._bajty == 7
    m.zapisz("e", b"x", -1)
    assert m.pobierz("e") is None


def test_niedostepny_redis_to_chybienie(caplog):
    m = magazyn.Redis("redis://127.0.0.1:1/0")
    assert m.pobierz("turbo:strona:x") is None
    m.zapisz("turbo:strona:x", b"dane", 60)
    assert "Redis: odczyt" in caplog.text and "Redis: zapis" in caplog.text


def test_niedostepny_memcached_to_chybienie(caplog):
    m = magazyn.Memcached(["127.0.0.1:1"])
    assert m.pobierz("turbo:strona:x") is None
    m.zapisz("turbo:strona:x", b"dane", 60)
    assert "memcached: odczyt" in caplog.text


@pytest.mark.parametrize(
    "zmienna", ["TURBO_TEST_REDIS_URL", "TURBO_TEST_MEMCACHED_URL"]
)
def test_zywy_magazyn(zmienna):
    """Opcjonalnie: prawdziwy Redis / memcached, np. redis://127.0.0.1:6390/15."""
    if not (url := os.environ.get(zmienna)):
        pytest.skip(f"brak {zmienna}")
    with override_settings(TURBO_CACHE=True, TURBO_CACHE_URL=url):
        m = magazyn.magazyn()
        assert not isinstance(m, magazyn.Lokalny)
        m.zapisz("turbo:test:bajty", b"\x00\xff" * 1000, 60)
        assert m.pobierz("turbo:test:bajty") == b"\x00\xff" * 1000
        # Stan inny przy każdym przebiegu: wpis z poprzedniego nie przeszkadza.
        stan = os.urandom(8).hex()
        w = cache.cache_strony(lambda request: stan, ttl=60)(
            lambda request: HttpResponse(TRESC)
        )
        assert w(_zadanie())["X-Turbo-Cache"] == "miss"
        odp = w(_zadanie(kodowanie="gzip"))
    assert odp["X-Turbo-Cache"] == "hit" and _rozpakuj(odp) == TRESC


# --- na prawdziwej bazie: strona rekordu przez cały stos middleware -----------


def _sciezka_rekordu(klient):
    uuid = next(u for u, s in stany_rekordow().items() if s == StanRekordu.PUBLICZNY)
    return klient.get(f"/items/{uuid}", follow=True).request["PATH_INFO"]


USTAWIENIA_STOSU = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": True,
    "TURBO_PANEL_URL": "https://panel.test",
}


@pytest.fixture
def odslony(monkeypatch):
    wyslane = []
    monkeypatch.setattr(
        rest,
        "zarejestruj_odslone",
        lambda request, cel, typ="item", referer=None: wyslane.append(str(cel)),
    )
    return wyslane


KLIENCI = {
    "br": "gzip, deflate, br, zstd",
    "gzip": "gzip, deflate",
    "bez": "identity",
}


@pytest.mark.parametrize("klient_ae", KLIENCI)
def test_strona_rekordu_trafienie_jak_chybienie_i_jak_bez_cache(klient_ae, odslony):
    ae = KLIENCI[klient_ae]
    with override_settings(**USTAWIENIA_STOSU, TURBO_CACHE=True):
        klient = Client()
        sciezka = _sciezka_rekordu(klient)
        magazyn.magazyn().wyczysc()
        odslony.clear()
        chyb = klient.get(sciezka, HTTP_ACCEPT_ENCODING=ae)
        traf = klient.get(sciezka, HTTP_ACCEPT_ENCODING=ae)
        glowa = klient.head(sciezka, HTTP_ACCEPT_ENCODING=ae)
        nie_zm = klient.get(
            sciezka, HTTP_ACCEPT_ENCODING=ae, HTTP_IF_NONE_MATCH=traf["ETag"]
        )
    z_cache = list(odslony)
    with override_settings(**USTAWIENIA_STOSU, TURBO_CACHE=False):
        bez_cache = Client().get(sciezka, HTTP_ACCEPT_ENCODING=ae)
    assert (chyb["X-Turbo-Cache"], traf["X-Turbo-Cache"]) == ("miss", "hit")
    # Trafienie = chybienie, co do bajtu i nagłówka.
    assert traf.content == chyb.content
    assert dict(chyb.items()) | {"X-Turbo-Cache": "hit"} == dict(traf.items())
    # HEAD: te same nagłówki, bez treści.
    assert glowa.content == b"" and dict(glowa.items()) == dict(traf.items())
    # Względem strony spoza cache: ta sama treść i nagłówki widoku/middleware;
    # cache dokłada ETag, Cache-Control i Vary (jak dotąd), br zamiast gzip.
    assert _rozpakuj(traf) == _rozpakuj(bez_cache)
    dokladane = {"etag", "cache-control", "vary", "x-turbo-cache"}
    for naglowek, wartosc in bez_cache.items():
        if naglowek.lower() in dokladane | {"content-encoding", "content-length"}:
            continue
        assert traf[naglowek] == wartosc, naglowek
    assert {n.lower() for n in traf.headers} - {
        n.lower() for n in bez_cache.headers
    } <= dokladane | {"content-encoding"}
    assert "Link" in traf and int(traf["Content-Length"]) == len(traf.content)
    assert _vary(traf) == [*VARY, "Accept-Encoding"]
    if klient_ae == "bez":
        assert "Content-Encoding" not in traf and traf["ETag"].startswith('"')
    else:
        assert traf["Content-Encoding"] == klient_ae
        assert traf["ETag"].startswith('W/"')
    assert nie_zm.status_code == 304 and nie_zm.content == b""
    # Odsłona przy chybieniu, trafieniu i 304 (Angular liczy każde
    # wyświetlenie), nie przy HEAD.
    assert len(z_cache) == 3 and len(set(z_cache)) == 1


def test_cache_django_na_memcached_nie_rozlacza_po_zadaniu(monkeypatch):
    c = magazyn.PyMemcacheTrwaly(["127.0.0.1:1"], {})
    rozlaczenia = []
    monkeypatch.setattr(
        type(c._cache), "disconnect_all", lambda self: rozlaczenia.append(1)
    )
    c.close()
    assert rozlaczenia == []
