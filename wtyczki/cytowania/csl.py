"""Rekord Turbo → CSL-JSON, jak CitationService w forku dspace-angular WSB-NLU.

Względem forka: typy COAR (adres albo etykieta z dc.type), polskie etykiety
i rozpoznanie prac dyplomowych z nazwy typu (rodzaj pracy → ``genre``), sam rok
z daty z godziną, pola oaire.citation.*,
dc.relation.ispartof jako tytuł całości (rozdział, artykuł), ISBN, autorzy
z encji Person, gdy nie ma ich w dc.contributor.author.
"""

import re

from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from turbo.rekord import ETYKIETY_RELACJI, Rekord

# dc.type (małymi literami) → typ CSL. Etykiety jak w forku i w słowniku COAR
# DSpace'a 10 (submission-forms: "journal article", "book part", ...).
TYPY = {
    "article": "article-journal",
    "journal article": "article-journal",
    "research article": "article-journal",
    "review article": "article-journal",
    "book": "book",
    "monograph": "book",
    "edited book": "book",
    "chapter": "chapter",
    "book chapter": "chapter",
    "book part": "chapter",
    "dataset": "dataset",
    "thesis": "thesis",
    "master thesis": "thesis",
    "bachelor thesis": "thesis",
    "doctoral thesis": "thesis",
    "report": "report",
    "technical report": "report",
    "research report": "report",
    "conference paper": "paper-conference",
    "conference object": "paper-conference",
    "conference proceedings": "book",
    "working paper": "article",
    "preprint": "article",
    # Słownik DRIVER/OpenAIRE (info:eu-repo/semantics/...), camelCase;
    # w TYPY małymi literami, bo wielkość liter w repozytoriach bywa różna.
    "masterthesis": "thesis",
    "mastertheses": "thesis",
    "bachelorthesis": "thesis",
    "doctoralthesis": "thesis",
    "bookpart": "chapter",
    "conferenceobject": "paper-conference",
    "lecture": "speech",
    "presentation": "speech",
    "contributiontoperiodical": "article-magazine",
    "review": "review",
    "video": "motion_picture",
    "other": "document",
    "others": "document",
    "annotation": "document",
    "patent": "patent",
    "workingpaper": "article",
    "researchproposal": "report",
    "studentthesis": "thesis",
    # Polskie etykiety (repozytoria uczelni, np. WSB-NLU).
    "praca dok.": "thesis",
    "artykuł": "article-journal",
    "artykuł naukowy": "article-journal",
    "książka": "book",
    "monografia": "book",
    "rozdział": "chapter",
    "rozdział w książce": "chapter",
    "raport": "report",
    "referat": "paper-conference",
    "materiały konferencyjne": "book",
    "zbiór danych": "dataset",
}

# Gdy etykiety nie ma w TYPY: fragment nazwy → typ (prace dyplomowe mają
# dziesiątki wariantów: „praca licencjacka”, „Bachelor's thesis”, „rozprawa
# doktorska”...).
FRAGMENTY = (
    (
        re.compile(
            r"thesis|dissertation|praca dyplom|licencjack|magistersk|inżyniersk"
            r"|doktorsk|rozprawa|habilitac",
            re.IGNORECASE,
        ),
        "thesis",
    ),
    (re.compile(r"chapter|rozdział|book part", re.IGNORECASE), "chapter"),
    (re.compile(r"article|artykuł", re.IGNORECASE), "article-journal"),
    (re.compile(r"conference|konferenc", re.IGNORECASE), "paper-conference"),
    (re.compile(r"report|raport", re.IGNORECASE), "report"),
    (re.compile(r"book|książk|monograf", re.IGNORECASE), "book"),
)

