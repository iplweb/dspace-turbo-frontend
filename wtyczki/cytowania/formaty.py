"""Cytowanie w stylach CSL (citeproc-py) oraz pliki BibTeX i RIS z CSL-JSON."""

import re
import threading
import unicodedata
import warnings
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import nh3
from citeproc import (
    Citation,
    CitationItem,
    CitationStylesBibliography,
    CitationStylesStyle,
    formatter,
)
from citeproc.source.json import CiteProcJSON
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from . import poprawki

poprawki.zastosuj()

STYLE = Path(__file__).resolve().parent / "style"

# Style z forka WSB-NLU (citation-js), pliki z github.com/citation-style-language/styles.
WBUDOWANE = {
    "apa": ("APA 7", "apa.csl"),
    "mla": ("MLA 9", "modern-language-association.csl"),
    "chicago": ("Chicago", "chicago-notes-bibliography-17th-edition.csl"),
    "harvard": ("Harvard", "harvard-cite-them-right.csl"),
    "vancouver": ("Vancouver", "nlm-citation-sequence.csl"),
    "ieee": ("IEEE", "ieee.csl"),
}


@dataclass(frozen=True)
class Styl:
    klucz: str
    etykieta: str
    plik: Path


def _tytul_csl(plik: Path) -> str:
    m = re.search(r"<title>([^<]+)</title>", plik.read_text(encoding="utf-8"))
    return m.group(1).strip() if m else plik.stem


@lru_cache(maxsize=4)
def _style(wpisy: str) -> tuple[Styl, ...]:
    wynik = []
    for wpis in (w.strip() for w in wpisy.split(",")):
        if not wpis:
            continue
        if wpis in WBUDOWANE:
            etykieta, plik = WBUDOWANE[wpis]
            wynik.append(Styl(wpis, etykieta, STYLE / plik))
            continue
        plik = (Path(settings.BASE_DIR) / wpis).resolve()
        if plik.suffix != ".csl" or not plik.is_file():
            raise ImproperlyConfigured(
                f"TURBO_CYTOWANIA_STYLE: „{wpis}” to ani styl wbudowany "
                f"({', '.join(WBUDOWANE)}), ani plik .csl"
            )
        wynik.append(Styl(plik.stem, _tytul_csl(plik), plik))
    return tuple(wynik)


def style() -> tuple[Styl, ...]:
    """Style z TURBO_CYTOWANIA_STYLE, w tej kolejności."""
    return _style(settings.TURBO_CYTOWANIA_STYLE)


@lru_cache(maxsize=32)
def _styl_csl(plik: Path, jezyk: str) -> CitationStylesStyle:
    """Styl z terminami w języku strony; „pl” → pl-PL, nieznany → en-US
    (wybór locale robi citeproc-py, jak w CSL)."""
    with warnings.catch_warnings():
        # citeproc-py ostrzega o każdym nieobsługiwanym elemencie CSL 1.0.2.
        warnings.simplefilter("ignore")
        return CitationStylesStyle(str(plik), locale=jezyk, validate=False)


# Obiekty stylu citeproc-py trzymają stan renderowania: jeden wątek naraz.
_blokada = threading.Lock()

NUMER = re.compile(r"^\s*(\[1\]|1\.)\s*")
DOZWOLONE_ZNACZNIKI = {"i", "b", "sup", "sub", "u"}


# citeproc-py wstawia wartości do HTML bez escape'owania. Znaki HTML z metadanych
# zamieniamy na znaki z obszaru prywatnego Unicode (zmiana wielkości liter ich
# nie rusza), a po renderowaniu na encje.
DO_CITEPROC = str.maketrans({"&": "\ue000", "<": "\ue001", ">": "\ue002"})
Z_CITEPROC = str.maketrans({"\ue000": "&amp;", "\ue001": "&lt;", "\ue002": "&gt;"})


def _zabezpiecz(wartosc):
    if isinstance(wartosc, str):
        return wartosc.translate(DO_CITEPROC)
    if isinstance(wartosc, list):
        return [_zabezpiecz(w) for w in wartosc]
    if isinstance(wartosc, dict):
        return {k: _zabezpiecz(w) for k, w in wartosc.items()}
    return wartosc


def cytowanie(csl: dict, styl: Styl, jezyk: str) -> str:
    """Pozycja bibliografii w HTML (tylko <i>, <b>, <sup>, <sub>, <u>).

    citeproc-py daje czasem pustą bibliografię (Chicago, "document" bez daty):
    wtedy drugi raz jako "report" (najbliższy ogólny typ), a w końcu "".
    """
    tekst = _pozycja(_zabezpiecz(csl), styl, jezyk)
    if tekst is None and csl.get("type") != "report":
        tekst = _pozycja(_zabezpiecz({**csl, "type": "report"}), styl, jezyk)
    if tekst is None:
        return ""
    # Styl numeryczny daje „[1]” albo „1.”: w pojedynczym cytowaniu zbędne.
    tekst = NUMER.sub("", tekst).translate(Z_CITEPROC)
    return nh3.clean(tekst, tags=DOZWOLONE_ZNACZNIKI, attributes={})


def _pozycja(csl: dict, styl: Styl, jezyk: str) -> str | None:
    with _blokada, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        bib = CitationStylesBibliography(
            _styl_csl(styl.plik, jezyk.replace("_", "-")),
            CiteProcJSON([csl]),
            formatter.html,
        )
        bib.register(Citation([CitationItem(csl["id"])]))
        pozycje = bib.bibliography()
    return str(pozycje[0]) if pozycje else None


