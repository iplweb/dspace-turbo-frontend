"""Dostępność: zewnętrzny widżet dostępności (skrypt dostawcy z ustawień).
Domyślnie wyłączony. Włączenie: TURBO_WTYCZKI=dostepnosc i adres skryptu."""

SLOTY = {"glowa": "dostepnosc/_glowa.html"}

USTAWIENIA = {
    # Adres skryptu dostawcy (https://...).
    "TURBO_DOSTEPNOSC_SKRYPT": "",
    # Atrybuty <script> jako JSON, np. {"data-account": "abc123"}; tylko data-*,
    # id, integrity, crossorigin, referrerpolicy.
    "TURBO_DOSTEPNOSC_ATRYBUTY": "{}",
    # 1 = ładuj bez czekania na zgodę na ciasteczka (wtedy zgoda_cookies nie
    # jest wymagana); widżet, który nie ustawia ciasteczek, albo decyzja IOD.
    "TURBO_DOSTEPNOSC_BEZ_ZGODY": False,
}
