"""``/signposting/*`` w Turbo = ``/server/signposting/*`` REST-u DSpace'a.

Parytet: dla KAŻDEGO rekordu w bazie i każdego adresu, który Turbo składa
z bazy (``links``, ``linksets``, ``linksets/json``), odpowiedź Turbo ma ten
sam status, typ treści i treść co REST (JSON porównany po sparsowaniu,
``application/linkset`` po rozbiciu na linki). Rekordy niepubliczne Turbo
przekazuje REST-owi, więc i ich statusy muszą się zgadzać.

Przypadków, których nie ma w danych demo (rekord wycofany, nieodkrywalny,
zastrzeżony, plik z ``dc.type``, profil describedby), pilnują testy na
wierszach przygotowanych ręcznie — według kodu DSpace'a 10.
"""

import json
import re
import time
import uuid as uuid_mod

import httpx
import pytest
from django.conf import settings
from django.test import Client, override_settings

from turbo import rest as rest_module
from turbo import signposting, views_signposting
from turbo.widocznosc import StanRekordu, stany_rekordow, widocznosc_plikow

from .test_parytet_rest import _rownolegle

ADRESY = {
    "links": "links/{}",
    "linksets": "linksets/{}",
    "linksets/json": "linksets/{}/json",
}
ATRYBUT = re.compile(r'; ([a-z-]+)="([^"]*)" ')
LINK = re.compile(r'(?:<([^>]*)> )?((?:; [a-z-]+="[^"]*" )+)')


def linki_z_linkset(tekst):
    """``application/linkset`` → lista słowników (href + atrybuty)."""
    wynik = []
    for dopasowanie in LINK.finditer(tekst):
        link = dict(ATRYBUT.findall(dopasowanie.group(2)))
        if dopasowanie.group(1) is not None:
            link["href"] = dopasowanie.group(1)
        wynik.append(link)
    return wynik


def tresc(odpowiedz):
    if odpowiedz.streaming:
        return b"".join(odpowiedz.streaming_content)
    return odpowiedz.content


def porownywalna(rodzaj, typ, cialo):
    """Treść do porównania: JSON sparsowany, linkset rozbity na linki."""
    if not typ.startswith(("application/json", "application/linkset")):
        return cialo
    tekst = cialo.decode()
    if rodzaj == "linksets":
        return linki_z_linkset(tekst)
    return json.loads(tekst)


class Rest:
    """Anonimowe GET do ``/server/signposting/...`` z ponawianiem po 429."""

    def __init__(self):
        self.http = httpx.Client(timeout=30)

    def get(self, sciezka, **naglowki):
        adres = f"{settings.DSPACE_REST_URL}/{settings.DSPACE_SIGNPOSTING_PATH}/"
        for proba in range(8):
            odp = self.http.get(adres + sciezka, headers=naglowki)
            if odp.status_code != 429:
                return odp
            time.sleep(2**proba / 4)
        raise RuntimeError(f"REST wciąż odpowiada 429: {sciezka}")


@pytest.fixture(scope="module")
def rest_sp(rest):
    klient = Rest()
    yield klient
    klient.http.close()


@pytest.fixture
def klient():
    with override_settings(ALLOWED_HOSTS=["testserver"], TURBO_SIGNPOSTING="baza"):
        yield Client()


def _turbo(klient, sciezka, **naglowki):
    return klient.get(f"/{settings.DSPACE_SIGNPOSTING_PATH}/{sciezka}", **naglowki)


# --- parytet z REST -----------------------------------------------------------


