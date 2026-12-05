"""Które pola pokazać na prostej stronie rekordu, zależnie od typu encji.

Odpowiednik szablonów typów w dspace-angular (untyped-item, publication,
person, org-unit, project, journal*). Pełny rekord (/full) pokazuje wszystko.
"""

from dataclasses import dataclass

TEKST, AKAPIT, LINK, DOI = "tekst", "akapit", "link", "doi"

WSPOLNE_KONIEC = [
    ("Słowa kluczowe", ["dc.subject"], TEKST),
    ("Identyfikator URI", ["dc.identifier.uri"], LINK),
]

UKLADY = {
    None: [
        ("Data wydania", ["dc.date.issued"], TEKST),
        ("Autorzy", ["dc.contributor.author", "dc.creator"], TEKST),
        ("Abstrakt", ["dc.description.abstract"], AKAPIT),
        ("Opis", ["dc.description"], AKAPIT),
        *WSPOLNE_KONIEC,
    ],
    "Publication": [
        ("Data wydania", ["dc.date.issued"], TEKST),
        ("Autorzy", ["dc.contributor.author", "dc.creator"], TEKST),
        ("Typ", ["dc.type"], TEKST),
        ("Wydawca", ["dc.publisher"], TEKST),
        ("Część", ["dc.relation.ispartof"], TEKST),
        ("DOI", ["dc.identifier.doi"], DOI),
        ("ISSN", ["dc.identifier.issn"], TEKST),
        ("ISBN", ["dc.identifier.isbn"], TEKST),
        ("Abstrakt", ["dc.description.abstract"], AKAPIT),
        ("Opis", ["dc.description"], AKAPIT),
        *WSPOLNE_KONIEC,
    ],
    "Person": [
        ("Stanowisko", ["person.jobTitle"], TEKST),
        ("Afiliacja", ["person.affiliation.name"], TEKST),
        ("Data urodzenia", ["person.birthDate"], TEKST),
        ("ORCID", ["person.identifier.orcid"], TEKST),
        ("Scopus Author ID", ["person.identifier.scopus-author-id"], TEKST),
        ("Opis", ["dc.description.abstract", "dc.description"], AKAPIT),
        ("Identyfikator URI", ["dc.identifier.uri"], LINK),
    ],
    "OrgUnit": [
        ("Data założenia", ["organization.foundingDate"], TEKST),
        ("Miejscowość", ["organization.address.addressLocality"], TEKST),
        ("Kraj", ["organization.address.addressCountry"], TEKST),
        ("Identyfikator", ["organization.identifier"], TEKST),
        ("Opis", ["dc.description"], AKAPIT),
        ("Identyfikator URI", ["dc.identifier.uri"], LINK),
    ],
    "Project": [
        ("Identyfikator projektu", ["dc.identifier"], TEKST),
        ("Program finansowania", ["oaire.fundingStream"], TEKST),
        ("Data rozpoczęcia", ["project.startDate", "dc.date.issued"], TEKST),
        ("Opis", ["dc.description"], AKAPIT),
        *WSPOLNE_KONIEC,
    ],
    "Journal": [
        ("ISSN", ["creativeworkseries.issn"], TEKST),
        ("Wydawca", ["creativework.publisher"], TEKST),
        ("Redaktor", ["creativework.editor"], TEKST),
        ("Opis", ["dc.description"], AKAPIT),
        ("Identyfikator URI", ["dc.identifier.uri"], LINK),
    ],
    "JournalVolume": [
        ("Tom", ["publicationvolume.volumeNumber"], TEKST),
        ("Data wydania", ["creativework.datePublished"], TEKST),
        ("Opis", ["dc.description"], AKAPIT),
        ("Identyfikator URI", ["dc.identifier.uri"], LINK),
    ],
    "JournalIssue": [
        ("Numer", ["publicationissue.issueNumber"], TEKST),
        ("Data wydania", ["creativework.datePublished"], TEKST),
        ("Słowa kluczowe", ["creativework.keywords"], TEKST),
        ("Opis", ["dc.description"], AKAPIT),
        ("Identyfikator URI", ["dc.identifier.uri"], LINK),
    ],
}


@dataclass
class Sekcja:
    etykieta: str
    wartosci: list[str]
    rodzaj: str


def sekcje(rekord) -> list[Sekcja]:
    uklad = UKLADY.get(rekord.typ, UKLADY[None])
    wynik = []
    for etykieta, pola, rodzaj in uklad:
        if wartosci := rekord.wartosci(*pola):
            wynik.append(Sekcja(etykieta, wartosci, rodzaj))
    return wynik


TYPY_PO_POLSKU = {
    "Publication": "Publikacja",
    "Person": "Osoba",
    "OrgUnit": "Jednostka",
    "Project": "Projekt",
    "Journal": "Czasopismo",
    "JournalVolume": "Tom czasopisma",
    "JournalIssue": "Numer czasopisma",
}
