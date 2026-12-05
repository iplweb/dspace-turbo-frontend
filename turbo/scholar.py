"""Meta tagi Google Scholara — mapowanie z HeadTagService w dspace-angular."""

from turbo.rekord import Rekord

# Kolejność preferencji jak CITATION_PDF_URL_MIMETYPES w Angularze.
MIMETYPY_PDF_URL = (
    "application/pdf",
    "application/postscript",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/rtf",
    "application/epub+zip",
)


def _plik_do_cytowania(rekord: Rekord):
    """Główny plik, jedyny plik albo pierwszy w dozwolonym formacie."""
    pliki = [p for p in rekord.pliki_glowne]
    for p in pliki:
        if p.glowny:
            return p if p.publiczny else None
    if len(pliki) == 1:
        return pliki[0] if pliki[0].publiczny else None
    for p in pliki:
        if p.publiczny and p.mimetype in MIMETYPY_PDF_URL:
            return p
    return None


def _jest_typu(rekord, typ):
    return any(t.lower() == typ.lower() for t in rekord.wartosci("dc.type"))


def meta_tagi(rekord: Rekord, url_strony: str, url_pobrania) -> list[tuple[str, str]]:
    """Lista (name, content). ``url_pobrania(plik)`` daje bezwzględny adres."""
    tagi = []

    def dodaj(nazwa, wartosc):
        if wartosc:
            tagi.append((nazwa, wartosc))

    dodaj("description", rekord.pierwsza("dc.description.abstract"))
    dodaj("citation_title", rekord.pierwsza("dc.title"))
    for autor in rekord.wartosci("dc.author", "dc.contributor.author", "dc.creator"):
        dodaj("citation_author", autor)
    dodaj(
        "citation_publication_date",
        rekord.pierwsza(
            "dc.date.copyright",
            "dc.date.issued",
            "dc.date.available",
            "dc.date.accessioned",
        ),
    )
    dodaj("citation_issn", rekord.pierwsza("dc.identifier.issn"))
    dodaj("citation_isbn", rekord.pierwsza("dc.identifier.isbn"))
    dodaj("citation_language", rekord.pierwsza("dc.language", "dc.language.iso"))
    dodaj("citation_keywords", "; ".join(rekord.wartosci("dc.subject")))
    dodaj(
        "citation_abstract_html_url",
        rekord.pierwsza("dc.identifier.uri") or url_strony,
    )
    dodaj("citation_doi", rekord.pierwsza("dc.identifier.doi"))
    if plik := _plik_do_cytowania(rekord):
        dodaj("citation_pdf_url", url_pobrania(plik))

    wydawca = rekord.pierwsza("dc.publisher")
    if _jest_typu(rekord, "Thesis"):
        dodaj("citation_dissertation_name", rekord.pierwsza("dc.title"))
        dodaj("citation_dissertation_institution", wydawca)
    elif _jest_typu(rekord, "Technical Report"):
        dodaj("citation_technical_report_institution", wydawca)
    else:
        dodaj("citation_publisher", wydawca)
    if not rekord.wyszukiwalny:
        dodaj("robots", "noindex")
    return tagi
