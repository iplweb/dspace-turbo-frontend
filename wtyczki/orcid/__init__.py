"""ORCID: ikona iD z linkiem przy autorach, gdy rekord osoby ma ORCID.
Włączenie: TURBO_WTYCZKI=orcid."""

SLOTY = {"glowa": "orcid/_glowa.html"}

DOPISKI_POL = {
    "dc.contributor.author": "dopiski.autor",
    "dc.creator": "dopiski.autor",
    "dc.contributor.editor": "dopiski.autor",
    "dc.contributor.advisor": "dopiski.autor",
    "person.identifier.orcid": "dopiski.orcid_osoby_pole",
}
DOPISEK_POWIAZANEGO = "dopiski.powiazany"

USTAWIENIA = {
    # 1 = tylko ORCID potwierdzony logowaniem (dspace.orcid.authenticated),
    # jak dspace-angular; 0 = każdy poprawny ORCID z person.identifier.orcid.
    "TURBO_ORCID_TYLKO_UWIERZYTELNIONE": False,
}
