"""Rekord Turbo → schema.org JSON-LD, jak StructuredDataService w forku
dspace-angular WSB-NLU (src/app/core/metadata/structured-data.service.ts).

Typ i pola bibliograficzne z wtyczki cytowania (csl.py: typy COAR, polskie
etykiety, prace dyplomowe po nazwie); ta wtyczka nie musi być włączona.

Wymagania Google (developers.google.com/search/docs/appearance/structured-data):
VideoObject potrzebuje name, thumbnailUrl i uploadDate, Dataset name
i description (50–5000 znaków). Bez nich rekord dostaje CreativeWork: zamiast
błędu w Search Console zwykły opis.
"""

import json
import re

from django.utils.html import strip_tags
from django.utils.safestring import mark_safe

from turbo.rekord import Rekord
from turbo.uklad import licencje
from turbo.widocznosc import StanPliku, widocznosc_pliku
from wtyczki.cytowania import csl as C

TYPY = {
    "article-journal": "ScholarlyArticle",
    "article": "ScholarlyArticle",
    "paper-conference": "ScholarlyArticle",
    "thesis": "Thesis",
    "book": "Book",
    "chapter": "Chapter",
    "dataset": "Dataset",
    "report": "Report",
    "article-magazine": "Article",
    "review": "ScholarlyArticle",
    "motion_picture": "VideoObject",
}
WIDEO = re.compile(r"video|wideo|film|nagranie|c_12ce", re.IGNORECASE)
MAKS_PLIKOW = 20

# Jak django.utils.html.json_script: JSON w <script> nie może zamknąć znacznika.
_UCIECZKI = {ord(">"): "\\u003E", ord("<"): "\\u003C", ord("&"): "\\u0026"}


def skrypt(dane: dict) -> str:
    tekst = json.dumps(dane, ensure_ascii=False, separators=(",", ":"))
    return mark_safe(
        '<script type="application/ld+json">' + tekst.translate(_UCIECZKI) + "</script>"
    )


def _data(csl_data: dict | None) -> str | None:
    # Data, której CSL nie rozłożył na części, przychodzi jako {"raw": …} albo
    # {"literal": …} (wtyczki/cytowania/csl.py); schema.org chce daty ISO 8601,
    # więc taką datę pomijamy, zamiast zgadywać.
    if not csl_data or not csl_data.get("date-parts"):
        return None
    czesci = csl_data["date-parts"][0]
    return "-".join(f"{c:04d}" if i == 0 else f"{c:02d}" for i, c in enumerate(czesci))


def _osoba(o: dict) -> dict:
    if "literal" in o:
        return {"@type": "Person", "name": o["literal"]}
    imie, nazwisko = o.get("given"), o.get("family")
    wynik = {"@type": "Person", "name": " ".join(x for x in (imie, nazwisko) if x)}
    if imie:
        wynik["givenName"] = imie
    if nazwisko:
        wynik["familyName"] = nazwisko
    return wynik


def _jezyk(tekst: str | None) -> str | None:
    """BCP 47 z dc.language.iso („pl”, „en_US”); „other”, „*” itp. pominięte."""
    if tekst and re.fullmatch(r"[a-zA-Z]{2,3}([_-][a-zA-Z]{2})?", tekst):
        return tekst.replace("_", "-")
    return None


def _strony(page: str | None) -> dict:
    if not page:
        return {}
    if m := re.fullmatch(r"(\w+)[–-](\w+)", page):
        return {"pageStart": m.group(1), "pageEnd": m.group(2), "pagination": page}
    return {"pagination": page}


def _miniatura(rekord: Rekord, adres) -> str | None:
    uuid = rekord.miniatura
    if uuid and widocznosc_pliku(uuid).stan == StanPliku.PUBLICZNY:
        return adres(f"/__turbo__/miniatura/{uuid}")
    return None


def _typ(rekord: Rekord, csl: dict, publiczne) -> str:
    if (
        csl["type"] == "motion_picture"
        or any(WIDEO.search(t) for t in rekord.wartosci("dc.type"))
        or any((p.mimetype or "").startswith("video/") for p in publiczne)
    ):
        return "VideoObject"
    return TYPY.get(csl["type"], "CreativeWork")


def _encja(rekord: Rekord, url: str) -> dict | None:
    """Encje Person i OrgUnit: osoba i organizacja; inne encje bez danych."""
    d = {"@context": "https://schema.org", "@id": url, "url": url}
    if rekord.typ == "Person":
        imie = rekord.pierwsza("person.givenName")
        nazwisko = rekord.pierwsza("person.familyName")
        nazwa = " ".join(x for x in (imie, nazwisko) if x) or rekord.pierwsza(
            "dc.title"
        )
        if not nazwa:
            return None
        d |= {"@type": "Person", "name": nazwa}
        if imie:
            d["givenName"] = imie
        if nazwisko:
            d["familyName"] = nazwisko
        if stanowisko := rekord.pierwsza("person.jobTitle"):
            d["jobTitle"] = stanowisko
        if orcid := rekord.pierwsza("person.identifier.orcid"):
            orcid = orcid.rsplit("/", 1)[-1]
            d["sameAs"] = f"https://orcid.org/{orcid}"
            d["identifier"] = {
                "@type": "PropertyValue",
                "propertyID": "ORCID",
                "value": orcid,
            }
        return d
    if rekord.typ == "OrgUnit":
        nazwa = rekord.pierwsza("organization.legalName", "dc.title")
        if not nazwa:
            return None
        d |= {"@type": "Organization", "name": nazwa}
        if opis := rekord.pierwsza("dc.description"):
            d["description"] = strip_tags(opis)[:5000]
        return d
    return None