# --- BibTeX ----------------------------------------------------------------------

TYPY_BIBTEX = {
    "article-journal": "article",
    "book": "book",
    "chapter": "incollection",
    "paper-conference": "inproceedings",
    "report": "techreport",
    "thesis": "mastersthesis",
    "article-magazine": "article",
}


def _nazwa_bibtex(o: dict) -> str:
    if "literal" in o:
        return "{" + o["literal"] + "}"
    return ", ".join(x for x in (o.get("family"), o.get("given")) if x)


def _bibtex_wartosc(tekst) -> str:
    tekst = str(tekst)
    tekst = re.sub(r"([&%$#_])", r"\\\1", tekst)
    return "{" + tekst.replace("{", "\\{").replace("}", "\\}") + "}"


def _klucz(csl: dict) -> str:
    osoby = csl.get("author") or csl.get("editor") or [{}]
    nazwisko = osoby[0].get("family") or osoby[0].get("literal") or "item"
    rok = csl.get("issued", {}).get("date-parts", [[""]])[0][0]
    ascii_ = unicodedata.normalize("NFKD", f"{nazwisko}{rok}")
    ascii_ = ascii_.replace("ł", "l").replace("Ł", "L")
    return (
        re.sub(r"[^A-Za-z0-9]", "", ascii_.encode("ascii", "ignore").decode()) or "item"
    )


def bibtex(csl: dict, typ_dc: str = "") -> str:
    typ = TYPY_BIBTEX.get(csl["type"], "misc")
    if typ == "mastersthesis" and re.search(r"doct|dok|phd", typ_dc, re.IGNORECASE):
        typ = "phdthesis"
    pola = []

    def dodaj(nazwa, wartosc):
        if wartosc:
            pola.append(f"  {nazwa} = {_bibtex_wartosc(wartosc)}")

    dodaj("title", csl.get("title"))
    dodaj("author", " and ".join(_nazwa_bibtex(o) for o in csl.get("author", [])))
    dodaj("editor", " and ".join(_nazwa_bibtex(o) for o in csl.get("editor", [])))
    data = csl.get("issued", {}).get("date-parts", [[None]])[0]
    dodaj("year", data[0])
    if len(data) > 1:
        dodaj("month", data[1])
    kontener = csl.get("container-title")
    dodaj({"article": "journal"}.get(typ, "booktitle"), kontener)
    dodaj("series", csl.get("collection-title"))
    dodaj("volume", csl.get("volume"))
    dodaj("number", csl.get("issue"))
    dodaj("pages", (csl.get("page") or "").replace("-", "--"))
    dodaj("school" if typ.endswith("thesis") else "publisher", csl.get("publisher"))
    dodaj("address", csl.get("publisher-place"))
    dodaj("issn", csl.get("ISSN"))
    dodaj("isbn", csl.get("ISBN"))
    dodaj("doi", csl.get("DOI"))
    dodaj("url", csl.get("URL"))
    dodaj("keywords", csl.get("keyword"))
    dodaj("language", csl.get("language"))
    dodaj("abstract", csl.get("abstract"))
    return f"@{typ}{{{_klucz(csl)},\n" + ",\n".join(pola) + "\n}\n"


# --- RIS -------------------------------------------------------------------------

TYPY_RIS = {
    "article-journal": "JOUR",
    "book": "BOOK",
    "chapter": "CHAP",
    "paper-conference": "CPAPER",
    "report": "RPRT",
    "thesis": "THES",
    "dataset": "DATA",
}


def _nazwa_ris(o: dict) -> str:
    return o.get("literal") or ", ".join(
        x for x in (o.get("family"), o.get("given")) if x
    )


def ris(csl: dict) -> str:
    linie = [("TY", TYPY_RIS.get(csl["type"], "GEN"))]

    def dodaj(znacznik, wartosc):
        if wartosc:
            # Jedna linia na pole: RIS nie zna wartości wielowierszowych.
            linie.append((znacznik, " ".join(str(wartosc).split())))

    dodaj("TI", csl.get("title"))
    for o in csl.get("author", []):
        dodaj("AU", _nazwa_ris(o))
    for o in csl.get("editor", []):
        dodaj("ED", _nazwa_ris(o))
    data = csl.get("issued", {}).get("date-parts", [[None]])[0]
    dodaj("PY", data[0])
    if data[0]:
        dodaj("DA", "/".join(f"{x:02d}" if i else str(x) for i, x in enumerate(data)))
    dodaj("T2", csl.get("container-title"))
    dodaj("T3", csl.get("collection-title"))
    dodaj("VL", csl.get("volume"))
    dodaj("IS", csl.get("issue"))
    if strony := csl.get("page"):
        od, _, do = strony.partition("-")
        dodaj("SP", od)
        dodaj("EP", do)
    dodaj("PB", csl.get("publisher"))
    dodaj("CY", csl.get("publisher-place"))
    dodaj("SN", csl.get("ISSN") or csl.get("ISBN"))
    dodaj("DO", csl.get("DOI"))
    dodaj("UR", csl.get("URL"))
    dodaj("LA", csl.get("language"))
    dodaj("AB", csl.get("abstract"))
    for slowo in (csl.get("keyword") or "").split(", "):
        dodaj("KW", slowo)
    linie.append(("ER", ""))
    return "".join(f"{z}  - {w}\r\n" for z, w in linie)