# Słownik COAR Resource Types (http://purl.org/coar/resource_type/<kod>).
COAR = {
    "c_6501": "article-journal",  # journal article
    "c_2df8fbb1": "article-journal",  # research article
    "c_dcae04bc": "article-journal",  # review article
    "c_2f33": "book",  # book
    "c_3248": "chapter",  # book part
    "c_46ec": "thesis",  # thesis
    "c_7a1f": "thesis",  # bachelor thesis
    "c_bdcc": "thesis",  # master thesis
    "c_db06": "thesis",  # doctoral thesis
    "c_93fc": "report",  # report
    "c_18gh": "report",  # technical report
    "c_5794": "paper-conference",  # conference paper
    "c_f744": "book",  # conference proceedings
    "c_ddb1": "dataset",  # dataset
    "c_8042": "article",  # working paper
    "c_816b": "article",  # preprint
}

WZOR_COAR = re.compile(r"purl\.org/coar/resource_type/([^/\s]+)")


def typ_csl(rekord: Rekord) -> str:
    wartosci = [w.strip() for w in rekord.wartosci("dc.type")]
    for tekst in wartosci:
        if m := WZOR_COAR.search(tekst):
            if m.group(1) in COAR:
                return COAR[m.group(1)]
            continue
        if (typ := TYPY.get(tekst.lower())) is not None:
            return typ
    for tekst in wartosci:
        for wzor, typ in FRAGMENTY:
            if wzor.search(tekst):
                return typ
    # Jak w forku encja Publication → artykuł. Reszta: "document", nie
    # "article" z forka (Chicago pisze przy "article" „Preprint”).
    return "article-journal" if rekord.typ == "Publication" else "document"


# Rodzaj pracy dyplomowej po kodzie (DRIVER, COAR, etykiety angielskie):
# nazwa w języku strony. Inne etykiety („praca licencjacka”) idą jak są.
RODZAJE = {
    k: v
    for v, klucze in (
        (
            gettext_noop("Master's thesis"),
            ("masterthesis", "mastertheses", "master thesis", "c_bdcc"),
        ),
        (
            gettext_noop("Bachelor's thesis"),
            ("bachelorthesis", "bachelor thesis", "c_7a1f"),
        ),
        (
            gettext_noop("Doctoral thesis"),
            ("doctoralthesis", "doctoral thesis", "praca dok.", "c_db06"),
        ),
    )
    for k in klucze
}


def rodzaj_pracy(rekord: Rekord) -> str | None:
    """Rodzaj pracy dyplomowej do CSL ``genre`` („Praca magisterska”):
    z kodu typu przetłumaczony, z innej etykiety ona sama; nic dla „thesis”."""
    for tekst in rekord.wartosci("dc.type"):
        tekst = tekst.strip()
        klucz = m.group(1) if (m := WZOR_COAR.search(tekst)) else tekst.lower()
        if klucz in RODZAJE:
            return _(RODZAJE[klucz])
        if not m and klucz not in ("thesis", "praca", "studentthesis"):
            return tekst[:1].upper() + tekst[1:]
    return None


def osoba(tekst: str) -> dict:
    """„Nazwisko, Imię” albo „Imię Nazwisko” → nazwa CSL (jak parseAuthorName)."""
    tekst = " ".join(tekst.split())
    if "," in tekst:
        nazwisko, _, imie = tekst.partition(",")
        return {"family": nazwisko.strip(), "given": imie.strip()}
    czesci = tekst.split(" ")
    if len(czesci) >= 2:
        return {"family": czesci[-1], "given": " ".join(czesci[:-1])}
    return {"literal": tekst}


def data(tekst: str | None) -> dict | None:
    """„2021”, „2021-03”, „2021-03-05” → date-parts; inaczej pierwszy rok.

    Data z godziną („2009-12-04 17:46:14”, „…T17:46:14Z”) to zwykle chwila
    wprowadzenia do repozytorium, nie wydania: tylko rok.
    """
    if not tekst:
        return None
    tekst = tekst.strip()
    if m := re.match(r"^(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?([ T]\d)?", tekst):
        if m.group(4):
            return {"date-parts": [[int(m.group(1))]]}
        return {"date-parts": [[int(x) for x in m.groups()[:3] if x]]}
    if m := re.search(r"\d{4}", tekst):
        return {"date-parts": [[int(m.group())]]}
    return {"raw": tekst}