@pytest.mark.parametrize("rodzaj", list(ADRESY))
def test_parytet_kazdego_rekordu(rest_sp, klient, rodzaj):
    stany = stany_rekordow()
    if not stany:
        pytest.skip("brak rekordów w bazie")
    sciezki = {u: ADRESY[rodzaj].format(u) for u in stany}
    z_rest = _rownolegle(rest_sp.get, list(sciezki.values()))
    rozne, z_bazy, identyczne = {}, 0, 0
    for u, sciezka in sciezki.items():
        t, r = _turbo(klient, sciezka), z_rest[sciezka]
        typ_t, typ_r = t.get("Content-Type", ""), r.headers.get("Content-Type", "")
        cialo_t = tresc(t)
        oczekiwane = (r.status_code, typ_r, porownywalna(rodzaj, typ_r, r.content))
        otrzymane = (t.status_code, typ_t, porownywalna(rodzaj, typ_t, cialo_t))
        # Błędy REST-u mają w treści znacznik czasu: tylko status i typ.
        if r.status_code != 200:
            oczekiwane, otrzymane = oczekiwane[:2], otrzymane[:2]
        if oczekiwane != otrzymane:
            rozne[u] = {"turbo": otrzymane, "rest": oczekiwane}
        if not t.streaming:
            z_bazy += 1
            # Złożone z bazy: także te same nagłówki cache co REST.
            assert t["Cache-Control"] == r.headers["Cache-Control"]
        identyczne += cialo_t == r.content
    assert rozne == {}
    publiczne = sum(s == StanRekordu.PUBLICZNY for s in stany.values())
    # Każdy publiczny rekord złożony z bazy, nie przekazany REST-owi.
    assert z_bazy == publiczne
    print(f"{rodzaj}: {len(stany)} rekordów, {z_bazy} z bazy, {identyczne} bajt w bajt")


def test_niepubliczne_jak_rest(rest_sp, klient):
    """Rekord w trakcie deponowania (anonim bez READ) i nieistniejący UUID."""
    stany = stany_rekordow()
    niepubliczne = [u for u, s in stany.items() if s != StanRekordu.PUBLICZNY][:3]
    brak = str(uuid_mod.uuid4())
    for u in [*niepubliczne, brak]:
        for wzor in ADRESY.values():
            t, r = _turbo(klient, wzor.format(u)), rest_sp.get(wzor.format(u))
            assert t.streaming, "niepubliczny rekord ma iść do REST-u"
            assert (t.status_code, t["Content-Type"]) == (
                r.status_code,
                r.headers["Content-Type"],
            )
            assert t.status_code in (401, 403, 404)


# --- przekazywanie do REST-u --------------------------------------------------


def _publiczne(ile):
    stany = stany_rekordow()
    wynik = [u for u, s in stany.items() if s == StanRekordu.PUBLICZNY][:ile]
    if not wynik:
        pytest.skip("brak publicznych rekordów")
    return wynik


def _zgodne(t, r):
    assert t.streaming
    assert t.status_code == r.status_code
    assert t.get("Content-Type") == r.headers.get("Content-Type")
    for naglowek in ("Cache-Control", "Expires", "Pragma"):
        assert t.get(naglowek) == r.headers.get(naglowek)
    assert "Set-Cookie" not in t


def test_describedby_z_rest(rest_sp, klient):
    for u in _publiczne(25):
        t, r = _turbo(klient, f"describedby/{u}"), rest_sp.get(f"describedby/{u}")
        _zgodne(t, r)
        assert r.status_code == 200
        assert tresc(t) == r.content
        assert t["Content-Type"].startswith(
            settings.DSPACE_SIGNPOSTING_DESCRIBEDBY_MIME
        )


def test_pliki_i_inne_adresy_z_rest(rest_sp, klient):
    """Linki pliku, describedby pliku, nieznany UUID, zły UUID, sam prefiks."""
    pliki = widocznosc_plikow()
    if not pliki:
        pytest.skip("brak plików")
    plik = next(iter(pliki))
    sciezki = [
        f"links/{plik}",
        f"linksets/{plik}",
        f"describedby/{plik}",
        f"describedby/{uuid_mod.uuid4()}",
        "links/nie-uuid",
        "",
    ]
    for sciezka in sciezki:
        t, r = _turbo(klient, sciezka), rest_sp.get(sciezka)
        _zgodne(t, r)
        if r.status_code == 200:
            assert tresc(t) == r.content


def test_sam_prefiks_bez_ukosnika(rest_sp, klient):
    t = klient.get(f"/{settings.DSPACE_SIGNPOSTING_PATH}")
    r = httpx.get(f"{settings.DSPACE_REST_URL}/{settings.DSPACE_SIGNPOSTING_PATH}")
    _zgodne(t, r)


