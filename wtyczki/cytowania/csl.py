"""Rekord Turbo → CSL-JSON, jak CitationService w forku dspace-angular WSB-NLU.

Względem forka: typy COAR (adres albo etykieta z dc.type), pola oaire.citation.*,
dc.relation.ispartof jako tytuł całości (rozdział, artykuł), ISBN, autorzy
z encji Person, gdy nie ma ich w dc.contributor.author.
"""

import re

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
}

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
    for wartosc in rekord.wartosci("dc.type"):
        tekst = wartosc.strip()
        if m := WZOR_COAR.search(tekst):
            if m.group(1) in COAR:
                return COAR[m.group(1)]
            continue
        if (typ := TYPY.get(tekst.lower())) is not None:
            return typ
    # Jak w forku: encja Publication → artykuł, reszta → ogólny "article".
    return "article-journal" if rekord.typ == "Publication" else "article"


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
    """„2021”, „2021-03”, „2021-03-05T…” → date-parts; inaczej pierwszy rok."""
    if not tekst:
        return None
    if m := re.match(r"^(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", tekst.strip()):
        return {"date-parts": [[int(x) for x in m.groups() if x]]}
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


def rekord_csl(rekord: Rekord) -> dict:
    """CSL-JSON jednego rekordu; puste pola pominięte."""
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
        "publisher": rekord.pierwsza("dc.publisher"),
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
