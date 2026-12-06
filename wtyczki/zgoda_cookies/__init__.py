"""Baner zgody na ciasteczka; inne wtyczki ładują skrypty zewnętrzne dopiero po zgodzie.

Włączenie: TURBO_WTYCZKI=zgoda_cookies (docs/plugins.md). Stan zgody zna
tylko przeglądarka (ciasteczko turbo_zgoda), więc HTML strony jest ten sam dla
wszystkich i cache całych stron działa jak bez banera.
"""

SLOTY = {
    "glowa": "zgoda_cookies/_glowa.html",
    "stopka": "zgoda_cookies/_baner.html",
}

USTAWIENIA = {
    # Strona z polityką prywatności (link w banerze).
    "TURBO_ZGODA_POLITYKA_URL": "/info/privacy",
    # Ważność zgody w dniach.
    "TURBO_ZGODA_DNI": 365,
}