@pytest.mark.parametrize(
    ("rodzaj", "accept"),
    [
        ("links", "application/hal+json"),
        ("linksets", "application/json"),
        ("linksets/json", "application/linkset"),
    ],
)
def test_inny_accept_do_rest(rest_sp, klient, rodzaj, accept):
    """Typu, którego Turbo nie składa, nie udaje: 406 albo HAL od REST-u."""
    u = _publiczne(1)[0]
    sciezka = ADRESY[rodzaj].format(u)
    t = _turbo(klient, sciezka, HTTP_ACCEPT=accept)
    _zgodne(t, rest_sp.get(sciezka, Accept=accept))


def test_accept_przegladarki_z_bazy(rest_sp, klient):
    u = _publiczne(1)[0]
    accept = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
    for rodzaj, wzor in ADRESY.items():
        t = _turbo(klient, wzor.format(u), HTTP_ACCEPT=accept)
        r = rest_sp.get(wzor.format(u), Accept=accept)
        assert not t.streaming
        assert (t.status_code, t["Content-Type"]) == (
            r.status_code,
            r.headers["Content-Type"],
        )
        assert porownywalna(rodzaj, t["Content-Type"], t.content) == porownywalna(
            rodzaj, r.headers["Content-Type"], r.content
        )


def test_tryb_rest_przekazuje_wszystko(klient):
    u = _publiczne(1)[0]
    with override_settings(TURBO_SIGNPOSTING="rest"):
        for wzor in ADRESY.values():
            assert _turbo(klient, wzor.format(u)).streaming


def test_post_jak_w_rest(klient):
    """POST idzie do REST-u: ten sam status co w DSpace (403, brak tokenu XSRF)."""
    u = _publiczne(1)[0]
    for wzor in ("links/{}", "linksets/{}", "linksets/{}/json", "describedby/{}"):
        sciezka = f"{settings.DSPACE_SIGNPOSTING_PATH}/{wzor.format(u)}"
        t = klient.post(f"/{sciezka}")
        r = httpx.post(f"{settings.DSPACE_REST_URL}/{sciezka}")
        assert t.status_code == r.status_code, sciezka


def test_rest_niedostepny_502(klient, monkeypatch):
    def odmowa(zadanie):
        raise httpx.ConnectError("odmowa", request=zadanie)

    atrapa = httpx.Client(
        base_url=settings.DSPACE_REST_URL, transport=httpx.MockTransport(odmowa)
    )
    monkeypatch.setattr(rest_module, "klient", lambda: atrapa)
    odp = _turbo(klient, f"describedby/{uuid_mod.uuid4()}")
    assert odp.status_code == 502


def test_naglowki_rest_bez_ciasteczek(klient, monkeypatch):
    """Do czytelnika idą status, typ i cache; Set-Cookie backendu nie."""

    def odpowiedz(zadanie):
        assert "cookie" not in {k.lower() for k in zadanie.headers}
        assert zadanie.url.path == "/server/signposting/describedby/x"
        assert zadanie.url.query == b"a=1"
        return httpx.Response(
            200,
            headers={
                "Content-Type": "application/x-test;charset=UTF-8",
                "Cache-Control": "max-age=5",
                "Set-Cookie": "DSPACE-XSRF-COOKIE=tajne",
                "X-Inny": "1",
            },
            content=b"<xml/>",
        )

    atrapa = httpx.Client(
        base_url="http://rest.test/server", transport=httpx.MockTransport(odpowiedz)
    )
    monkeypatch.setattr(rest_module, "klient", lambda: atrapa)
    odp = _turbo(klient, "describedby/x?a=1", HTTP_COOKIE="sessionid=czytelnika")
    assert odp.status_code == 200
    assert odp["Content-Type"] == "application/x-test;charset=UTF-8"
    assert odp["Cache-Control"] == "max-age=5"
    assert "Set-Cookie" not in odp and "X-Inny" not in odp
    assert tresc(odp) == b"<xml/>"


# --- widoczność: przypadki spoza danych demo ----------------------------------


