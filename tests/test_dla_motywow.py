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
