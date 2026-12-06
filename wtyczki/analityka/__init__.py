"""Analityka: Matomo, Google Analytics 4 albo Plausible, ładowane dopiero po zgodzie.

Włączenie: TURBO_WTYCZKI=zgoda_cookies,analityka i identyfikator usługi
(docs/plugins.md). Bez zgody (wtyczka zgoda_cookies) żadnego skryptu,
ciasteczka ani zapytania do zewnętrznej domeny.
"""

SLOTY = {"glowa": "analityka/_glowa.html"}

USTAWIENIA = {
    # Matomo: adres instancji (z końcowym /) i id witryny.
    "TURBO_ANALITYKA_MATOMO_URL": "",
    "TURBO_ANALITYKA_MATOMO_SITE_ID": "",
    # Google Analytics 4: identyfikator pomiaru G-XXXXXXX.
    "TURBO_ANALITYKA_GA4_ID": "",
    # Plausible: domena witryny w Plausible i adres skryptu (własna instancja).
    "TURBO_ANALITYKA_PLAUSIBLE_DOMENA": "",
    "TURBO_ANALITYKA_PLAUSIBLE_SKRYPT": "https://plausible.io/js/script.js",
    # 1 = ładuj bez pytania o zgodę (tylko usługa bez ciasteczek, np. Plausible
    # albo Matomo z disableCookies, i gdy prawnik tak orzekł).
    "TURBO_ANALITYKA_BEZ_ZGODY": False,
}
