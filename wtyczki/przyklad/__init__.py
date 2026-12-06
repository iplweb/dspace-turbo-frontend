"""Przykładowa wtyczka: tekst pod stopką i strona /__turbo__/przyklad/.

Włączenie: TURBO_WTYCZKI=przyklad. Kopia tego katalogu to dobry początek
własnej wtyczki (docs/plugins.md).
"""

# Slot → szablon z templates/ tej wtyczki (lista slotów: turbo/wtyczki.py).
SLOTY = {"stopka": "przyklad/_stopka.html"}

# Zmienna z .env → wartość domyślna; w kodzie: settings.TURBO_PRZYKLAD_TEKST.
USTAWIENIA = {"TURBO_PRZYKLAD_TEKST": "Hello from the example plugin"}
