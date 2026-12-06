"""System wtyczek (turbo/wtyczki.py): ładowanie, sloty, adresy, cache.

Ładowanie i błędy startu w podprocesie (ustawienia czyta się raz); sloty
i adresy z ``wlaczone()`` (override_settings + przeładowanie urls).
"""

import importlib
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import polib
import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.template import Context, Template, TemplateSyntaxError
from django.test import Client, override_settings
from django.urls import clear_url_caches

from turbo import wtyczki
from turbo.widocznosc import StanRekordu, stany_rekordow

BAZA = Path(settings.BASE_DIR)
USTAWIENIA = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": False,
    "TURBO_CACHE": False,
    "TURBO_PANEL_URL": "https://panel.test",
}


@contextmanager
def wlaczone(*wpisy, **inne):
    """Turbo z wtyczkami ``wpisy`` (adresy też), na czas bloku."""
    import turbo_site.urls

    try:
        # Najpierw ustawienia, potem aplikacje: ready() wtyczki je czyta.
        nowe = {**USTAWIENIA, **wtyczki.nadpisanie(*wpisy), **inne}
        aplikacje = nowe.pop("INSTALLED_APPS")
        with override_settings(**nowe), override_settings(INSTALLED_APPS=aplikacje):
            importlib.reload(turbo_site.urls)
            clear_url_caches()
            yield Client()
    finally:
        importlib.reload(turbo_site.urls)
        clear_url_caches()


def _start(srodowisko):
    """Ustawienia Turbo w świeżym procesie; (kod wyjścia, stderr)."""
    wynik = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import django; django.setup(); "
                "from django.conf import settings; "
                "print([w.nazwa for w in settings.TURBO_WTYCZKI]); "
                "print(settings.TURBO_WERSJA_WYGLADU)"
            ),
        ],
        check=False,
        cwd=BAZA,
        env={
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "turbo_site.settings",
            **srodowisko,
        },
        capture_output=True,
        text=True,
    )
    return wynik.returncode, wynik.stdout + wynik.stderr


def _wtyczka(katalog, nazwa, init, pliki=None):
    k = katalog / nazwa
    (k / "templates" / nazwa).mkdir(parents=True)
    (k / "__init__.py").write_text(init)
    for sciezka, tresc in (pliki or {}).items():
        (k / sciezka).write_text(tresc)
    return k


# --- ładowanie ------------------------------------------------------------------


def test_bez_wtyczek_lista_pusta():
    kod, wyjscie = _start({"TURBO_WTYCZKI": ""})
    assert kod == 0, wyjscie
    assert wyjscie.splitlines()[0] == "[]"


def test_wtyczki_zmieniaja_klucz_cache(tmp_path):
    _wtyczka(tmp_path, "inna", "")
    _, bez = _start({"TURBO_WTYCZKI": ""})
    _, z = _start({"TURBO_WTYCZKI": "przyklad"})
    _, z2 = _start({"TURBO_WTYCZKI": f"przyklad,{tmp_path}"})
    (tmp_path / "inna" / "templates" / "inna" / "x.html").write_text("zmiana")
    _, z3 = _start({"TURBO_WTYCZKI": f"przyklad,{tmp_path}"})
    klucze = {w.splitlines()[1] for w in (bez, z, z2, z3)}
    assert len(klucze) == 4


def test_katalog_z_wtyczkami_wlacza_wszystkie(tmp_path):
    _wtyczka(tmp_path, "pierwsza", "")
    _wtyczka(tmp_path, "druga", "")
    (tmp_path / "nie_wtyczka").mkdir()
    kod, wyjscie = _start({"TURBO_WTYCZKI": f"przyklad,{tmp_path}"})
    assert kod == 0, wyjscie
    assert wyjscie.splitlines()[0] == "['przyklad', 'druga', 'pierwsza']"


@pytest.mark.parametrize(
    "wpis, init, komunikat",
    [
        ("nie_ma_takiej", None, "nie ma jej w wtyczki/"),
        ("/nie/ma/katalogu", None, "nie istnieje"),
        ("zla", "import modul_ktorego_nie_ma\n", "nie daje się zaimportować"),
        ("zla", "SLOTY = {'nieznany': 'x.html'}\n", "nieznany slot"),
        ("zla", "SLOTY = {'stopka': 'zla/brak.html'}\n", "brak szablonu"),
        ("zla", "USTAWIENIA = {'malymi': 1}\n", "musi zaczynać się od TURBO_"),
        ("zla", "USTAWIENIA = {'TURBO_NAZWA': 'x'}\n", "już istnieje"),
        ("turbo", "", "nazwa katalogu"),
    ],
)
def test_zla_wtyczka_to_czytelny_blad_przy_starcie(tmp_path, wpis, init, komunikat):
    if init is not None:
        _wtyczka(tmp_path, wpis, init)
        wpis = str(tmp_path / wpis)
    kod, wyjscie = _start({"TURBO_WTYCZKI": wpis})
    assert kod != 0
    assert "ImproperlyConfigured" in wyjscie and komunikat in wyjscie, wyjscie


