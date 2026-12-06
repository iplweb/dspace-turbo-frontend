"""Wygląd: te same kolory co silnik wyglądu Angulara, źródła, cache, przełączniki."""

import json
from pathlib import Path

import pytest
from django.core.cache import cache
from django.test import Client, override_settings

from turbo import wyglad
from turbo.wyglad import css as C
from turbo.wyglad import motyw as M
from turbo.wyglad.paleta import kolory_trybu, tryb_domyslny

WEKTORY = json.loads(
    (Path(__file__).parent / "dane" / "wyglad_wektory.json").read_text()
)
ZESTAWY = [w for w in WEKTORY if w["id"] != "panel"]
USTAWIENIA = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": False,
    "TURBO_CACHE": False,
    "TURBO_PANEL_URL": "https://panel.test",
}


@pytest.mark.parametrize("wektor", ZESTAWY, ids=lambda w: w["id"])
def test_kolory_jak_w_silniku_angulara(wektor):
    """schemeColors/defaultScheme/modeColors z TypeScriptu (bin/appearance_export.mts)."""
    motyw = M.zestaw(wektor["id"])
    assert tryb_domyslny(motyw) == wektor["default"]
    for tryb, oczekiwane in wektor["modes"].items():
        assert kolory_trybu(motyw, tryb) == oczekiwane["colors"]
        pary = {p[0]: p for p in oczekiwane["pairs"]}
        d = C.kolory_pochodne(motyw, tryb)
        assert pary["links (hover)"][1] == d["linkHover"]
        assert pary["header links (hover)"][1] == d["navHover"]
        assert pary["primary buttons"][1:3] == [d["fillText"], d["fill"]]
        assert pary["footer text"][1:3] == [d["footerTextFinal"], d["footerBgFinal"]]
        # Plakietki z liczbą pozycji (bg-secondary).
        assert pary["badges (secondary)"][1:3] == [d["secondaryText"], d["secondary"]]


def test_wszystkie_zestawy_maja_kontrast_aa():
    """Gotowe zestawy przechodzą WCAG AA w tym, co maluje Turbo."""
    zle = {
        pid: C.renderuj(M.zestaw(pid)).ostrzezenia
        for pid in M.zestawy()
        if C.renderuj(M.zestaw(pid)).ostrzezenia
    }
    assert zle == {}


def test_walidacja_odrzuca_zle_wartosci():
    motyw, bledy = M.waliduj(
        {
            "colors": {"primary": "red;}body{x:y", "link": "#123456", "nowy": "#fff"},
            "typography": {"baseSize": 40, "headingWeight": 640, "body": "comic"},
            "footer": {"variant": "neon"},
            "scheme": {"toggle": "tak"},
        }
    )
    assert motyw["colors"]["primary"] == M.domyslny()["colors"]["primary"]
    assert motyw["colors"]["link"] == "#123456"
    assert motyw["typography"]["baseSize"] == 22
    assert motyw["typography"]["headingWeight"] == 600
    assert motyw["typography"]["body"] == M.domyslny()["typography"]["body"]
    assert motyw["footer"]["variant"] == M.domyslny()["footer"]["variant"]
    assert motyw["scheme"]["toggle"] is True
    assert len(bledy) == 6


def test_plik_to_zestaw_z_nadpisaniami():
    motyw, bledy = M.z_pliku({"preset": "night", "colors": {"link": "#ff0000"}})
    assert bledy == []
    assert motyw["colors"]["link"] == "#ff0000"
    assert motyw["colors"]["background"] == M.zestaw("night")["colors"]["background"]


def test_css_ma_oba_tryby_gdy_mozna_przelaczac():
    w = C.renderuj(M.zestaw("dspace"))
    assert '[data-bs-theme="light"]' in w.css and '[data-bs-theme="dark"]' in w.css
    assert w.atrybuty["data-ap-scheme"] == "light"
    assert "data-ap-toggle" in w.atrybuty
    bez = M.waliduj({"scheme": {"toggle": False}})[0]
    assert '[data-bs-theme="dark"]' not in C.renderuj(bez).css


@pytest.fixture
def klient():
    cache.clear()
    with override_settings(**USTAWIENIA):
        yield Client()
    cache.clear()


