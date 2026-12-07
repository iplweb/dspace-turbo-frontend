"""Które pola pokazać na prostej stronie rekordu, zależnie od typu encji.

Odpowiednik szablonów typów w dspace-angular (untyped-item, publication,
person, org-unit, project, journal*). Pełny rekord (/full) pokazuje wszystko.
"""

from dataclasses import dataclass, field

from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

TEKST, AKAPIT, LINK, DOI = "tekst", "akapit", "link", "doi"
# Wartości to pary (tekst, adres albo None), jak ds-item-page-license-field.
LICENCJA = "licencja"
PRAWA = (_("Rights and licensing"), ["dc.rights*"], LICENCJA)

WSPOLNE_KONIEC = [
    (_("Keywords"), ["dc.subject"], TEKST),
    (_("URI"), ["dc.identifier.uri"], LINK),
]

UKLADY = {
    None: [
        (_("Date issued"), ["dc.date.issued"], TEKST),
        (_("Authors"), ["dc.contributor.author", "dc.creator"], TEKST),
        (_("Abstract"), ["dc.description.abstract"], AKAPIT),
        (_("Description"), ["dc.description"], AKAPIT),
        PRAWA,
        *WSPOLNE_KONIEC,
    ],
    "Publication": [
        (_("Date issued"), ["dc.date.issued"], TEKST),
        (_("Authors"), ["dc.contributor.author", "dc.creator"], TEKST),
        (_("Type"), ["dc.type"], TEKST),
        (_("Publisher"), ["dc.publisher"], TEKST),
        (_("Part of"), ["dc.relation.ispartof"], TEKST),
        ("DOI", ["dc.identifier.doi"], DOI),
        ("ISSN", ["dc.identifier.issn"], TEKST),
        ("ISBN", ["dc.identifier.isbn"], TEKST),
        (_("Abstract"), ["dc.description.abstract"], AKAPIT),
        (_("Description"), ["dc.description"], AKAPIT),
        PRAWA,
        *WSPOLNE_KONIEC,
    ],
    "Person": [
        (_("Job title"), ["person.jobTitle"], TEKST),
        (_("Affiliation"), ["person.affiliation.name"], TEKST),
        (_("Birth date"), ["person.birthDate"], TEKST),
        ("ORCID", ["person.identifier.orcid"], TEKST),
        ("Scopus Author ID", ["person.identifier.scopus-author-id"], TEKST),
        (_("Description"), ["dc.description.abstract", "dc.description"], AKAPIT),
        (_("URI"), ["dc.identifier.uri"], LINK),
    ],
    "OrgUnit": [
        (_("Date founded"), ["organization.foundingDate"], TEKST),
        (_("City"), ["organization.address.addressLocality"], TEKST),
        (_("Country"), ["organization.address.addressCountry"], TEKST),
        (_("Identifier"), ["organization.identifier"], TEKST),
        (_("Description"), ["dc.description"], AKAPIT),
        (_("URI"), ["dc.identifier.uri"], LINK),
    ],
    "Project": [
        (_("Project identifier"), ["dc.identifier"], TEKST),
        (_("Funding stream"), ["oaire.fundingStream"], TEKST),
        (_("Start date"), ["project.startDate", "dc.date.issued"], TEKST),
        (_("Description"), ["dc.description"], AKAPIT),
        *WSPOLNE_KONIEC,
    ],
    "Journal": [
        ("ISSN", ["creativeworkseries.issn"], TEKST),
        (_("Publisher"), ["creativework.publisher"], TEKST),
        (_("Editor"), ["creativework.editor"], TEKST),
        (_("Description"), ["dc.description"], AKAPIT),
        (_("URI"), ["dc.identifier.uri"], LINK),
    ],
    "JournalVolume": [
        (_("Volume"), ["publicationvolume.volumeNumber"], TEKST),
        (_("Date issued"), ["creativework.datePublished"], TEKST),
        (_("Description"), ["dc.description"], AKAPIT),
        (_("URI"), ["dc.identifier.uri"], LINK),
    ],
    "JournalIssue": [
        (_("Issue"), ["publicationissue.issueNumber"], TEKST),
        (_("Date issued"), ["creativework.datePublished"], TEKST),
        (_("Keywords"), ["creativework.keywords"], TEKST),
        (_("Description"), ["dc.description"], AKAPIT),
        (_("URI"), ["dc.identifier.uri"], LINK),
    ],
}


@dataclass
class Sekcja:
    etykieta: str
    wartosci: list[str]
    rodzaj: str
    # (pole, Wartosc) dla każdej wartości: dopiski wtyczek ({% dopisek %}).
    zrodla: list = field(default_factory=list)


def _adres(tekst):
    return tekst if tekst.startswith(("http://", "https://")) else None


def licencje(rekord) -> list[tuple[str, str | None]]:
    """dc.rights* (bez .uri) i dc.rights.uri jak ds-item-page-license-field:
    tyle samo tekstów co adresów = teksty jako linki, inaczej teksty, potem adresy."""
    teksty = [
        w.wartosc
        for pole, wartosci in rekord.metadane.items()
        if pole.startswith("dc.rights") and pole != "dc.rights.uri"
        for w in wartosci
    ]
    adresy = rekord.wartosci("dc.rights.uri")
    if len(teksty) == len(adresy):
        return [(t, _adres(a)) for t, a in zip(teksty, adresy, strict=True)]
    return [(t, None) for t in teksty] + [(a, _adres(a)) for a in adresy]


def sekcje(rekord) -> list[Sekcja]:
    uklad = UKLADY.get(rekord.typ, UKLADY[None])
    wynik = []
    for etykieta, pola, rodzaj in uklad:
        if rodzaj == LICENCJA:
            if wartosci := licencje(rekord):
                wynik.append(Sekcja(etykieta, wartosci, rodzaj))
        elif wartosci := rekord.wartosci(*pola):
            zrodla = [(p, w) for p in pola for w in rekord.metadane.get(p, [])]
            wynik.append(Sekcja(etykieta, wartosci, rodzaj, zrodla))
    return wynik


# Nazwy typów encji na etykiecie przy rekordzie (lista wyników, strona rekordu).
TYPY = {
    "Publication": pgettext_lazy("entity type", "Publication"),
    "Person": pgettext_lazy("entity type", "Person"),
    "OrgUnit": pgettext_lazy("entity type", "Organizational unit"),
    "Project": pgettext_lazy("entity type", "Project"),
    "Journal": pgettext_lazy("entity type", "Journal"),
    "JournalVolume": pgettext_lazy("entity type", "Journal volume"),
    "JournalIssue": pgettext_lazy("entity type", "Journal issue"),
}


def typ_encji(typ):
    """Nazwa typu encji w bieżącym języku (nieznany typ bez zmian)."""
    return str(TYPY[typ]) if typ in TYPY else (typ or "")
