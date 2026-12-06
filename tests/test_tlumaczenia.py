"""Tłumaczenia: każdy tekst interfejsu ma tłumaczenie, a .mo jest aktualne."""

import shutil
from pathlib import Path

import polib
import pytest
from django.conf import settings
from django.core.management import call_command
from django.test import override_settings

LOCALE = Path(settings.BASE_DIR) / "locale"
IGNOROWANE = ["*.venv*", "staticroot*", "tests*", "bin*", "deploy*", "wtyczki*"]


@pytest.fixture(scope="module")
def swieze(tmp_path_factory, monkeypatch_modul):
    """makemessages na kopii locale/: to samo, co zrobiłoby ``make messages``."""
    if not shutil.which("xgettext"):
        pytest.skip("brak gettext (xgettext)")
    kopia = tmp_path_factory.mktemp("locale") / "locale"
    shutil.copytree(LOCALE, kopia)
    monkeypatch_modul.chdir(settings.BASE_DIR)
    with override_settings(LOCALE_PATHS=[kopia]):
        call_command(
            "makemessages",
            all=True,
            no_obsolete=True,
            ignore_patterns=IGNOROWANE,
            verbosity=0,
        )
    return kopia


@pytest.fixture(scope="module")
def monkeypatch_modul():
    with pytest.MonkeyPatch.context() as mp:
        yield mp


def _jezyki():
    return sorted(p.name for p in LOCALE.iterdir() if (p / "LC_MESSAGES").is_dir())


@pytest.mark.parametrize("jezyk", _jezyki())
def test_wszystko_przetlumaczone(swieze, jezyk):
    po = polib.pofile(swieze / jezyk / "LC_MESSAGES" / "django.po")
    brak = [(e.msgctxt, e.msgid) for e in po.untranslated_entries()]
    rozmyte = [(e.msgctxt, e.msgid) for e in po.fuzzy_entries()]
    assert brak == [], "bez tłumaczenia — uruchom make messages i uzupełnij .po"
    assert rozmyte == []


@pytest.mark.parametrize("jezyk", _jezyki())
def test_po_i_mo_aktualne(swieze, jezyk):
    katalog = LOCALE / jezyk / "LC_MESSAGES"
    oczekiwane = {
        (e.msgctxt, e.msgid): e.msgstr
        for e in polib.pofile(swieze / jezyk / "LC_MESSAGES" / "django.po")
        if not e.msgid_plural
    }
    w_repo = {
        (e.msgctxt, e.msgid): e.msgstr for e in polib.pofile(katalog / "django.po")
    }
    assert set(oczekiwane) == set(w_repo), "django.po nieaktualny: make messages"
    mo = {(e.msgctxt, e.msgid): e.msgstr for e in polib.mofile(katalog / "django.mo")}
    assert {k: mo.get(k) for k in oczekiwane} == oczekiwane, (
        "django.mo nieaktualny: make messages"
    )
