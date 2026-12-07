"""Wtyczka cytowania: mapowanie Rekord → CSL, style, BibTeX, RIS (bez bazy)
oraz strona rekordu z wtyczką i bez (na bazie demo)."""

import re

import pytest
from django.conf import settings
from django.test import Client, override_settings
from django.utils import translation

from tests.test_wtyczki import USTAWIENIA, _publiczny_rekord, wlaczone
from turbo import wtyczki
from turbo.metadane import Wartosc
from turbo.rekord import ETYKIETY_RELACJI, GrupaPowiazan, Powiazany, Rekord
from turbo.widocznosc import StanRekordu
from wtyczki.cytowania import csl as C
from wtyczki.cytowania import formaty as F


@pytest.fixture(autouse=True)
def ustawienia_wtyczki():
    """Domyślne ustawienia wtyczki (USTAWIENIA w jej __init__.py)."""
    lista = wtyczki.wczytaj(["cytowania"], settings.BASE_DIR)
    with override_settings(**wtyczki.ustawienia(lista, {}, set())):
        yield


def rekord(typ_encji=None, powiazania=(), **pola):
    """Rekord z metadanymi: dc_contributor_author=["A", "B"] → dc.contributor.author."""
    md = {}
    for nazwa, wartosci in pola.items():
        wartosci = [wartosci] if isinstance(wartosci, str) else wartosci
        md[nazwa.replace("_", ".")] = [
            Wartosc(w, None, None, -1, i) for i, w in enumerate(wartosci)
        ]
    if typ_encji:
        md["dspace.entity.type"] = [Wartosc(typ_encji, None, None, -1, 0)]
    r = Rekord("0b3a-test", StanRekordu.PUBLICZNY, "123/4", True, None, md)
    r.powiazania = list(powiazania)
    return r


def styl(klucz):
    return next(s for s in F.style() if s.klucz == klucz)


def tekst(html):
    return re.sub(r"<[^>]+>", "", html).replace("&amp;", "&")


ARTYKUL = rekord(
    dc_title="Wpływ zarządzania na przedsiębiorstwa",
    dc_contributor_author=["Kowalski, Jan", "Żółć, Anna Maria"],
    dc_date_issued="2021-03-05",
    dc_type="http://purl.org/coar/resource_type/c_6501",
    journal_title="Przegląd Organizacji",
    oaire_citation_volume="12",
    oaire_citation_issue="3",
    oaire_citation_startPage="45",
    oaire_citation_endPage="67",
    dc_identifier_doi="https://doi.org/10.1234/abc.2021",
    dc_language_iso="pl",
    dc_subject=["zarządzanie", "firmy"],
)
PRACA_ZBIOROWA = rekord(
    dc_title="Tom zbiorowy",
    dc_contributor_editor=["Nowak, Piotr"],
    dc_date_issued="2020",
    dc_type="Book",
    dc_publisher="Wydawnictwo WSB",
    dc_language_iso="pl",
)
ROZDZIAL = rekord(
    dc_title="Rozdział",
    dc_contributor_author="Lis, Ewa",
    dc_contributor_editor="Nowak, Piotr",
    dc_relation_ispartof="Książka zbiorowa",
    dc_identifier_pagerange="10 – 20",
    dc_date_issued="2019",
    dc_type="book part",
    dc_publisher="PWN",
    dc_language_iso="pl",
)
PRACA_DYPLOMOWA = rekord(
    dc_title="Praca o czymś",
    dc_contributor_author="Zofia Wiśniewska",
    dc_date_issued="2022",
    dc_type="Doctoral thesis",
    dc_publisher="Akademia WSB",
    dc_identifier_uri="https://repo.test/handle/1/2",
    dc_language_iso="pl",
)


# --- mapowanie -------------------------------------------------------------------


def test_artykul_coar_i_pola_oaire():
    d = C.rekord_csl(ARTYKUL)
    assert d["type"] == "article-journal"
    assert d["author"] == [
        {"family": "Kowalski", "given": "Jan"},
        {"family": "Żółć", "given": "Anna Maria"},
    ]
    assert d["issued"] == {"date-parts": [[2021, 3, 5]]}
    assert (d["container-title"], d["volume"], d["issue"], d["page"]) == (
        "Przegląd Organizacji",
        "12",
        "3",
        "45-67",
    )
    assert d["DOI"] == "10.1234/abc.2021"
    assert C.braki(d) == []


def test_praca_zbiorowa_tylko_redaktorzy():
    d = C.rekord_csl(PRACA_ZBIOROWA)
    assert d["type"] == "book" and "author" not in d
    assert d["editor"] == [{"family": "Nowak", "given": "Piotr"}]
    assert C.braki(d) == []  # redaktor wystarcza, jak w forku


