"""Układy z ustawień wyglądu: strona rekordu (item.layout), menu i mega menu,
komunikat systemowy, warianty obrazów, lista zbiorów na stronie głównej."""

import io
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from django.core.cache import cache
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.test import Client, RequestFactory, override_settings
from PIL import Image

from turbo import alert, branding, menu, obrazy
from turbo.cache import cache_strony
from turbo.templatetags.turbo import domyslny_wariant, srcset, srcset_x
from turbo.widocznosc import StanRekordu, stany_rekordow
from turbo.wyglad import css as C
from turbo.wyglad import motyw as M

USTAWIENIA = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": False,
    "TURBO_CACHE": False,
    "TURBO_PANEL_URL": "https://panel.test",
}
STYLE = (
    __import__("pathlib").Path(__file__).parent.parent
    / "turbo/templates/turbo/style.css"
).read_text()
INDEKSY = ["dateissued", "author", "title", "subject"]


@pytest.fixture
def bez_komunikatu(monkeypatch):
    monkeypatch.setattr(alert, "aktywny", lambda: None)


@pytest.fixture
def klient(bez_komunikatu, monkeypatch):
    cache.clear()
    branding.pliki.cache_clear()
    monkeypatch.setattr(menu, "indeksy_przegladania", lambda: list(INDEKSY))
    with override_settings(**USTAWIENIA):
        yield Client()
    branding.pliki.cache_clear()


def _rekord_z_miniatura():
    from turbo.baza import wiersze

    publiczne = {u for u, s in stany_rekordow().items() if s == StanRekordu.PUBLICZNY}
    for (uuid,) in wiersze(
        """
        select i2b.item_id from item2bundle i2b
          join metadatavalue v on v.dspace_object_id = i2b.bundle_id
                              and v.text_value = 'THUMBNAIL'
        """
    ):
        if str(uuid) in publiczne:
            return str(uuid)
    pytest.skip("brak publicznego rekordu z miniaturą")


# --- strona rekordu: item.layout -----------------------------------------------


@pytest.mark.parametrize(
    "zestaw,uklad",
    [
        ("dspace", "classic"),
        ("university", "wide"),
        ("gallery", "hero"),
        ("minimal", "reading"),
        ("library", "reversed"),
    ],
)
def test_uklad_strony_rekordu(klient, zestaw, uklad):
    assert M.zestaw(zestaw)["item"]["layout"] == uklad
    uuid = _rekord_z_miniatura()
    with override_settings(TURBO_APPEARANCE=zestaw):
        odp = klient.get(f"/items/{uuid}", follow=True)
    html = odp.content.decode()
    assert odp.status_code == 200
    assert f'data-ap-item="{uklad}"' in html
    assert '<div class="uklad uklad-rekordu">' in html
    # Bloki lewej kolumny osobno: hero i reading robią z nich siatkę.
    assert '<div class="miniatura">' in html
    assert '<section class="boczny-akcje">' in html
    if uklad != "classic":
        assert f"[data-ap-item={uklad}]" in STYLE


def test_kazdy_uklad_rekordu_ma_css():
    for uklad in ("wide", "reversed", "reading", "hero"):
        assert f"[data-ap-item={uklad}] .uklad-rekordu" in STYLE
    # Hero: pas z miniaturą na całą szerokość bez przewijania w poziomie.
    assert "clip-path:inset(0 -100vmax)" in STYLE


# --- menu ------------------------------------------------------------------------


def _naglowek(zestaw="dspace", **ustawienia):
    zadanie = RequestFactory().get("/items/x")
    zadanie.LANGUAGE_CODE = "en"
    with override_settings(TURBO_APPEARANCE=zestaw, **ustawienia):
        return render_to_string("turbo/base.html", request=zadanie)


def test_menu_jak_w_angularze(klient):
    html = _naglowek()
    pasek = html.split('<nav class="menu-glowne"')[1].split("</nav>")[0]
    assert 'href="/community-list">Communities &amp; Collections</a>' in pasek
    assert '<details class="rozwijane"><summary class="menu-pozycja">All of DSpace' in (
        pasek
    )
    for i in INDEKSY:
        assert f'href="/browse/{i}"' in pasek
    assert 'href="/statistics"' in pasek
    # Logowanie obok menu, jak w Angularze; na telefonie w menu ☰.
    assert '<a class="zaloguj" href="/login">' in html
    mobilne = html.split('<details class="menu-mobilne">')[1].split(
        "</details>\n</div>"
    )[0]
    assert 'href="/browse/author"' in mobilne and 'href="/login"' in mobilne
    assert "<summary" in mobilne and 'aria-label="Menu"' in mobilne


def test_menu_bez_statystyk_gdy_tylko_dla_administratorow(klient):
    html = _naglowek(DSPACE_STATYSTYKI_TYLKO_ADMIN=True)
    assert 'href="/statistics"' not in html