U = "11111111-2222-3333-4444-555555555555"
PLIK = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
UI = "https://ui.test"
USTAWIENIA = {
    "DSPACE_UI_URL": UI,
    "DSPACE_SIGNPOSTING_PATH": "signposting",
    "DSPACE_SIGNPOSTING_LIMIT_PLIKOW": 10,
    "DSPACE_SIGNPOSTING_DESCRIBEDBY_MIME": "application/vnd.datacite.datacite+xml",
    "DSPACE_SIGNPOSTING_DESCRIBEDBY_PROFILE": "",
}


def _wiersz(**zmiany):
    w = {
        "wyszukiwalny": True,
        "orcid": None,
        "identyfikator": None,
        "licencja": None,
        "typ": None,
        "pliki": [],
        "stan": StanRekordu.PUBLICZNY.value,
        "encja": "Publication",
        "pliki_zestawu": [],
    }
    w.update(zmiany)
    return tuple(w.values())


@pytest.mark.parametrize(
    "wiersz",
    [
        None,
        _wiersz(wyszukiwalny=False),
        _wiersz(stan=StanRekordu.WYCOFANY.value),
        _wiersz(stan=StanRekordu.ZASTRZEZONY.value),
        _wiersz(stan=StanRekordu.BRAK.value),
    ],
    ids=["brak", "nieodkrywalny", "wycofany", "zastrzezony", "w-deponowaniu"],
)
def test_niepubliczny_zawsze_do_rest(klient, monkeypatch, wiersz):
    """Turbo nie składa linków rekordu, którego anonim nie może czytać."""
    monkeypatch.setattr(signposting, "dane_zestawu", lambda u: wiersz)
    przekazane = []

    def do_rest(request):
        przekazane.append(request.path)
        return views_signposting.HttpResponse(status=401)

    monkeypatch.setattr(views_signposting, "do_rest", do_rest)
    for wzor in ADRESY.values():
        assert _turbo(klient, wzor.format(U)).status_code == 401
    assert len(przekazane) == len(ADRESY)
    assert signposting.publiczny(wiersz) is False


@pytest.fixture
def ustawienia():
    with override_settings(**USTAWIENIA):
        yield


def test_zestawy_wszystkie_rodzaje(ustawienia):
    """Pełny rekord: autor, licencja, profil, plik z dc.type, plik bez prawa."""
    with override_settings(
        DSPACE_SIGNPOSTING_DESCRIBEDBY_PROFILE="http://datacite.org/schema/kernel-4"
    ):
        dane = _wiersz(
            orcid="0000-0002-1825-0097",
            identyfikator="https://hdl.handle.net/1/2",
            licencja="http://creativecommons.org/licenses/by/4.0/",
            typ="Dataset",
            pliki=[f"{PLIK} application/pdf"] * 10,
            pliki_zestawu=[
                {
                    "uuid": PLIK,
                    "mime": "application/pdf",
                    "typ": "Image",
                    "metadane": True,
                },
                {"uuid": U, "mime": "text/plain", "typ": None, "metadane": False},
            ],
        )
        grupy = signposting.zestawy(U, dane)
        tekst = signposting.jako_linkset(grupy)
        js = json.loads(signposting.jako_linkset_json(grupy))
    rekord = f"{UI}/entities/publication/{U}"
    plik = f"{UI}/bitstreams/{PLIK}/download"
    describedby = f"{UI}/signposting/describedby/{U}"
    # Limit plików nie dotyczy zestawów (createLinksetNodesForMultipleLinksets).
    assert [k for k, _ in grupy] == [rekord, plik, describedby]
    assert [r for _, r, _, _ in grupy[0][1]] == [
        "author", "item", "item", "item", "item", "item", "item", "item", "item",
        "item", "item", "describedby", "cite-as", "license", "linkset", "linkset",
        "type", "type",
    ]  # fmt: skip
    assert list(js["linkset"][0]) == [
        "author", "item", "type", "license", "linkset", "describedby", "anchor",
        "cite-as",
    ]  # fmt: skip
    assert js["linkset"][1] == {
        "collection": [{"href": rekord, "type": "text/html"}],
        "type": [{"href": "https://schema.org/ImageObject"}],
        "linkset": [
            {"href": f"{UI}/signposting/linksets/{U}", "type": "application/linkset"},
            {
                "href": f"{UI}/signposting/linksets/{U}/json",
                "type": "application/linkset+json",
            },
        ],
        "anchor": plik,
    }
    assert js["linkset"][2] == {
        "describes": [{"href": rekord, "type": "text/html"}],
        "anchor": describedby,
    }
    assert js["uniqueType"] == "core.linkset"
    # Profil tylko w application/linkset, za kotwicą; JSON go nie ma.
    assert (
        f'<{describedby}> ; rel="describedby" '
        '; type="application/vnd.datacite.datacite+xml" '
        f'; anchor="{rekord}" ; profile="http://datacite.org/schema/kernel-4" '
    ) in tekst
    assert "profile" not in json.dumps(js)
    assert len(linki_z_linkset(tekst)) == sum(len(x) for _, x in grupy)