def test_rozdzial_w_ksiazce():
    d = C.rekord_csl(ROZDZIAL)
    assert d["type"] == "chapter"
    assert d["container-title"] == "Książka zbiorowa"
    assert d["page"] == "10-20"


def test_praca_dyplomowa_imie_nazwisko():
    d = C.rekord_csl(PRACA_DYPLOMOWA)
    assert d["type"] == "thesis"
    assert d["author"] == [{"family": "Wiśniewska", "given": "Zofia"}]
    assert d["publisher"] == "Akademia WSB"


def test_typ_z_encji_i_domyslny():
    assert C.typ_csl(rekord("Publication", dc_title="x")) == "article-journal"
    # Nie "article": Chicago dopisuje przy nim „Preprint”.
    assert C.typ_csl(rekord(dc_title="x", dc_type="Coś innego")) == "document"


@pytest.mark.parametrize(
    "dc_type, typ",
    [
        ("praca licencjacka", "thesis"),
        ("Praca dyplomowa - inżynierska", "thesis"),
        ("Bachelor's thesis", "thesis"),
        ("Rozprawa doktorska", "thesis"),
        ("Artykuł", "article-journal"),
        ("Rozdział w monografii", "chapter"),
        ("Monografia", "book"),
        ("Materiały konferencyjne", "book"),
        ("Referat", "paper-conference"),
    ],
)
def test_polskie_typy_i_prace_dyplomowe(dc_type, typ):
    assert C.typ_csl(rekord(dc_title="x", dc_type=dc_type)) == typ


# Wszystkie wartości dc.type z zarchiwizowanych rekordów WSB-NLU (grudzień 2026).
@pytest.mark.parametrize(
    "dc_type, typ, rodzaj_pl",
    [
        ("masterThesis", "thesis", "Praca magisterska"),
        ("masterTheses", "thesis", "Praca magisterska"),
        ("MasterThesis", "thesis", "Praca magisterska"),
        ("bachelorThesis", "thesis", "Praca licencjacka lub inżynierska"),
        ("doctoralThesis", "thesis", "Rozprawa doktorska"),
        ("praca dok.", "thesis", "Rozprawa doktorska"),
        ("article", "article-journal", None),
        ("Article", "article-journal", None),
        ("bookPart", "chapter", None),
        ("Book chapter", "chapter", None),
        ("book", "book", None),
        ("Book", "book", None),
        ("presentation", "speech", None),
        ("conferenceObject", "paper-conference", None),
        ("contributionToPeriodical", "article-magazine", None),
        ("review", "review", None),
        ("report", "report", None),
        ("video", "motion_picture", None),
        ("other", "document", None),
        ("Other", "document", None),
        ("others", "document", None),
    ],
)
def test_typy_wsb(dc_type, typ, rodzaj_pl):
    r = rekord(dc_title="x", dc_type=dc_type)
    assert C.typ_csl(r) == typ
    from tests.test_wtyczki import wlaczone  # tłumaczenia wtyczki

    with wlaczone("cytowania"), translation.override("pl"):
        d = C.rekord_csl(r)
        assert d.get("genre") == rodzaj_pl
        for s in F.style():  # każdy typ daje cytowanie we wszystkich stylach
            assert F.cytowanie(d, s, "pl"), (dc_type, s.klucz)


def test_bibtex_rozprawa_doktorska_wsb():
    d = C.rekord_csl(rekord(dc_title="x", dc_type="praca dok."))
    assert F.bibtex(d, "praca dok.").startswith("@phdthesis")


def test_praca_licencjacka_z_uczelnia_i_rodzajem():
    r = rekord(
        dc_title="Zarządzanie projektem",
        dc_contributor_author="Kowalska, Anna",
        dc_date_issued="2009-12-04 17:46:14",
        dc_type="praca licencjacka",
        dc_language_iso="pl",
        dc_identifier_uri="https://repo.test/handle/11199/1",
    )
    d = C.rekord_csl(r, uczelnia="Akademia WSB")
    assert d["type"] == "thesis" and d["genre"] == "Praca licencjacka"
    assert d["publisher"] == "Akademia WSB"
    assert d["issued"] == {"date-parts": [[2009]]}  # data z godziną: sam rok
    assert tekst(F.cytowanie(d, styl("apa"), "pl")) == (
        "Kowalska, A. (2009). Zarządzanie projektem [Praca licencjacka, "
        "Akademia WSB]. https://repo.test/handle/11199/1"
    )
    assert "Preprint" not in tekst(F.cytowanie(d, styl("chicago"), "pl"))
    assert "publisher" not in C.rekord_csl(r)  # bez ustawienia: brak wydawcy


