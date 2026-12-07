"""Strona wyszukiwania jak ds-search w Angularze: filtry, ustawienia, widoki."""

import re

import pytest
from django.test import Client, override_settings

from turbo.views_szukaj import NA_STRONIE_WYSZUKIWANIA

USTAWIENIA = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": False,
    "TURBO_CACHE": False,
    "TURBO_PANEL_URL": "https://panel.test",
}


@pytest.fixture
def klient():
    with override_settings(**USTAWIENIA):
        yield Client()


def _html(klient, adres, **kw):
    odp = klient.get(adres, **kw)
    assert odp.status_code == 200
    return odp.content.decode()


def test_uklad_jak_angular(klient):
    html = _html(klient, "/search")
    # Lewa kolumna: przełącznik widoku, filtry, ustawienia; prawa: pole i wyniki.
    lewa, prawa = html.split('<div class="tresc">', 1)
    assert 'class="widoki"' in lewa and "Filters" in lewa and "Settings" in lewa
    assert 'name="query"' in prawa and "Search Results" in prawa
    assert re.search(r"Now showing 1 - 10 of \d+", prawa)


def test_fasety_zwijane_z_polami_zaznaczenia(klient):
    html = _html(klient, "/search")
    assert re.search(r'<details class="faseta" data-faseta="author" open>', html)
    assert re.search(r'<details class="faseta" data-faseta="subject">', html)
    assert 'role="checkbox" aria-checked="false"' in html


def test_wybrana_wartosc_na_gorze_i_odznaczenie(klient):
    html = _html(klient, "/search?f.subject=repositories,equals")
    faseta = html.split('data-faseta="subject"', 1)[1].split("</details>", 1)[0]
    pierwsza = re.search(r'<li><a href="([^"]*)"[^>]*aria-checked="(\w+)"', faseta)
    assert pierwsza.group(2) == "true"
    assert "f.subject" not in pierwsza.group(1)  # odznaczenie usuwa filtr
    assert "repositories" in faseta.split("</li>", 1)[0]


def test_pokaz_wiecej_i_mniej(klient):
    html = _html(klient, "/search")
    faseta = html.split('data-faseta="author"', 1)[1].split("</details>", 1)[0]
    ile = faseta.count('role="checkbox"')
    wiecej = re.search(r'<a href="([^"]*fp\.author=2[^"]*)"', faseta).group(1)
    html2 = _html(klient, wiecej.replace("&amp;", "&"))
    faseta2 = html2.split('data-faseta="author"', 1)[1].split("</details>", 1)[0]
    assert faseta2.count('role="checkbox"') == 2 * ile
    assert "Collapse" in faseta2  # „Pokaż mniej”


def test_podpowiedzi_wartosci_fasety(klient):
    html = _html(klient, "/__turbo__/faseta/author?fs.author=sim&sciezka=/search")
    assert "Simmons, Cameron" in html
    assert "f.author=Simmons%2C+Cameron%2Cequals" in html
    assert klient.get("/__turbo__/faseta/nieznana?fs.nieznana=x").status_code == 404


def test_wpisany_tekst_fasety_jako_filtr_query(klient):
    odp = klient.get("/search?fs.author=Sim&query=x")
    assert odp.status_code == 302
    assert odp["Location"] == "/search?query=x&f.author=Sim%2Cquery"


def test_zakres_dat(klient):
    html = _html(klient, "/search?f.dateIssued.min=2000&f.dateIssued.max=2010")
    assert 'name="f.dateIssued.min" value="2000"' in html
    assert re.search(r'class="filtr" href="/search"[^>]*>[^<]*2000–2010 ×', html)
    # Przedział z fasety dat to też min/max, jak w Angularze.
    assert re.search(
        r'href="/search\?f\.dateIssued\.min=\d+&amp;f\.dateIssued\.max=', html
    )


def test_sortowanie_i_wynikow_na_stronie(klient):
    html = _html(klient, "/search")
    sort = html.split('id="wyszukiwanie-sortowanie"', 1)[1].split("</select>", 1)[0]
    assert re.findall(r'value="([^"]+)"', sort)[0] == "score,DESC"
    assert 'value="dc.title,ASC"' in sort
    rpp = html.split('id="wyszukiwanie-na-stronie"', 1)[1].split("</select>", 1)[0]
    assert [int(n) for n in re.findall(r'value="(\d+)"', rpp)] == list(
        NA_STRONIE_WYSZUKIWANIA
    )
    assert '<option value="10" selected>' in rpp
    odp = klient.get("/search?spc.sort=dc.title,ASC")
    assert odp["Location"] == "/search?spc.sf=dc.title&spc.sd=ASC"