def test_ustawienia_z_env_z_typem_domyslnej(tmp_path):
    _wtyczka(
        tmp_path,
        "typy",
        "USTAWIENIA = {'TURBO_T_B': False, 'TURBO_T_I': 3, 'TURBO_T_S': 'a'}\n",
    )
    lista = wtyczki.wczytaj([str(tmp_path / "typy")], BAZA)
    assert wtyczki.ustawienia(lista, {}, set()) == {
        "TURBO_T_B": False,
        "TURBO_T_I": 3,
        "TURBO_T_S": "a",
    }
    assert wtyczki.ustawienia(
        lista, {"TURBO_T_B": "1", "TURBO_T_I": "7", "TURBO_T_S": "b"}, set()
    ) == {"TURBO_T_B": True, "TURBO_T_I": 7, "TURBO_T_S": "b"}
    with pytest.raises(ImproperlyConfigured, match="TURBO_T_I"):
        wtyczki.ustawienia(lista, {"TURBO_T_I": "dużo"}, set())


def test_zewnetrzna_wtyczka_z_adresami_i_slotem(tmp_path):
    _wtyczka(
        tmp_path,
        "zewn",
        "SLOTY = {'stopka': 'zewn/_s.html'}\n",
        {
            "urls.py": "from django.http import HttpResponse\n"
            "from django.urls import path\n"
            "from . import pomoc\n"
            "urlpatterns = [path('', lambda r: HttpResponse(pomoc.TEKST))]\n",
            "pomoc.py": "TEKST = 'z zewnątrz'\n",
            "templates/zewn/_s.html": "<p id=zewn>{{ nazwa_repozytorium }}</p>",
        },
    )
    with wlaczone(str(tmp_path / "zewn")) as klient:
        assert klient.get("/__turbo__/zewn/").content.decode() == "z zewnątrz"
        assert "<p id=zewn>" in klient.get("/info/privacy").content.decode()


# --- sloty ----------------------------------------------------------------------


def test_nieznany_slot_w_szablonie_to_blad():
    with pytest.raises(TemplateSyntaxError):
        Template('{% load turbo %}{% slot "nie_ma" %}').render(Context())


def test_sloty_w_szablonach_rdzenia_sa_wszystkie_i_nie_zmieniaja_html():
    """Każdy slot jest w szablonach; tag doklejony do linii (bez wtyczek zero
    różnic w HTML, nawet pustych linii)."""
    uzyte = set()
    for plik in (BAZA / "turbo" / "templates").rglob("*.html"):
        for linia in plik.read_text().splitlines():
            for m in re.finditer(r'{% slot "([a-z_]+)"(?: "[a-z-]+")? %}', linia):
                uzyte.add(m.group(1))
                assert linia.strip() != m.group(0), f"{plik}: slot w osobnej linii"
    assert uzyte == set(wtyczki.SLOTY)


def _publiczny_rekord():
    return next(u for u, s in stany_rekordow().items() if s == StanRekordu.PUBLICZNY)


def test_przyklad_dodaje_tylko_swoj_fragment():
    """Strona z wtyczką = strona bez wtyczki + fragment wtyczki, nic więcej."""
    uuid = _publiczny_rekord()
    with override_settings(**USTAWIENIA):
        bez = Client().get(f"/items/{uuid}", follow=True).content.decode()
    with wlaczone("przyklad") as klient:
        z = klient.get(f"/items/{uuid}", follow=True).content.decode()
        assert klient.get("/__turbo__/przyklad/").status_code == 200
    fragment = re.search(
        r'<div class="wtyczki-stopka"><p class="przyklad-wtyczki">.*?</p>\n</div>',
        z,
        re.DOTALL,
    ).group()
    assert z.replace(fragment, "") == bez


# --- tłumaczenia wtyczek --------------------------------------------------------


@pytest.mark.parametrize(
    "po",
    sorted((BAZA / "wtyczki").glob("*/locale/*/LC_MESSAGES/django.po")),
    ids=lambda p: f"{p.parents[3].name}-{p.parents[1].name}",
)
def test_tlumaczenia_wtyczek_pelne_i_skompilowane(po):
    wpisy = polib.pofile(po)
    assert wpisy.untranslated_entries() == [] and wpisy.fuzzy_entries() == []
    mo = {e.msgid: e.msgstr for e in polib.mofile(po.with_suffix(".mo"))}
    assert {e.msgid: mo.get(e.msgid) for e in wpisy} == {
        e.msgid: e.msgstr for e in wpisy
    }
