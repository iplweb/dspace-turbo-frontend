"""Kanały: Atom i RSS najnowszych rekordów (całe repozytorium, zbiór,
kolekcja) i eksport wyników wyszukiwania do BibTeX, RIS i CSV.
Włączenie: TURBO_WTYCZKI=kanaly."""

SLOTY = {
    "glowa": "kanaly/_glowa.html",
    "wyniki": "kanaly/_eksport.html",
}

USTAWIENIA = {
    # Rekordów w kanale.
    "TURBO_KANALY_LICZBA": 20,
    # Najwięcej rekordów w jednym eksporcie wyników.
    "TURBO_KANALY_EKSPORT_MAKS": 500,
}