def test_widok_siatki(klient):
    lista = _html(klient, "/search")
    siatka = _html(klient, "/search?view=grid")
    assert 'class="wyniki siatka"' in siatka and 'class="wyniki siatka"' not in lista
    assert re.search(r'href="/search\?view=grid"[^>]*aria-current', lista) is None
    assert re.search(r'href="/search\?view=grid"[^>]*aria-current="true"', siatka)


def test_lista_zbiorow_tytul_jak_angular(klient):
    html = _html(klient, "/community-list")
    assert "<h1>List of Communities</h1>" in html
    html = _html(klient, "/community-list", HTTP_ACCEPT_LANGUAGE="pl")
    assert "Lista zbiorów" in html


def test_plik_glowny_z_plakietka(klient):
    from turbo.baza import wiersz

    w = wiersz(
        """
        select ib.item_id, b.uuid from bundle bu
          join item2bundle ib on ib.bundle_id = bu.uuid
          join item i on i.uuid = ib.item_id
          join bitstream b on b.uuid = bu.primary_bitstream_id
         where i.in_archive and not i.withdrawn and i.discoverable
           and not b.deleted
         limit 1
        """
    )
    if w is None:
        pytest.skip("dane demo nie mają pliku głównego")
    odp = klient.get(f"/items/{w[0]}", follow=True)
    html = odp.content.decode()
    assert html.count('class="plakietka plakietka-glowna">Primary</span>') == 1
    pelna = klient.get(f"{odp.request['PATH_INFO']}/full").content.decode()
    assert 'plakietka-glowna">' not in pelna  # jak Angular: tylko prosta strona


def test_wiersz_wyniku_jak_angular(klient):
    """Wiersz wyniku: miniatura albo zastępnik, plakietka typu, tytuł, meta,
    skrót do rozwinięcia (ds-item-search-result-list-element)."""
    html = _html(klient, "/search")
    wiersz = html.split('<li class="wynik">')[1].split("</li>")[0]
    assert 'class="wynik-miniatura"' in wiersz
    assert re.search(r'<span class="typ">[^<]+</span>', wiersz)
    assert 'class="wynik-tytul"' in wiersz
    if 'class="skrot"' in wiersz:
        assert 'data-zwin="3"' in wiersz


def test_okruszki_na_wyszukiwaniu(klient):
    """Okruszki „Strona główna › Szukaj” jak ds-breadcrumbs."""
    html = _html(klient, "/search")
    okruszki = html.split('class="okruszki"')[1].split("</ol>")[0]
    assert '<a href="/home">Home</a>' in okruszki
    assert '<li aria-current="page" title="Search">Search</li>' in okruszki


def test_wybor_zakresu_przy_polu(klient):
    """Lista „All of DSpace” + zbiory i kolekcje ustawia parametr scope."""
    html = _html(klient, "/search")
    assert '<select class="zakres" name="scope"' in html
    assert re.search(r'<option value="[0-9a-f-]{36}">', html)
    # W zakładce zbioru zakres jest stały (ukryte pole), bez listy.
    assert 'type="hidden" name="scope"' not in html


def test_autorzy_wyniku_jak_angular():
    """searchResult.authorMetadata: author, creator, potem dc.contributor.*
    alfabetycznie; bez wartości zastępczej relacji."""
    from turbo.metadane import Wartosc
    from turbo.rekord import ZASTEPCZA, autorzy_wyniku

    def w(*teksty):
        return [Wartosc(t, None, None, -1, i, None) for i, t in enumerate(teksty)]

    md = {
        "dc.contributor.other": w("Inny"),
        "dc.contributor.advisor": w("Promotor, P."),
        "dc.creator": w("Twórca"),
        "dc.contributor.author": w("Wańczyk, Karolina", ZASTEPCZA),
        "dc.contributor": w("Bez kwalifikatora"),
    }
    assert autorzy_wyniku(md) == [
        "Wańczyk, Karolina",
        "Twórca",
        "Promotor, P.",
        "Inny",
    ]


def test_wiersz_wyniku_piec_osob_reszta_po_rozwinieciu():
    from django.template.loader import render_to_string

    osoby = [f"Osoba {i}" for i in range(1, 8)]
    html = render_to_string(
        "turbo/_lista_wynikow.html",
        {"wyniki": [{"sciezka": "/items/x", "nazwa": "T", "autorzy": osoby}]},
    )
    meta = html.split('<div class="wynik-meta">')[1].split("</div>")[0]
    assert meta == (
        "Osoba 1; Osoba 2; Osoba 3; Osoba 4; Osoba 5"
        '<span class="wynik-reszta">; Osoba 6; Osoba 7</span>'
    )