def test_rekord_bez_encji_i_puste_wartosci(ustawienia):
    dane = _wiersz(encja=" ", identyfikator="", pliki=[f"{PLIK} "])
    grupy = signposting.zestawy(U, dane)
    assert grupy[0][0] == f"{UI}/items/{U}"
    tekst = signposting.jako_linkset(grupy)
    # Pusty href i typ: bez <...> i bez type= (isNotBlank).
    assert f'; rel="cite-as" ; anchor="{UI}/items/{U}" ' in tekst
    assert f'<{UI}/bitstreams/{PLIK}/download> ; rel="item" ; anchor=' in tekst
    js = json.loads(signposting.jako_linkset_json(grupy))
    assert js["linkset"][0]["cite-as"] == [{"href": ""}]
    assert js["linkset"][0]["item"] == [
        {"href": f"{UI}/bitstreams/{PLIK}/download", "type": ""}
    ]
    links = json.loads(signposting.jako_links_json(signposting.linki(U, dane)))
    # TypedLinkRest z NON_EMPTY: bez pustego href i type.
    assert {"rel": "cite-as", "uniqueType": "core.null"} in links
    assert {
        "href": f"{UI}/bitstreams/{PLIK}/download",
        "rel": "item",
        "uniqueType": "core.",
    } in links


def test_links_z_profilem(ustawienia):
    with override_settings(DSPACE_SIGNPOSTING_DESCRIBEDBY_PROFILE="http://p"):
        links = json.loads(signposting.jako_links_json(signposting.linki(U, _wiersz())))
    assert links[0] == {
        "href": f"{UI}/signposting/describedby/{U}",
        "rel": "describedby",
        "type": "application/vnd.datacite.datacite+xml",
        "profile": "http://p",
        "uniqueType": "core.application/vnd.datacite.datacite+xml",
    }


def test_origin_idzie_do_rest(klient):
    """Żądanie z innej domeny: nagłówki CORS jak w DSpace, więc odpowiada REST."""
    u = _publiczne(1)[0]
    for wzor in ("links/{}", "linksets/{}", "linksets/{}/json"):
        sciezka = f"{settings.DSPACE_SIGNPOSTING_PATH}/{wzor.format(u)}"
        t = klient.get(f"/{sciezka}", headers={"Origin": "https://inna.example"})
        r = httpx.get(
            f"{settings.DSPACE_REST_URL}/{sciezka}",
            headers={"Origin": "https://inna.example"},
        )
        assert t.streaming, sciezka
        assert t.status_code == r.status_code, sciezka
        assert t.headers.get("Access-Control-Allow-Origin") == r.headers.get(
            "Access-Control-Allow-Origin"
        ), sciezka
        # Turbo dokłada do Vary swoje (Cookie, Accept-Language, Accept-Encoding).
        vary = {v.strip() for v in t.headers.get("Vary", "").split(",")}
        assert {v.strip() for v in r.headers.get("Vary", "").split(",")} <= vary


def test_plik_w_kilku_pakietach_idzie_do_rest(klient, monkeypatch):
    u = _publiczne(1)[0]
    assert (
        klient.get(f"/{settings.DSPACE_SIGNPOSTING_PATH}/linksets/{u}").streaming
        is False
    )
    monkeypatch.setattr(signposting, "plik_w_kilku_pakietach", lambda uuid: True)
    assert klient.get(f"/{settings.DSPACE_SIGNPOSTING_PATH}/linksets/{u}").streaming
