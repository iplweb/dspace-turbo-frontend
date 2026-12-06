"""Eksport cytowań: przycisk „Cite” na stronie rekordu, style CSL, BibTeX i RIS.

Włączenie: TURBO_WTYCZKI=cytowania. Style: TURBO_CYTOWANIA_STYLE (docs/plugins.md).
"""

SLOTY = {"rekord_akcje": "cytowania/_przycisk.html"}

USTAWIENIA = {
    # Klucze wbudowanych stylów (formaty.WBUDOWANE) albo ścieżki do plików .csl,
    # w kolejności wyświetlania.
    "TURBO_CYTOWANIA_STYLE": "apa,mla,chicago,harvard,vancouver,ieee",
    # Uczelnia jako wydawca prac dyplomowych bez dc.publisher.
    "TURBO_CYTOWANIA_UCZELNIA": "",
}
