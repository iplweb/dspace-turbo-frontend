"""Filtr języka metadanych — kopia reguł DSpace 10, bez bazy."""

import pytest
from django.test import override_settings

from turbo.metadane import Wartosc, filtruj_jezyk, jezyk_dspace


def _w(wartosc, jezyk):
    return Wartosc(wartosc, jezyk, None, -1, 0)


def _wartosci(wynik):
    return [w.wartosc for w in wynik]


@pytest.mark.parametrize(
    ("dane", "jezyk", "obslugiwane", "oczekiwane"),
    [
        # Przypadek z demo: wartość „en” wypiera wartości bez języka.
        ([("z1", None), ("z2", "en"), ("z3", None)], "en", ["en"], ["z2"]),
        # Brak wartości w żadnym języku: zostaje wszystko.
        ([("a", None), ("b", "")], "en", ["en"], ["a", "b"]),
        # en_US to nie en: dopasowanie jest dokładne, więc wszystko.
        ([("t", "en_US"), ("u", None)], "en", ["en"], ["t", "u"]),
        # Czytelnik po polsku, pole ma pl i en.
        ([("pl", "pl"), ("en", "en")], "pl", ["pl", "en"], ["pl"]),
        # Czytelnik po polsku, pole tylko po angielsku: pierwszy obsługiwany
        # język, który coś daje.
        ([("en", "en"), ("x", None)], "pl", ["pl", "en"], ["en"]),
        # Język spoza obsługiwanych, ale wartości w nim są (krok 4).
        ([("de", "de"), ("x", None)], "de", ["en"], ["de"]),
    ],
)
def test_filtruj_jezyk(dane, jezyk, obslugiwane, oczekiwane):
    wartosci = [_w(*d) for d in dane]
    assert _wartosci(filtruj_jezyk(wartosci, jezyk, obslugiwane)) == oczekiwane


@override_settings(DSPACE_JEZYKI=["pl", "en"], DSPACE_JEZYK_DOMYSLNY="en")
@pytest.mark.parametrize(
    ("czytelnik", "oczekiwany"),
    [("pl", "pl"), ("pl_PL", "pl"), ("de", "en"), (None, "en"), ("en", "en")],
)
def test_jezyk_dspace(czytelnik, oczekiwany):
    assert jezyk_dspace(czytelnik) == oczekiwany