def test_zrodlo_zestaw_i_plik(klient, tmp_path):
    with override_settings(TURBO_APPEARANCE="night"):
        html = klient.get("/home").content.decode()
    assert 'data-ap="night"' in html
    plik = tmp_path / "appearance.json"
    plik.write_text(json.dumps({"preset": "minimal", "colors": {"link": "#0b5394"}}))
    with override_settings(TURBO_APPEARANCE="file", TURBO_APPEARANCE_FILE=str(plik)):
        html = klient.get("/home").content.decode()
    assert 'data-ap="minimal"' in html and "--link:#0b5394" in html
    with override_settings(
        TURBO_APPEARANCE="file", TURBO_APPEARANCE_FILE=str(tmp_path / "brak.json")
    ):
        assert 'data-ap="dspace"' in klient.get("/home").content.decode()


def test_zrodlo_panel_czyta_site(klient):
    """dspace.cms.theme z Site (rola tylko do odczytu); bez niego wygląd DSpace'a."""
    tekst = wyglad._z_panelu()
    html = klient.get("/home").content.decode()
    if tekst:
        oczekiwany = M.waliduj(json.loads(tekst))[0].get("preset") or "custom"
    else:
        oczekiwany = "dspace"
    assert f'data-ap="{oczekiwany}"' in html


def test_tryb_z_ciasteczka_i_przelacznik(klient):
    with override_settings(TURBO_APPEARANCE="dspace"):
        html = klient.get("/home").content.decode()
        assert 'data-bs-theme="light"' in html and 'class="tryb"' in html
        odp = klient.post("/__turbo__/tryb", {"tryb": "dark", "next": "/search"})
        assert odp.status_code == 303 and odp["Location"] == "/search"
        assert odp.cookies["dsColorScheme"].value == "dark"
        assert 'data-bs-theme="dark"' in klient.get("/home").content.decode()
        odp = klient.post("/__turbo__/tryb", {"tryb": "x", "next": "https://zly.test/"})
        assert odp["Location"] == "/home"
        assert klient.get("/__turbo__/tryb").status_code == 405


def test_wybor_zestawu_tylko_gdy_wlaczony(klient):
    with override_settings(TURBO_APPEARANCE="dspace", TURBO_THEME_PICKER=False):
        assert 'class="zestawy"' not in klient.get("/home").content.decode()
        odp = klient.post("/__turbo__/zestaw", {"zestaw": "night"})
        assert "turboTheme" not in odp.cookies
    with override_settings(TURBO_APPEARANCE="dspace", TURBO_THEME_PICKER=True):
        assert 'class="zestawy"' in klient.get("/home").content.decode()
        klient.post("/__turbo__/zestaw", {"zestaw": "night", "next": "/home"})
        assert 'data-ap="night"' in klient.get("/home").content.decode()
        klient.post("/__turbo__/zestaw", {"zestaw": ""})
        assert 'data-ap="dspace"' in klient.get("/home").content.decode()


def test_cache_stron_osobno_dla_trybu_i_zestawu(klient):
    with override_settings(
        TURBO_CACHE=True, TURBO_APPEARANCE="dspace", TURBO_THEME_PICKER=True
    ):
        assert 'data-bs-theme="light"' in klient.get("/home").content.decode()
        klient.cookies["dsColorScheme"] = "dark"
        assert 'data-bs-theme="dark"' in klient.get("/home").content.decode()
        klient.cookies["turboTheme"] = "night"
        assert 'data-ap="night"' in klient.get("/home").content.decode()
        del klient.cookies["turboTheme"]
        del klient.cookies["dsColorScheme"]
        html = klient.get("/home").content.decode()
        assert 'data-ap="dspace"' in html and 'data-bs-theme="light"' in html


def test_konfigurator_zapisuje_tylko_zmiany(tmp_path):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))
    import configure_appearance as K

    doc = K.page  # strona się składa (galeria, wybór czcionek)
    assert "Avant-garde" in doc({"TURBO_APPEARANCE": "panel"}, "t")
    zestaw = M.zestaw("gallery")
    wyslane = {
        "preset": "gallery",
        "mode": zestaw["mode"],
        "colors": {k: K.to_hex(v) for k, v in zestaw["colors"].items()}
        | {"link": "#112233"},
        "scheme": {"default": "system", "toggle": True},
        "typography": dict(zestaw["typography"]),
    }
    zapis = K.overrides(wyslane)
    assert zapis["preset"] == "gallery"
    assert zapis["colors"] == {"link": "#112233"}
    assert zapis["scheme"] == {"default": "system"}
    assert "typography" not in zapis
    podglad = K.preview(wyslane)
    assert "--link:#112233" in podglad["css"]
    assert K.font_file("/fonty/../../../../.env") is None