def test_menu_gdy_rest_nie_odpowiada(monkeypatch):
    from turbo import solr

    def blad(*a, **k):
        raise httpx.ConnectError("nie ma")

    monkeypatch.setattr(solr, "konfiguracja", blad)
    assert menu.indeksy_przegladania() == list(menu.DOMYSLNE_INDEKSY)


def test_mega_menu_atrybut_i_css():
    for pid in M.zestawy():
        motyw = M.zestaw(pid)
        atrybuty = C.renderuj(motyw).atrybuty
        assert ("data-ap-mega" in atrybuty) == motyw["header"]["megaMenu"]
    assert "[data-ap-mega]:not([data-ap-header=side],[data-ap-header=bottom])" in STYLE
    assert "grid-template-columns:repeat(auto-fill,minmax(14rem,1fr))" in STYLE


def test_menu_nie_lamie_pozycji_i_ma_wersje_na_telefon():
    assert "white-space:nowrap" in STYLE.split(".naglowek .menu-pozycja{")[1][:120]
    assert (
        "@media (max-width:47.99rem){\n.menu-glowne,.naglowek .zaloguj{display:none}"
        in (STYLE)
    )


# --- komunikat systemowy ----------------------------------------------------------


def _rest(**alert_):
    return {"_embedded": {"systemwidealerts": [alert_]}}


def test_komunikat_z_rest():
    k = alert.z_json(
        _rest(
            alertId=3,
            message="Przerwa <b>techniczna</b><script>alert(1)</script>",
            countdownTo="2030-01-02T10:00:00.000+00:00",
            active=True,
        )
    )
    assert k.id == 3 and "<b>techniczna</b>" in k.tresc and "script" not in k.tresc
    assert k.odliczanie_do == datetime(2030, 1, 2, 10, tzinfo=UTC)
    teraz = datetime(2030, 1, 1, 7, 30, tzinfo=UTC)
    assert k.pozostalo(teraz) == (1, 2, 30)
    assert k.pozostalo(datetime(2030, 1, 2, 10, tzinfo=UTC)) is None
    assert alert.z_json(_rest(alertId=1, message="x", active=False)) is None
    assert alert.z_json({}) is None
    # Data bez strefy = UTC, jak zonedTimeToUtc w Angularze.
    k = alert.z_json(
        _rest(alertId=1, message="x", active=True, countdownTo="2030-01-02T10:00:00")
    )
    assert k.odliczanie_do.tzinfo is not None


def test_komunikat_raz_na_30_s_i_bez_rest(monkeypatch):
    cache.clear()
    wywolania = []

    def pobierz():
        wywolania.append(1)

    monkeypatch.setattr(alert, "_pobierz", pobierz)
    assert alert.aktywny() is None and alert.aktywny() is None
    assert len(wywolania) == 1
    cache.clear()


def test_komunikat_na_stronie(monkeypatch, klient):
    teraz = datetime.now(UTC)
    k = alert.Komunikat(
        1, "Przerwa <em>w nocy</em>", teraz + timedelta(days=2, minutes=5)
    )
    monkeypatch.setattr(alert, "aktywny", lambda: k)
    html = _naglowek()
    assert 'class="komunikat"' in html and "Przerwa <em>w nocy</em>" in html
    assert html.index('class="komunikat"') < html.index('class="naglowek"')
    assert f'data-do="{k.odliczanie_iso}"' in html
    assert "<span>2</span> day(s)," in html and "minute(s):" in html
    # Bez odliczania: sam tekst.
    monkeypatch.setattr(alert, "aktywny", lambda: alert.Komunikat(2, "Uwaga"))
    html = _naglowek()
    assert (
        "Uwaga" in html
        and "odliczanie" not in html.split("<body")[1].split("<script>")[0]
    )


def test_komunikat_w_kluczu_cache_stron(monkeypatch):
    cache.clear()
    komunikat = {"k": None}
    monkeypatch.setattr(alert, "aktywny", lambda: komunikat["k"])
    widok = cache_strony(lambda request: "stan", ttl=60)(
        lambda request: HttpResponse(str(komunikat["k"] and komunikat["k"].tresc))
    )
    with override_settings(TURBO_CACHE=True, TURBO_APPEARANCE="dspace"):
        assert widok(_zadanie())["X-Turbo-Cache"] == "miss"
        assert widok(_zadanie())["X-Turbo-Cache"] == "hit"
        komunikat["k"] = alert.Komunikat(1, "Nowy")
        odp = widok(_zadanie())
        assert odp["X-Turbo-Cache"] == "miss" and odp.content == b"Nowy"
        assert widok(_zadanie())["X-Turbo-Cache"] == "hit"
    cache.clear()


