"""Okienko „Zaloguj” w nagłówku: logowanie hasłem prosto do REST DSpace'a, sesję przejmuje panel.

Włączenie: TURBO_WTYCZKI=logowanie (docs/plugins.md). Hasło idzie z
przeglądarki prosto do REST (ta sama domena co Turbo); Turbo go nie widzi i
nie trzyma sesji. Po zalogowaniu REST stawia tymczasowe ciasteczko
uwierzytelnienia (jak po Shibboleth), które panel (Angular) wymienia na swój
token przy starcie.
"""

SLOTY = {
    "glowa": "logowanie/_glowa.html",
    "naglowek": "logowanie/_okienko.html",
}

USTAWIENIA = {
    # REST DSpace'a widziany z przeglądarki: ścieżka na domenie Turbo.
    "TURBO_LOGOWANIE_REST": "/server",
    # Linki pod formularzem, jak w Angularze (rejestracja, przypomnienie hasła).
    "TURBO_LOGOWANIE_REJESTRACJA": True,
    "TURBO_LOGOWANIE_PRZYPOMNIENIE": True,
}
