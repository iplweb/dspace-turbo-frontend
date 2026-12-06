"""Strony /info/* z motywu, stopka (link do projektu, ustawienia cookies)
i plakietki z liczbą pozycji jak w Angularze."""

import copy
import re

import pytest
from django.conf import settings
from django.test import Client, override_settings

from tests.test_wtyczki import wlaczone
from turbo.kontenery import liczby_rekordow

USTAWIENIA = {
    "ALLOWED_HOSTS": ["testserver"],
    "TURBO_STATYSTYKI": False,
    "TURBO_CACHE": False,
    "TURBO_PANEL_URL": "https://panel.test",
}

STRONA_MOTYWU = (
    '{% extends "turbo/info.html" %}'
    "{% block tytul %}Polityka cookies{% endblock %}"
    "{% block info %}<h1>Polityka cookies motywu</h1><p>{{ nazwa }}</p>{% endblock %}"
)


@pytest.fixture
def klient():
    with override_settings(**USTAWIENIA):
        yield Client()


@pytest.fixture
def motyw(tmp_path):
    """Katalog szablonów motywu z pierwszeństwem przed rdzeniem."""
    strony = tmp_path / "turbo" / "info" / "strony"
    strony.mkdir(parents=True)
    szablony = copy.deepcopy(settings.TEMPLATES)
    szablony[0]["DIRS"] = [tmp_path, *szablony[0]["DIRS"]]
    with override_settings(**USTAWIENIA, TEMPLATES=szablony):
        yield strony


def test_strona_info_z_motywu(motyw):
    (motyw / "cookies.html").write_text(STRONA_MOTYWU)
    odp = Client().get("/info/cookies")
    html = odp.content.decode()
    assert odp.status_code == 200
    assert "<h1>Polityka cookies motywu</h1>" in html
    assert "<title>Polityka cookies</title>" in html


def test_strona_info_bez_szablonu_w_panelu(klient):
    odp = klient.get("/info/cookies")
    assert odp.status_code == 302
    assert odp["Location"] == "https://panel.test/info/cookies"
    assert klient.get("/info/accessibility")["Location"] == (
        "https://panel.test/info/accessibility"
    )


@pytest.mark.parametrize("nazwa", ["privacy", "end-user-agreement"])
def test_strona_motywu_wygrywa_z_metadanymi(motyw, nazwa):
    (motyw / f"{nazwa}.html").write_text(
        '{% extends "turbo/info.html" %}{% block info %}<h1>Z motywu</h1>{% endblock %}'
    )
    html = Client().get(f"/info/{nazwa}").content.decode()
    assert "<h1>Z motywu</h1>" in html
    assert "Agreement to terms" not in html and "Children under the age" not in html


def test_stopka_linkuje_do_projektu(klient):
    html = klient.get("/info/privacy").content.decode()
    assert (
        '<a href="https://github.com/iplweb/dspace-turbo-frontend">'
        "dspace turbo frontend</a>" in html
    )
    assert "data-zgoda-pokaz" not in html  # bez wtyczki zgoda_cookies


def test_ustawienia_cookies_w_stopce_z_wtyczka():
    with wlaczone("zgoda_cookies") as klient:
        html = klient.get("/info/privacy").content.decode()
    stopka = html[html.index('<footer class="stopka">') :]
    assert '<a href="#zgoda" data-zgoda-pokaz>' in stopka
    assert html.count("data-zgoda-pokaz>") == 1


def test_plakietki_z_liczba_pozycji(klient):
    liczby = liczby_rekordow()
    html = klient.get("/community-list").content.decode()
    plakietki = re.findall(r'<span class="plakietka">(\d+)</span>', html)
    assert plakietki, "drzewo zbiorów bez plakietek"
    assert sum(map(int, plakietki)) >= max(liczby.values())


def test_plakietki_w_fasetach(klient):
    html = klient.get("/search").content.decode()
    assert re.search(r'<span class="plakietka">\d+</span></li>', html)
