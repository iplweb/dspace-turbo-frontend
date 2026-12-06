"""Ikona ORCID iD przy autorach. Skąd ORCID (DSpace 10):

- wartość pola z authority = UUID rekordu osoby (Person) → jego
  person.identifier.orcid;
- authority, które samo jest ORCID-em (niektóre konfiguracje authority ORCID);
- autorzy jako encje (relacja isAuthorOfPublication) → rekord osoby.

Rekordy osób tylko przez turbo.wtyczki.rekordy_publiczne: ORCID osoby, której
rekord nie jest publiczny, się nie pokazuje.
"""

import re
import uuid as uuid_mod

from django.conf import settings
from django.templatetags.static import static
from django.utils.html import format_html

from turbo.wtyczki import rekordy_publiczne

ORCID = re.compile(r"(\d{4}-\d{4}-\d{4}-\d{3}[\dX])")
POLA_AUTOROW = tuple(
    p for p in (
        "dc.contributor.author", "dc.creator", "dc.contributor.editor",
        "dc.contributor.advisor",
    )
)  # fmt: skip


def poprawny(orcid: str) -> bool:
    """Suma kontrolna ISO 7064 11,2 (https://support.orcid.org/hc/en-us/articles/360006897674)."""
    cyfry = orcid.replace("-", "")
    suma = 0
    for c in cyfry[:-1]:
        suma = (suma + int(c)) * 2
    reszta = (12 - suma % 11) % 11
    return cyfry[-1] == ("X" if reszta == 10 else str(reszta))


def z_tekstu(tekst: str | None) -> str | None:
    if tekst and (m := ORCID.search(tekst)) and poprawny(m.group(1)):
        return m.group(1)
    return None


def ikona(orcid: str, nazwa: str = "") -> str:
    opis = f"ORCID iD: {orcid}" + (f" ({nazwa})" if nazwa else "")
    return format_html(
        '<a class="orcid" href="https://orcid.org/{}" title="{}" aria-label="{}">'
        '<img src="{}" alt="" width="16" height="16"></a>',
        orcid,
        opis,
        opis,
        static("orcid/orcid.svg"),
    )


def orcid_osoby(osoba) -> str | None:
    if settings.TURBO_ORCID_TYLKO_UWIERZYTELNIONE and not osoba.pierwsza(
        "dspace.orcid.authenticated"
    ):
        return None
    return z_tekstu(osoba.pierwsza("person.identifier.orcid"))


def _jako_uuid(tekst):
    try:
        return str(uuid_mod.UUID(tekst))
    except TypeError, ValueError:
        return None


def _orcidy_osob(rekord, request) -> dict[str, str]:
    """UUID osoby → ORCID dla osób wskazanych w rekordzie; liczone raz na rekord."""
    if (gotowe := getattr(rekord, "_orcid_osob", None)) is not None:
        return gotowe
    uuidy = {
        u
        for p in POLA_AUTOROW
        for w in rekord.metadane.get(p, [])
        if (u := _jako_uuid(w.authority))
    }
    uuidy |= {r.uuid for g in rekord.powiazania for r in g.rekordy if r.typ == "Person"}
    wynik = {}
    if uuidy and request is not None:
        for osoba in rekordy_publiczne(sorted(uuidy), request):
            if osoba.typ == "Person" and (orcid := orcid_osoby(osoba)):
                wynik[osoba.uuid] = orcid
    rekord._orcid_osob = wynik
    return wynik


def autor(rekord, pole, wartosc, request) -> str:
    if rekord is None:
        return ""
    if (u := _jako_uuid(wartosc.authority)) is not None:
        orcid = _orcidy_osob(rekord, request).get(u)
    elif settings.TURBO_ORCID_TYLKO_UWIERZYTELNIONE:
        orcid = None  # samo authority nie mówi, czy ORCID potwierdzono
    else:
        orcid = z_tekstu(wartosc.authority)
    return ikona(orcid, wartosc.wartosc) if orcid else ""


def powiazany(rekord, powiazany, request) -> str:
    if rekord is None or powiazany.typ != "Person":
        return ""
    orcid = _orcidy_osob(rekord, request).get(powiazany.uuid)
    return ikona(orcid, powiazany.nazwa) if orcid else ""


def orcid_osoby_pole(rekord, pole, wartosc, request) -> str:
    """Na stronie osoby: ikona z linkiem przy jej polu ORCID."""
    if rekord is None or orcid_osoby(rekord) is None:
        return ""
    orcid = z_tekstu(wartosc.wartosc)
    return ikona(orcid) if orcid else ""