def _zadanie():
    z = RequestFactory().get("/cokolwiek")
    z.LANGUAGE_CODE = "en"
    return z


def test_klucz_cache_komunikatu_co_minute_tylko_w_czasie_odliczania(monkeypatch):
    teraz = datetime(2030, 1, 1, 12, 0, 30, tzinfo=UTC)
    k = alert.Komunikat(1, "x", teraz + timedelta(hours=1))
    monkeypatch.setattr(alert, "aktywny", lambda: k)
    a = alert.klucz_cache(teraz)
    assert a.startswith(k.wersja) and a != alert.klucz_cache(
        teraz + timedelta(minutes=1)
    )
    assert a == alert.klucz_cache(teraz + timedelta(seconds=20))
    assert alert.klucz_cache(teraz + timedelta(hours=2)) == k.wersja
    monkeypatch.setattr(alert, "aktywny", lambda: None)
    assert alert.klucz_cache(teraz) == ""


# --- warianty obrazów --------------------------------------------------------------


def _jpeg(sciezka, w, h):
    Image.new("RGB", (w, h), (30, 120, 60)).save(sciezka, "JPEG", quality=90)


def _png(sciezka, w, h):
    Image.new("RGBA", (w, h), (200, 30, 30, 128)).save(sciezka, "PNG")


@pytest.fixture
def witryna(tmp_path, klient):
    (tmp_path / "branding").mkdir()
    with override_settings(
        TURBO_SITE_DIR=str(tmp_path),
        TURBO_MEDIA_CACHE_DIR=str(tmp_path / "cache"),
        TURBO_APPEARANCE="dspace",
    ):
        branding.pliki.cache_clear()
        yield tmp_path
    branding.pliki.cache_clear()


def test_warianty_banera(witryna, klient):
    _jpeg(witryna / "branding" / "banner.jpg", 3000, 1500)
    branding.pliki.cache_clear()
    b = branding.baner()
    w = obrazy.warianty(b)
    assert list(w) == ["webp", "jpg"]
    assert [x.szerokosc for x in w["webp"]] == [640, 1280, 1920, 2560]
    assert w["jpg"][1].wysokosc == 640
    # srcset bez 3000-pikselowego oryginału; src = ok. 1280 px w JPEG.
    assert "3000w" not in srcset(w["jpg"], b)
    assert srcset(w["jpg"], b).endswith("banner." + b.skrot + ".2560.jpg 2560w")
    assert domyslny_wariant(w, b).endswith(".1280.jpg")

    odp = klient.get(w["webp"][0].url)
    assert odp.status_code == 200 and odp["Content-Type"] == "image/webp"
    assert "immutable" in odp["Cache-Control"]
    with Image.open(io.BytesIO(b"".join(odp.streaming_content))) as obraz:
        assert obraz.size == (640, 320) and obraz.format == "WEBP"
    plik = witryna / "cache" / f"banner-{b.skrot}-640{obrazy.JAKOSC['webp']}.webp"
    czas = plik.stat().st_mtime_ns
    klient.get(w["webp"][0].url)
    assert plik.stat().st_mtime_ns == czas  # z dysku, nie od nowa
    # Tylko szerokości z listy i tylko bieżący plik.
    assert klient.get(w["webp"][0].url.replace(".640.", ".641.")).status_code == 404
    assert klient.get(w["webp"][0].url.replace(b.skrot, "0" * 10)).status_code == 404


def test_baner_na_stronie_glownej_ma_srcset(witryna, klient):
    _jpeg(witryna / "branding" / "banner.jpg", 2000, 800)
    (witryna / "branding" / "banner-credit.html").write_text(
        'Photo by <a href="https://example.org/">X</a><script>zle()</script>'
    )
    branding.pliki.cache_clear()
    html = klient.get("/home").content.decode()
    assert '<source type="image/webp" srcset="' in html and 'sizes="100vw"' in html
    # Oryginał 2000 px jest mniejszy od największego wariantu: na końcu srcset.
    assert "2000w" in html and "2560w" not in html
    assert 'width="2000" height="800" fetchpriority="high"' in html
    assert 'class="baner-podpis">Photo by <a href="https://example.org/"' in html
    assert "zle()" not in html
    with override_settings(TURBO_APPEARANCE="archive"):  # split: pół ekranu
        assert (
            'sizes="(min-width: 48rem) 50vw, 100vw"'
            in klient.get("/home").content.decode()
        )


