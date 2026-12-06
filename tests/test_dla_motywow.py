"""Rdzeń dla motywów i strona rekordu: liczby i handle zbiorów, dwujęzyczne
nazwy, tłumaczenia motywu, wyłączenie czcionek z ustawień wyglądu, prawa
(dc.rights)."""

import os
import subprocess
import sys

import pytest
from django.conf import settings
from django.template import Context, Template
from django.test import override_settings
from django.utils import translation

from tests.test_cytowania import rekord
from turbo.kontenery import liczby_rekordow, zbiory_glowne
from turbo.uklad import LICENCJA, licencje, sekcje
from turbo.wyglad import css as C
from turbo.wyglad import motyw as M


def test_zbiory_maja_liczbe_rekordow_i_handle():
    glowne = zbiory_glowne()
    assert glowne and all(w.handle for w in glowne)
    liczby = liczby_rekordow()
    assert all(w.liczba == liczby.get(w.uuid, 0) for w in glowne)
    assert sum(w.liczba for w in glowne) > 0


@pytest.mark.parametrize(
    "jezyk, argument, oczekiwane",
    [
        ("pl", "", "Wydział Zarządzania"),
        ("en", "", "Faculty of Management"),
        ("en", "en,pl", "Wydział Zarządzania"),
        ("de", "", "Wydział Zarządzania"),
    ],
)
def test_czesc_nazwy(jezyk, argument, oczekiwane):
    szablon = Template(
        "{% load turbo %}{{ n|czesc_nazwy"
        + (f':"{argument}"' if argument else "")
        + " }}"
    )
    with override_settings(TURBO_LANGUAGES=["pl", "en"]), translation.override(jezyk):
        wynik = szablon.render(
            Context({"n": "Wydział Zarządzania / Faculty of Management"})
        )
        assert wynik == oczekiwane
        assert szablon.render(Context({"n": "Bez podziału"})) == "Bez podziału"


def test_czcionki_z_ustawien_wygladu_mozna_wylaczyc():
    motyw = M.zestaw("avantgarde")
    assert C.renderuj(motyw).czcionki, "zestaw bez czcionek do pobrania"
    with override_settings(TURBO_APPEARANCE_FONTS=False):
        w = C.renderuj(motyw)
    assert w.czcionki == []
    assert f"--czcionka:{C.stos_czcionek('system')}" in w.css.replace(": ", ":")


def test_tlumaczenia_z_motywu(tmp_path):
    katalog = tmp_path / "motyw" / "locale" / "pl" / "LC_MESSAGES"
    katalog.mkdir(parents=True)
    import polib

    po = polib.POFile()
    po.metadata = {"Content-Type": "text/plain; charset=UTF-8", "Language": "pl"}
    po.append(polib.POEntry(msgid="Files", msgstr="Pliki motywu"))
    po.save_as_mofile(str(katalog / "django.mo"))
    wynik = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import django; django.setup(); from django.utils import translation;"
                "translation.activate('pl'); print(translation.gettext('Files'))"
            ),
        ],
        cwd=settings.BASE_DIR,
        env={
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "turbo_site.settings",
            "TURBO_MOTYW": str(tmp_path / "motyw"),
        },
        capture_output=True,
        text=True,
        check=True,
    )
    assert wynik.stdout.strip() == "Pliki motywu"


def test_prawa_jak_w_angularze():
    para = rekord(
        dc_rights="CC BY 4.0",
        dc_rights_uri="https://creativecommons.org/licenses/by/4.0/",
    )
    assert licencje(para) == [
        ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/")
    ]
    sam_tekst = rekord(dc_rights="licencja niewyłączna", dc_rights_license="inna")
    assert licencje(sam_tekst) == [("licencja niewyłączna", None), ("inna", None)]
    rozne = rekord(dc_rights=["a", "b"], dc_rights_uri="javascript:alert(1)")
    assert licencje(rozne) == [("a", None), ("b", None), ("javascript:alert(1)", None)]
    s = [x for x in sekcje(sam_tekst) if x.rodzaj == LICENCJA]
    assert len(s) == 1 and str(s[0].etykieta) == "Rights and licensing"