def test_pusta_bibliografia_citeproc_nie_psuje_okna():
    d = {"id": "x", "type": "document", "title": "T", "author": [{"family": "A"}]}
    assert F.cytowanie(d, styl("chicago"), "en")  # bez daty citeproc dawał []


def test_vancouver_z_adresem_i_internet():
    wynik = tekst(F.cytowanie(C.rekord_csl(PRACA_DYPLOMOWA), styl("vancouver"), "en"))
    assert "[Internet]" in wynik and "https://repo.test/handle/1/2" in wynik


def test_autorzy_z_encji_person_gdy_brak_dc():
    autorzy = GrupaPowiazan(
        str(ETYKIETY_RELACJI["isAuthorOfPublication"]),
        [Powiazany("u1", "Nowak, Jan", "Person", None, "/entities/person/u1")],
        1,
    )
    d = C.rekord_csl(rekord("Publication", [autorzy], dc_title="x"))
    assert d["author"] == [{"family": "Nowak", "given": "Jan"}]


def test_braki_jak_w_forku():
    assert C.braki(C.rekord_csl(rekord(dc_title="x"))) == ["author", "date"]


# --- style (citeproc-py z poprawkami) -------------------------------------------


@pytest.mark.parametrize(
    "rek, klucz, jezyk, oczekiwane",
    [
        (
            ARTYKUL,
            "apa",
            "pl",
            (
                "Kowalski, J., & Żółć, A. M. (2021). Wpływ zarządzania na "
                "przedsiębiorstwa. Przegląd Organizacji, 12(3), 45–67. "
                "https://doi.org/10.1234/abc.2021"
            ),
        ),
        # Poprawka 1: MLA i Chicago z pełnymi imionami (initialize="false").
        (
            ARTYKUL,
            "mla",
            "en",
            (
                "Kowalski, Jan, and Anna Maria Żółć. “Wpływ zarządzania na "
                "przedsiębiorstwa”. Przegląd Organizacji, vol. 12, no. 3, Mar. 2021, "
                "pp. 45–67, https://doi.org/10.1234/abc.2021."
            ),
        ),
        # Poprawka 2: redaktor na miejscu autora nie pojawia się drugi raz.
        (
            PRACA_ZBIOROWA,
            "apa",
            "pl",
            "Nowak, P. (red.). (2020). Tom zbiorowy. Wydawnictwo WSB.",
        ),
        (
            PRACA_ZBIOROWA,
            "chicago",
            "pl",
            "Nowak, Piotr, red. Tom zbiorowy. Wydawnictwo WSB, 2020.",
        ),
        (
            ROZDZIAL,
            "apa",
            "pl",
            (
                "Lis, E. (2019). Rozdział. W P. Nowak (red.), Książka zbiorowa "
                "(s. 10–20). PWN."
            ),
        ),
        (
            PRACA_DYPLOMOWA,
            "ieee",
            "en",
            (
                "Z. Wiśniewska, “Praca o czymś”, Doctoral thesis, Akademia WSB, 2022. [Online]. "
                "Available: https://repo.test/handle/1/2"
            ),
        ),
    ],
)
def test_style(rek, klucz, jezyk, oczekiwane):
    # Rodzaj pracy w rekord_csl jest w języku strony, jak w widoku.
    with translation.override(jezyk):
        wynik = tekst(F.cytowanie(C.rekord_csl(rek), styl(klucz), jezyk))
    assert wynik == oczekiwane


def test_wszystkie_style_daja_tekst_bez_numeru():
    for s in F.style():
        for rek in (ARTYKUL, PRACA_ZBIOROWA, ROZDZIAL, PRACA_DYPLOMOWA):
            wynik = tekst(F.cytowanie(C.rekord_csl(rek), s, "pl"))
            assert wynik and not re.match(r"\[?1[\].]", wynik), (s.klucz, wynik)


def test_html_z_metadanych_jest_uciekany():
    zly = rekord(dc_title="<script>alert(1)</script> R&D", dc_contributor_author="A, B")
    for s in F.style():
        wynik = F.cytowanie(C.rekord_csl(zly), s, "en")
        assert "<script>" not in wynik, s.klucz
        assert "&lt;script&gt;alert(1)&lt;/script&gt; R&amp;D" in wynik, s.klucz