def test_logo_i_favicon_w_rozmiarze_wyswietlania(witryna, klient):
    _png(witryna / "branding" / "logo.png", 472, 472)
    _png(witryna / "branding" / "favicon.png", 1715, 1562)
    branding.pliki.cache_clear()
    logo = branding.logo()
    assert obrazy.szerokosci_logo(logo, 40) == [48, 96]
    # Logo mniejsze niż potrzebne 1×: oryginał, bez wariantów.
    assert obrazy.warianty(logo, obrazy.szerokosci_logo(logo, 480)) == {}
    w = obrazy.warianty(logo, [48, 96])
    assert list(w) == ["webp", "png"]  # PNG: przezroczystość
    assert srcset_x(w["webp"], logo).endswith(".96.webp 2x")
    html = klient.get("/home").content.decode()
    assert f'srcset="{w["webp"][0].url} 1x, {w["webp"][1].url} 2x"' in html
    assert 'sizes="32x32"' in html and "favicon." in html and ".180.png" in html
    ikona = klient.get(obrazy.warianty(branding.favicony()[0])["png"][1].url)
    with Image.open(io.BytesIO(b"".join(ikona.streaming_content))) as obraz:
        assert obraz.size == (180, 180) and obraz.mode == "RGBA"


def test_obrazy_bez_katalogu_cache_to_oryginaly(witryna):
    _jpeg(witryna / "branding" / "banner.jpg", 3000, 1500)
    branding.pliki.cache_clear()
    with override_settings(TURBO_MEDIA_CACHE_DIR=""):
        assert obrazy.warianty(branding.baner()) == {}


def test_rozmiar_po_obrocie_exif(witryna):
    obraz = Image.new("RGB", (300, 200))
    exif = obraz.getexif()
    exif[0x0112] = 6  # obrót o 90°
    obraz.save(witryna / "branding" / "banner.jpg", "JPEG", exif=exif)
    branding.pliki.cache_clear()
    b = branding.baner()
    assert (b.szerokosc, b.wysokosc) == (200, 300)


# --- strona główna: zbiory po 5, ustawienia liczbowe ---------------------------------


def test_zbiory_na_stronie_glownej_stronicowane(klient):
    from turbo import kontenery

    wszystkie = kontenery.zbiory_glowne()
    if len(wszystkie) < 2:
        pytest.skip("demo ma mniej niż 2 zbiory najwyższego poziomu")
    with override_settings(TURBO_APPEARANCE="dspace", TURBO_HOME_COMMUNITIES=1):
        html = klient.get("/home").content.decode()
        sekcja = html.split('id="zbiory-glowne"')[1].split("</section>")[0]
        assert sekcja.count("<li>") == 1 and wszystkie[0].nazwa in sekcja
        assert "tl.page=2" in sekcja and f"of {len(wszystkie)}" in sekcja
        html = klient.get("/home?tl.page=2").content.decode()
        sekcja = html.split('id="zbiory-glowne"')[1].split("</section>")[0]
        assert wszystkie[1].nazwa in sekcja


def test_zla_liczba_w_ustawieniach_nie_blokuje_startu():
    kod = (
        "import os; os.environ['DJANGO_SETTINGS_MODULE']='turbo_site.settings';"
        "import django; django.setup(); from django.conf import settings;"
        "print(settings.TURBO_HOME_NEWS, settings.TURBO_HOME_RECENT)"
    )
    srodowisko = {**os.environ, "TURBO_HOME_NEWS": "pięć", "TURBO_HOME_RECENT": "-3"}
    wynik = subprocess.run(
        [sys.executable, "-c", kod],
        env=srodowisko,
        capture_output=True,
        text=True,
        check=True,
        cwd=os.path.dirname(os.path.dirname(__file__)),
    )
    assert wynik.stdout.split() == ["5", "5"]
    assert "TURBO_HOME_NEWS" in wynik.stderr and "TURBO_HOME_RECENT" in wynik.stderr


# --- kontrast i zaślepki -------------------------------------------------------------


def test_naglowki_banera_w_kolorze_tekstu_banera():
    """<h2> z tekstu banera nie dostaje szarego --cichy (h2 strony rekordu)."""
    assert ".baner :is(h1,h2,h3,h4,h5,h6){color:inherit}" in STYLE
    for pid in M.zestawy():
        for tryb in ("light", "dark"):
            pary = {p.co: p for p in C.pary_kontrastu(M.zestaw(pid), tryb)}
            for co in (
                "banner headings",
                "plain banner headings",
                "split banner headings",
            ):
                assert pary[co].ok, (pid, tryb, co, pary[co].wynik)


def test_zaslepka_bez_miniatury_w_kartach_i_galerii():
    html = render_to_string(
        "turbo/_lista_wynikow.html",
        {
            "wyniki": [
                {"sciezka": "/items/x", "nazwa": "Bez okładki", "miniatura": None}
            ]
        },
    )
    assert (
        '<span class="bez-miniatury" aria-hidden="true">No Thumbnail Available</span>'
        in html
    )
    assert (
        ":is([data-ap-results=cards],[data-ap-results=gallery]) .wyniki .bez-miniatury{display:flex"
        in STYLE
    )