def _wyglad_w_procesie(srodowisko):
    env = {k: v for k, v in os.environ.items() if not k.startswith("TURBO_APPEARANCE")}
    wynik = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import django; django.setup(); from django.conf import settings;"
                "print(settings.TURBO_APPEARANCE, settings.TURBO_APPEARANCE_FILE)"
            ),
        ],
        cwd=settings.BASE_DIR,
        env={**env, "DJANGO_SETTINGS_MODULE": "turbo_site.settings", **srodowisko},
        capture_output=True,
        text=True,
        check=False,
    )
    return wynik.returncode, wynik.stdout.strip() + wynik.stderr


def test_wyglad_z_motywu_bez_ustawien(tmp_path):
    """Motyw z appearance.json włącza go sam: przełącznik trybu jest wtedy,
    gdy ten plik na niego pozwala (wcześniej bez TURBO_APPEARANCE=file był
    wygląd DSpace'a z przełącznikiem)."""
    plik = tmp_path / "appearance.json"
    plik.write_text('{"scheme": {"default": "light", "toggle": false}}')
    kod, wyjscie = _wyglad_w_procesie({"TURBO_MOTYW": str(tmp_path)})
    assert (kod, wyjscie) == (0, f"file {plik}")
    kod, wyjscie = _wyglad_w_procesie(
        {"TURBO_MOTYW": str(tmp_path), "TURBO_APPEARANCE": "panel"}
    )
    assert wyjscie.startswith("panel ")


def test_brak_pliku_wygladu_to_blad_startu(tmp_path):
    kod, wyjscie = _wyglad_w_procesie(
        {"TURBO_APPEARANCE": "file", "TURBO_APPEARANCE_FILE": str(tmp_path / "x.json")}
    )
    assert kod != 0 and "nie ma pliku" in wyjscie, wyjscie


def test_brak_katalogu_motywu_to_blad_startu(tmp_path):
    kod, wyjscie = _wyglad_w_procesie({"TURBO_MOTYW": str(tmp_path / "nie-ma")})
    assert kod != 0 and "nie ma katalogu" in wyjscie, wyjscie


def test_wdroz_kopiuje_appearance_json_motywu():
    """rsync w deploy/wdroz.sh pomijał każdy appearance.json, także motywu:
    na serwerze był wtedy wygląd DSpace'a z przełącznikiem trybu."""
    skrypt = (settings.BASE_DIR / "deploy" / "wdroz.sh").read_text()
    assert "--exclude /appearance.json" in skrypt
    assert "--exclude appearance.json" not in skrypt


def test_gitignore_nie_pomija_appearance_json_motywow():
    """Bez kotwicy git pomijał appearance.json w każdym katalogu motywu."""
    wynik = subprocess.run(
        ["git", "check-ignore", "-q", "motywy/x/appearance.json"],
        cwd=settings.BASE_DIR,
        check=False,
    )
    assert wynik.returncode == 1  # 1 = nie jest ignorowany


def test_adres_publiczny_zamiast_hosta():
    """TURBO_PUBLIC_URL: adresy bezwzględne nie zależą od nagłówka Host."""
    from django.test import Client

    with override_settings(
        TURBO_PUBLIC_URL="https://repo.example.edu",
        ALLOWED_HOSTS=["repo.example.edu"],
    ):
        tekst = Client(HTTP_HOST="127.0.0.1:8100").get("/robots.txt").content
    assert b"Sitemap: https://repo.example.edu/sitemap_index.xml" in tekst


def test_zly_adres_publiczny_to_blad_startu():
    kod, wyjscie = _wyglad_w_procesie({"TURBO_PUBLIC_URL": "repo.example.edu/x"})
    assert kod != 0 and "TURBO_PUBLIC_URL" in wyjscie
