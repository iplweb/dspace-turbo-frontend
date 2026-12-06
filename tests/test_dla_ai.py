"""Wtyczka dla_ai (/llms.txt, rekord w Markdownie) i rozszerzenia systemu
wtyczek, z których korzysta: PLIKI_GLOWNE i FORMATY_REKORDU."""

import pytest
from django.db import connection

from tests.test_wtyczki import _start, _wtyczka, wlaczone
from wtyczki.dla_ai.views import md


def _publikacja():
    with connection.cursor() as k:
        k.execute(
            """select i.uuid from item i
                 join item2bundle ib on ib.item_id = i.uuid
                 join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
                 join bitstream b on b.uuid = bb.bitstream_id
                 join bitstreamformatregistry f using (bitstream_format_id)
                where f.mimetype = 'application/pdf' and i.in_archive
                  and not i.withdrawn and i.discoverable limit 1"""
        )
        wiersz = k.fetchone()
    if not wiersz:
        pytest.skip("brak rekordu z PDF w danych demo")
    return str(wiersz[0])


def test_llms_txt():
    with wlaczone("dla_ai") as klient:
        odp = klient.get("/llms.txt")
    tekst = odp.content.decode()
    assert odp["Content-Type"].startswith("text/markdown")
    assert tekst.startswith("# ") and "\n> " in tekst
    assert "## Recent items" in tekst and ".md)" in tekst
    with wlaczone() as klient:
        assert klient.get("/llms.txt").status_code == 404


def test_rekord_md_i_accept():
    uuid = _publikacja()
    with wlaczone("dla_ai") as klient:
        html_odp = klient.get(f"/items/{uuid}", follow=True)
        sciezka = html_odp.request["PATH_INFO"]
        html = html_odp.content.decode()
        przez_md = klient.get(f"{sciezka}.md")
        przez_accept = klient.get(sciezka, HTTP_ACCEPT="text/markdown")
        przegladarka = klient.get(sciezka, HTTP_ACCEPT="text/html,*/*;q=0.8")
    assert f'<link rel="alternate" type="text/markdown" href="{sciezka}.md">' in html
    assert przez_md["Content-Type"].startswith("text/markdown")
    assert przez_md.content == przez_accept.content
    tekst = przez_md.content.decode()
    assert tekst.startswith("# ") and "## Files" in tekst and "/download)" in tekst
    assert przegladarka["Content-Type"].startswith("text/html")
    assert "Accept" in przegladarka["Vary"]


def test_md_tylko_publiczne_pliki(monkeypatch):
    from tests.test_cytowania import rekord
    from tests.test_dane_strukturalne import plik
    from turbo.widocznosc import StanPliku
    from wtyczki.dla_ai import views

    r = rekord(dc_title="T [x](javascript:alert(1))")
    r.pliki = [
        plik("a.pdf", "application/pdf"),
        plik("tajny.pdf", "application/pdf", StanPliku.ZASTRZEZONY),
    ]
    monkeypatch.setattr(views, "rekord_publiczny", lambda i, req: r)
    with wlaczone("dla_ai") as klient:
        tekst = klient.get("/items/0b3a-test.md").content.decode()
    assert "a.pdf" in tekst and "tajny" not in tekst
    assert "\\[x\\](javascript:alert(1))" in tekst  # metadane bez składni


def test_niepubliczny_rekord_404():
    with connection.cursor() as k:
        k.execute("select uuid from item where withdrawn or not in_archive limit 1")
        wiersz = k.fetchone()
    if not wiersz:
        pytest.skip("brak niepublicznych rekordów")
    with wlaczone("dla_ai") as klient:
        assert klient.get(f"/items/{wiersz[0]}.md").status_code == 404


def test_bez_formatu_kropka_to_custom_url():
    with wlaczone("dla_ai") as klient:
        assert klient.get("/items/nie.ma.takiego").status_code == 404


def test_md_escape():
    assert md("*a* [b](c) <i>") == "\\*a\\* \\[b\\](c) \\<i\\>"


@pytest.mark.parametrize(
    "deklaracja, komunikat",
    [
        ('PLIKI_GLOWNE = {"robots.txt": "views.x"}', "PLIKI_GLOWNE"),
        ('PLIKI_GLOWNE = {"a/b.txt": "views.x"}', "PLIKI_GLOWNE"),
        ('FORMATY_REKORDU = {"MD": ("text/markdown", "views.x")}', "FORMATY_REKORDU"),
        ('FORMATY_REKORDU = {"md": ("markdown", "views.x")}', "FORMATY_REKORDU"),
    ],
)
def test_zle_deklaracje_adresow(tmp_path, deklaracja, komunikat):
    katalog = _wtyczka(tmp_path, "zla", deklaracja)
    kod, wyjscie = _start({"TURBO_WTYCZKI": str(katalog)})
    assert kod != 0 and komunikat in wyjscie, wyjscie


def test_dwie_wtyczki_z_tym_samym_plikiem(tmp_path):
    a = _wtyczka(tmp_path, "a", 'PLIKI_GLOWNE = {"llms.txt": "views.x"}')
    kod, wyjscie = _start({"TURBO_WTYCZKI": f"dla_ai,{a}"})
    assert kod != 0 and "ma już wtyczka dla_ai" in wyjscie, wyjscie


@pytest.mark.parametrize(
    "n, tekst",
    [(1, "1 pozycja"), (3, "3 pozycje"), (5, "5 pozycji"), (22, "22 pozycje")],
)
def test_odmiana_liczby_pozycji(n, tekst):
    from django.utils import translation
    from django.utils.translation import ngettext

    with wlaczone("dla_ai"), translation.override("pl"):
        assert ngettext("%(n)s item", "%(n)s items", n) % {"n": n} == tekst
