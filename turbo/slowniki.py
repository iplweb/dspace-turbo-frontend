"""Słowniki kontrolowane (przeglądanie hierarchiczne, np. /browse/srsc).

Drzewo bierzemy z REST DSpace'a (``/api/submission/vocabularyEntryDetails``):
to konfiguracja instalacji (plik XML w ``config/controlled-vocabularies``
backendu), nie dane, więc pobieramy je raz na dobę. Wartość węzła to
ścieżka etykiet z separatorem ``::`` — dokładnie to, co Angular wstawia do
filtra wyszukiwarki (``f.<faseta>=<wartość>,equals``).
"""

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from django.core.cache import cache

logger = logging.getLogger(__name__)

NA_STRONIE = 100
ROWNOLEGLOSC = 8


@dataclass
class Wezel:
    id: str  # np. srsc:SCB11
    etykieta: str
    wartosc: str
    notatka: str | None = None
    dzieci: list[Wezel] = field(default_factory=list)


def _strony(sciezka, klucz, parametry=None):
    """Wszystkie wpisy z kolejnych stron listy REST."""
    from turbo.rest import klient

    wpisy, strona = [], 0
    while True:
        odp = klient().get(
            sciezka, params={**(parametry or {}), "page": strona, "size": NA_STRONIE}
        )
        odp.raise_for_status()
        dane = odp.json()
        wpisy += dane.get("_embedded", {}).get(klucz, [])
        strona += 1
        if strona >= dane.get("page", {}).get("totalPages", 0):
            return wpisy


def _wezel(wpis):
    inne = wpis.get("otherInformation") or {}
    return Wezel(
        wpis["id"],
        wpis.get("display") or wpis["value"],
        wpis["value"],
        inne.get("note") or None,
    ), inne.get("hasChildren") == "true"


def _wczytaj(slownik):
    korzenie = []
    do_rozwiniecia = []
    for wpis in _strony(
        "/api/submission/vocabularyEntryDetails/search/top",
        "vocabularyEntryDetails",
        {"vocabulary": slownik},
    ):
        wezel, ma_dzieci = _wezel(wpis)
        korzenie.append(wezel)
        if ma_dzieci:
            do_rozwiniecia.append(wezel)

    def dzieci(wezel):
        wynik = []
        for wpis in _strony(
            f"/api/submission/vocabularyEntryDetails/{wezel.id}/children", "children"
        ):
            wynik.append(_wezel(wpis))
        return wezel, wynik

    # Poziom po poziomie, każdy poziom równolegle.
    with ThreadPoolExecutor(ROWNOLEGLOSC) as pula:
        while do_rozwiniecia:
            nastepne = []
            for rodzic, lista in pula.map(dzieci, do_rozwiniecia):
                for wezel, ma_dzieci in lista:
                    rodzic.dzieci.append(wezel)
                    if ma_dzieci:
                        nastepne.append(wezel)
            do_rozwiniecia = nastepne
    return korzenie


def drzewo(slownik) -> list[Wezel]:
    """Węzły najwyższego poziomu z zagnieżdżonymi dziećmi (kolejność jak w REST)."""
    klucz = f"turbo:slownik:{slownik}"
    if (wynik := cache.get(klucz)) is None:
        wynik = _wczytaj(slownik)
        cache.set(klucz, wynik, 24 * 3600)
    return wynik