def _autorzy_z_encji(rekord: Rekord) -> list[str]:
    etykieta = str(ETYKIETY_RELACJI["isAuthorOfPublication"])
    for g in rekord.powiazania:
        if g.etykieta == etykieta:
            return [r.nazwa for r in g.rekordy if r.typ == "Person"]
    return []


def _strony(rekord: Rekord) -> str | None:
    zakres = rekord.pierwsza("dc.identifier.pagerange", "dc.format.extent")
    if zakres and re.search(r"\d+\s*[-–]\s*\d+", zakres):
        return re.sub(r"\s*[-–]\s*", "-", zakres)
    od = rekord.pierwsza("oaire.citation.startPage")
    do = rekord.pierwsza("oaire.citation.endPage")
    if od and do:
        return f"{od}-{do}"
    return od


def _doi(tekst: str | None) -> str | None:
    if not tekst:
        return None
    return re.sub(
        r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", tekst.strip(), flags=re.IGNORECASE
    )


def rekord_csl(rekord: Rekord, uczelnia: str = "") -> dict:
    """CSL-JSON jednego rekordu; puste pola pominięte.

    ``uczelnia``: wydawca prac dyplomowych bez dc.publisher (jak
    citation_dissertation_institution w forku: tam z dc.publisher).
    """
    typ = typ_csl(rekord)
    autorzy = rekord.wartosci("dc.contributor.author", "dc.creator")
    autorzy = autorzy or _autorzy_z_encji(rekord)
    tom = rekord.pierwsza("oaire.citation.volume", "journalvolume.identifier.name")
    if tom and (m := re.search(r"\d+", tom)):
        tom = m.group()
    pozycje = {
        "id": rekord.uuid,
        "type": typ,
        "title": rekord.pierwsza("dc.title"),
        "author": [osoba(a) for a in autorzy],
        # Pracom zbiorowym bez autorów style CSL dają redaktorów na miejscu autora.
        "editor": [osoba(r) for r in rekord.wartosci("dc.contributor.editor")],
        "issued": data(rekord.pierwsza("dc.date.issued")),
        "publisher": rekord.pierwsza("dc.publisher")
        or (uczelnia if typ == "thesis" else None),
        "genre": rodzaj_pracy(rekord) if typ == "thesis" else None,
        "publisher-place": rekord.pierwsza("dc.publisher.place"),
        "container-title": rekord.pierwsza(
            "journal.title", "oaire.citation.title", "dc.relation.ispartof"
        ),
        "collection-title": rekord.pierwsza("dc.relation.ispartofseries"),
        "volume": tom,
        "issue": rekord.pierwsza("oaire.citation.issue"),
        "page": _strony(rekord),
        "ISSN": rekord.pierwsza(
            "creativeworkseries.issn", "journal.identifier.issn", "dc.identifier.issn"
        ),
        "ISBN": rekord.pierwsza("dc.identifier.isbn"),
        "DOI": _doi(rekord.pierwsza("dc.identifier.doi")),
        "URL": rekord.pierwsza("dc.identifier.uri"),
        "abstract": rekord.pierwsza("dc.description.abstract"),
        "keyword": ", ".join(rekord.wartosci("dc.subject")) or None,
        # Język decyduje o wielkich literach w tytułach (CSL: tylko angielskie).
        "language": rekord.pierwsza("dc.language.iso", "dc.language"),
    }
    return {k: v for k, v in pozycje.items() if v}


def braki(csl: dict) -> list[str]:
    """Brakujące pola jak validateItemForCitation w forku (nazwy do komunikatu)."""
    wynik = []
    if not csl.get("title"):
        wynik.append("title")
    if not csl.get("author") and not csl.get("editor"):
        wynik.append("author")
    if not csl.get("issued"):
        wynik.append("date")
    return wynik
