"""Dla AI: /llms.txt i każdy rekord w Markdownie (/items/<id>.md albo
Accept: text/markdown), tylko dane publiczne. Włączenie: TURBO_WTYCZKI=dla_ai."""

SLOTY = {"glowa": "dla_ai/_glowa.html"}
PLIKI_GLOWNE = {"llms.txt": "views.llms_txt"}
FORMATY_REKORDU = {"md": ("text/markdown", "views.rekord_md")}

USTAWIENIA = {
    # Opis repozytorium w llms.txt (cytat pod tytułem); pusty = ogólny.
    "TURBO_DLA_AI_OPIS": "",
    # Ile najnowszych pozycji w llms.txt.
    "TURBO_DLA_AI_NAJNOWSZE": 20,
}