def json_ld(rekord: Rekord, adres) -> dict | None:
    """``adres``: ścieżka → pełny adres (request.build_absolute_uri).
    None dla encji innych niż publikacja, osoba i jednostka (projekt,
    czasopismo, tom...)."""
    if rekord.typ not in (None, "Publication"):
        return _encja(rekord, adres(rekord.sciezka))
    csl = C.rekord_csl(rekord)
    publiczne = [p for p in rekord.pliki if p.publiczny][:MAKS_PLIKOW]
    typ = _typ(rekord, csl, publiczne)
    url = adres(rekord.sciezka)
    opis = strip_tags(csl.get("abstract") or rekord.pierwsza("dc.description") or "")
    miniatura = _miniatura(rekord, adres)

    # Wymagane pola Google; bez nich ogólny CreativeWork.
    if typ == "VideoObject" and not miniatura:
        typ = "CreativeWork"
    if typ == "Dataset" and len(opis) < 50:
        typ = "CreativeWork"

    d = {"@context": "https://schema.org", "@type": typ, "@id": url, "url": url}
    if tytul := csl.get("title"):
        d["name"] = tytul
        if typ == "ScholarlyArticle":
            d["headline"] = tytul[:110]
    if autorzy := [_osoba(a) for a in csl.get("author", [])]:
        d["creator" if typ == "Dataset" else "author"] = autorzy
    if redaktorzy := [_osoba(a) for a in csl.get("editor", [])]:
        d["editor"] = redaktorzy
    if wydano := _data(csl.get("issued")):
        d["datePublished"] = wydano
    if rekord.ostatnia_zmiana:
        d["dateModified"] = rekord.ostatnia_zmiana.isoformat()
    if wydawca := csl.get("publisher"):
        d["publisher"] = {
            "@type": "EducationalOrganization" if typ == "Thesis" else "Organization",
            "name": wydawca,
        }
    if opis:
        d["description"] = opis[:5000]
        if csl.get("abstract"):
            d["abstract"] = opis
    if slowa := rekord.wartosci("dc.subject"):
        d["keywords"] = slowa
    if jezyk := _jezyk(csl.get("language")):
        d["inLanguage"] = jezyk
    if licencja := next((a for _, a in licencje(rekord) if a), None):
        d["license"] = licencja
    if miniatura:
        d["thumbnailUrl"] = miniatura
        d["image"] = miniatura

    identyfikatory = []
    if doi := csl.get("DOI"):
        identyfikatory.append(
            {"@type": "PropertyValue", "propertyID": "DOI", "value": doi}
        )
        d["sameAs"] = f"https://doi.org/{doi}"
    if handle := rekord.handle:
        identyfikatory.append(
            {"@type": "PropertyValue", "propertyID": "Handle", "value": handle}
        )
    if isbn := csl.get("ISBN"):
        identyfikatory.append(
            {"@type": "PropertyValue", "propertyID": "ISBN", "value": isbn}
        )
    if identyfikatory:
        d["identifier"] = identyfikatory

    calosc = csl.get("container-title")
    if typ == "ScholarlyArticle":
        d.update(_strony(csl.get("page")))
        if calosc:
            czasopismo = {"@type": "Periodical", "name": calosc}
            if issn := csl.get("ISSN"):
                czasopismo["issn"] = issn
            d["isPartOf"] = czasopismo
    elif typ == "Chapter":
        d.update(_strony(csl.get("page")))
        if calosc:
            d["isPartOf"] = {"@type": "Book", "name": calosc}
    elif typ == "Book" and (isbn := csl.get("ISBN")):
        d["isbn"] = isbn
    elif typ == "Thesis" and (stopien := rekord.pierwsza("thesis.degree.name")):
        d["inSupportOf"] = stopien

    pliki = [
        {
            "@type": "DataDownload" if typ == "Dataset" else "MediaObject",
            "name": p.nazwa,
            "contentUrl": adres(f"/bitstreams/{p.uuid}/download"),
            "encodingFormat": p.mimetype or "application/octet-stream",
            "contentSize": str(p.rozmiar),
        }
        for p in publiczne
    ]
    if typ == "VideoObject":
        # Google: uploadDate z datą i godziną; dc.date.accessioned to chwila
        # wprowadzenia do repozytorium.
        d["uploadDate"] = (
            rekord.pierwsza("dc.date.accessioned") or wydano or d.get("dateModified")
        )
        if wideo := next(
            (p for p in pliki if p["encodingFormat"].startswith("video/")), None
        ):
            d["contentUrl"] = wideo["contentUrl"]
            d["encodingFormat"] = wideo["encodingFormat"]
    elif typ == "Dataset" and pliki:
        d["distribution"] = pliki
    elif pliki:
        d["encoding"] = pliki
    return d