def test_styl_z_pliku_i_zly_wpis(tmp_path):
    from django.core.exceptions import ImproperlyConfigured

    plik = tmp_path / "moj.csl"
    plik.write_text(F.STYLE.joinpath("ieee.csl").read_text())
    with override_settings(TURBO_CYTOWANIA_STYLE=f"apa,{plik}"):
        assert [(s.klucz, s.etykieta) for s in F.style()] == [
            ("apa", "APA 7"),
            ("moj", "IEEE Reference Guide version 11.29.2023"),
        ]
    with (
        override_settings(TURBO_CYTOWANIA_STYLE="apa,nie-ma"),
        pytest.raises(ImproperlyConfigured, match="nie-ma"),
    ):
        F.style()


# --- BibTeX i RIS ------------------------------------------------------------------


def test_bibtex_rozdzial_i_doktorat():
    b = F.bibtex(C.rekord_csl(ROZDZIAL))
    assert b.startswith("@incollection{Lis2019,\n")
    assert "  booktitle = {Książka zbiorowa}" in b and "  pages = {10--20}" in b
    assert "  editor = {Nowak, Piotr}" in b
    d = F.bibtex(C.rekord_csl(PRACA_DYPLOMOWA), "Doctoral thesis")
    assert d.startswith("@phdthesis{Wisniewska2022,") and "school = {Akademia WSB}" in d


def test_bibtex_ucieka_znaki_specjalne():
    b = F.bibtex(C.rekord_csl(rekord(dc_title="R&D 50% {x}")))
    assert "title = {R\\&D 50\\% \\{x\\}}" in b


def test_ris_artykul():
    r = F.ris(C.rekord_csl(ARTYKUL))
    linie = r.split("\r\n")
    assert linie[0] == "TY  - JOUR" and linie[-2] == "ER  - "
    for oczekiwana in (
        "AU  - Kowalski, Jan",
        "AU  - Żółć, Anna Maria",
        "PY  - 2021",
        "DA  - 2021/03/05",
        "SP  - 45",
        "EP  - 67",
        "DO  - 10.1234/abc.2021",
        "KW  - firmy",
    ):
        assert oczekiwana in linie


def test_ris_redaktor():
    assert "ED  - Nowak, Piotr" in F.ris(C.rekord_csl(PRACA_ZBIOROWA)).split("\r\n")


# --- strona rekordu na bazie demo -------------------------------------------------


def test_strona_rekordu_z_wtyczka_i_bez():
    uuid = _publiczny_rekord()
    with override_settings(**USTAWIENIA):
        bez = Client().get(f"/items/{uuid}", follow=True).content.decode()
    assert 'class="cytuj"' not in bez
    with wlaczone("cytowania") as klient:
        z = klient.get(f"/items/{uuid}", follow=True).content.decode()
        okno = klient.get(f"/__turbo__/cytowania/{uuid}", HTTP_HX_REQUEST="true")
        strona = klient.get(f"/__turbo__/cytowania/{uuid}")
        bib = klient.get(f"/__turbo__/cytowania/{uuid}.bib")
        ris = klient.get(f"/__turbo__/cytowania/{uuid}.ris")
    assert 'class="cytuj"' in z and f"/__turbo__/cytowania/{uuid}" in z
    assert okno.status_code == 200 and "<html" not in okno.content.decode()
    assert okno.content.decode().count("<dt>") == len(F.style())
    assert strona.status_code == 200 and "<html" in strona.content.decode()
    assert bib["Content-Type"].startswith("application/x-bibtex")
    assert ris.content.decode().startswith("TY  - ")


def test_niepubliczny_rekord_to_404():
    from turbo.widocznosc import stany_rekordow

    niepubliczne = [
        u for u, s in stany_rekordow().items() if s != StanRekordu.PUBLICZNY
    ]
    if not niepubliczne:
        pytest.skip("w bazie nie ma niepublicznego rekordu")
    with wlaczone("cytowania") as klient:
        for koncowka in ("", ".bib", ".ris"):
            odp = klient.get(f"/__turbo__/cytowania/{niepubliczne[0]}{koncowka}")
            assert odp.status_code == 404
        assert klient.get("/__turbo__/cytowania/nie-ma-takiego").status_code == 404


@pytest.mark.parametrize(
    "jezyk, wielkie",
    [("en", True), ("en_US", True), ("other", False), ("pl", False)],
)
def test_title_case_tylko_dla_angielskiego(jezyk, wielkie):
    """Wartości dc.language.iso z WSB-NLU: en_US jak en, other jak nieangielski."""
    r = rekord(dc_title="zarządzanie of the projektem", dc_language_iso=jezyk)
    wynik = tekst(F.cytowanie(C.rekord_csl(r), styl("chicago"), "pl"))
    assert ("Zarządzanie of the Projektem" in wynik) is wielkie
