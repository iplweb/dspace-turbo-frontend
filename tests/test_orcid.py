"""Wtyczka orcid i dopiski wtyczek przy wartościach pól (DOPISKI_POL,
DOPISEK_POWIAZANEGO)."""

import pytest
from django.template import Context, Template
from django.test import RequestFactory, override_settings

from tests.test_cytowania import rekord
from tests.test_wtyczki import _start, _wtyczka, wlaczone
from turbo.metadane import Wartosc
from turbo.rekord import GrupaPowiazan, Powiazany
from turbo.uklad import sekcje
from wtyczki.orcid import dopiski as D

OSOBA = "6a5f2b4c-1111-4222-8333-944455556666"
ORCID = "0000-0002-1825-0097"


@pytest.fixture
def osoby(monkeypatch):
    """Rekordy osób z „bazy”: jedna publiczna z ORCID."""
    osoba = rekord(
        "Person",
        person_identifier_orcid=f"https://orcid.org/{ORCID}",
        dspace_orcid_authenticated="2024-01-01",
    )
    osoba.uuid = OSOBA
    pytane = []

    def rekordy_publiczne(uuidy, request):
        pytane.append(list(uuidy))
        return [osoba] if OSOBA in uuidy else []

    monkeypatch.setattr(D, "rekordy_publiczne", rekordy_publiczne)
    return pytane


def _publikacja():
    r = rekord(dc_title="T")
    r.metadane["dc.contributor.author"] = [
        Wartosc("Nowak, Anna", None, OSOBA, 600, 0),
        Wartosc("Kowal, Jan", None, None, -1, 1),
        Wartosc("Zięba, Ewa", None, f"orcid::{ORCID}", 500, 2),
        Wartosc("Zły, Jan", None, "0000-0002-1825-0098", 500, 3),
    ]
    return r


def _html_autorow(r):
    s = next(
        x for x in sekcje(r) if x.zrodla and x.zrodla[0][0] == "dc.contributor.author"
    )
    szablon = Template(
        "{% load turbo %}{% for w in s.wartosci %}<p>{{ w }}{% dopisek s forloop.counter0 %}</p>{% endfor %}"
    )
    return szablon.render(
        Context({"s": s, "rekord": r, "request": RequestFactory().get("/")})
    )


def test_ikony_przy_autorach(osoby):
    with wlaczone("orcid"):
        html = _html_autorow(_publikacja())
    akapity = html.split("</p>")
    assert f"https://orcid.org/{ORCID}" in akapity[0]  # authority = UUID osoby
    assert "orcid" not in akapity[1]  # bez authority
    assert f"https://orcid.org/{ORCID}" in akapity[2]  # authority z ORCID-em
    assert "orcid" not in akapity[3]  # zła suma kontrolna
    assert len(osoby) == 1  # osoby pobrane raz na rekord


def test_tylko_uwierzytelnione(osoby):
    with wlaczone("orcid", TURBO_ORCID_TYLKO_UWIERZYTELNIONE=True):
        akapity = _html_autorow(_publikacja()).split("</p>")
    assert "orcid.org" in akapity[0]  # osoba ma dspace.orcid.authenticated
    assert "orcid.org" not in akapity[2]  # samo authority: nie wiadomo


def test_autor_encja(osoby):
    r = rekord(dc_title="T")
    r.powiazania = [
        GrupaPowiazan(
            "Authors", [Powiazany(OSOBA, "Nowak, Anna", "Person", None, "/x")], 1
        )
    ]
    szablon = Template("{% load turbo %}{% dopisek_powiazanego p %}")
    with wlaczone("orcid"):
        html = szablon.render(
            Context(
                {
                    "p": r.powiazania[0].rekordy[0],
                    "rekord": r,
                    "request": RequestFactory().get("/"),
                }
            )
        )
    assert f'href="https://orcid.org/{ORCID}"' in html and "Nowak, Anna" in html


def test_bez_wtyczki_nic():
    with override_settings(TURBO_WTYCZKI=[]):
        assert _html_autorow(_publikacja()).count("<p>") == 4
        assert "orcid" not in _html_autorow(_publikacja())


def test_nazwa_uciekana():
    html = D.ikona(ORCID, '<script>"')
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_zle_pole_w_deklaracji(tmp_path):
    k = _wtyczka(tmp_path, "zla", 'DOPISKI_POL = {"autor": "x.y"}')
    kod, wyjscie = _start({"TURBO_WTYCZKI": str(k)})
    assert kod != 0 and "DOPISKI_POL" in wyjscie
