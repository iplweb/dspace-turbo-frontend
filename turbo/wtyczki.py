"""Wtyczki: dodatkowe funkcje Turbo włączane konfiguracją (docs/plugins.md).

Wtyczka to katalog-pakiet Pythona (aplikacja Django). ``__init__.py`` zawiera
same deklaracje (czyta go settings.py, zanim Django wystartuje):

- ``SLOTY``: {nazwa slotu: szablon} — fragmenty HTML w miejscach z ``SLOTY``;
- ``USTAWIENIA``: {zmienna środowiskowa: wartość domyślna} — trafiają do
  ``django.conf.settings`` (typ jak wartość domyślna: str, int, bool).

Do tego opcjonalnie ``urls.py`` (adresy pod ``/__turbo__/<nazwa>/``),
``templates/``, ``static/`` i ``locale/`` — jak w każdej aplikacji Django.

Włączanie: ``TURBO_WTYCZKI`` w .env, lista po przecinku. Wpis bez "/" to
wtyczka z katalogu ``wtyczki/`` w repo; wpis ze "/" to ścieżka do katalogu
wtyczki albo do katalogu z wtyczkami (wtedy wszystkie z niego).

Ten moduł importuje settings.py, więc na poziomie modułu nie sięga do
``django.conf.settings``.
"""

import importlib.util
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

# Miejsca na stronach, w które wtyczka może wstawić HTML. Nowy slot: jedna
# linijka tutaj i ``{% slot "nazwa" %}`` w szablonie rdzenia (doklejone do
# istniejącej linii, żeby bez wtyczek HTML się nie zmienił).
SLOTY = {
    "glowa": "koniec <head> na każdej stronie (CSS, meta, skrypty)",
    "naglowek": "nagłówek każdej strony: w narzędziach, tuż przed „Log in”",
    "rekord_akcje": "strona rekordu (prosta i pełna): pod metadanymi, w kolumnie treści",
    "rekord_boczny": "strona rekordu: koniec lewej kolumny (pod „See also”)",
    "glowna": "strona główna: po sekcjach z ustawień wyglądu",
    "wyniki": "wyniki wyszukiwania (także w zbiorze i kolekcji): pasek nad listą, obok sortowania",
    "stopka": "każda strona: zaraz po stopce",
}

KATALOG_WBUDOWANYCH = Path(__file__).resolve().parent.parent / "wtyczki"
WZOR_NAZWY = re.compile(r"^[a-z][a-z0-9_]*$")
# Nazwy, których wtyczka nie może mieć (aplikacje i moduły już w Turbo).
ZAJETE = {"turbo", "turbo_site", "wtyczki", "staticfiles"}
# PLIKI_GLOWNE: sama nazwa pliku z rozszerzeniem; tych Turbo serwuje sam.
WZOR_PLIKU_GLOWNEGO = re.compile(r"^[a-z0-9][a-z0-9_.-]*\.[a-z0-9]+$")
PLIKI_TURBO = {"robots.txt", "favicon.ico", "sitemap_index.xml"}
WZOR_ROZSZERZENIA = re.compile(r"^[a-z0-9]{1,8}$")
WZOR_POLA = re.compile(r"^[a-z][a-zA-Z0-9]*\.[a-zA-Z0-9]+(\.[a-zA-Z0-9-]+)?$")


@dataclass
class Wtyczka:
    nazwa: str
    katalog: Path
    modul: str  # ścieżka importu, np. "wtyczki.cytowania"
    sloty: dict[str, str] = field(default_factory=dict)
    ustawienia: dict[str, object] = field(default_factory=dict)
    opis: str = ""
    # "llms.txt" → "views.llms_txt": plik w katalogu głównym serwisu.
    pliki_glowne: dict[str, str] = field(default_factory=dict)
    # "md" → ("text/markdown", "views.markdown"): /items/<id>.md i Accept.
    formaty_rekordu: dict[str, tuple[str, str]] = field(default_factory=dict)
    # "dc.contributor.author" → "dopiski.autor": HTML po wartości pola.
    dopiski_pol: dict[str, str] = field(default_factory=dict)
    # "dopiski.powiazany": HTML po powiązanym rekordzie (autor-encja).
    dopisek_powiazanego: str | None = None

    @property
    def ma_adresy(self):
        return (self.katalog / "urls.py").is_file()


def _blad(wtyczka, tekst):
    return ImproperlyConfigured(f"TURBO_WTYCZKI: wtyczka „{wtyczka}”: {tekst}")


def _katalogi(wpisy, baza: Path) -> list[Path]:
    """Katalogi wtyczek z wpisów TURBO_WTYCZKI, w kolejności wpisów."""
    wynik = []
    for wpis in wpisy:
        if "/" not in wpis:
            katalog = KATALOG_WBUDOWANYCH / wpis
            if not (katalog / "__init__.py").is_file():
                dostepne = sorted(
                    p.name
                    for p in KATALOG_WBUDOWANYCH.iterdir()
                    if (p / "__init__.py").is_file()
                )
                raise _blad(wpis, f"nie ma jej w wtyczki/ (są: {', '.join(dostepne)})")
            wynik.append(katalog)
            continue
        katalog = (baza / wpis).resolve()
        if (katalog / "__init__.py").is_file():
            wynik.append(katalog)
        elif katalog.is_dir():
            # Katalog z wtyczkami: każda podkatalog-pakiet, alfabetycznie.
            wynik += sorted(
                p for p in katalog.iterdir() if (p / "__init__.py").is_file()
            )
        else:
            raise _blad(wpis, f"katalog {katalog} nie istnieje")
    return wynik


def _importuj(nazwa, katalog: Path):
    """Pakiet wtyczki jako ``wtyczki.<nazwa>``, skądkolwiek pochodzi."""
    import wtyczki

    modul = f"wtyczki.{nazwa}"
    if modul in sys.modules:
        return sys.modules[modul]
    if katalog.parent == KATALOG_WBUDOWANYCH:
        return importlib.import_module(modul)
    spec = importlib.util.spec_from_file_location(
        modul, katalog / "__init__.py", submodule_search_locations=[str(katalog)]
    )
    pakiet = importlib.util.module_from_spec(spec)
    sys.modules[modul] = pakiet
    try:
        spec.loader.exec_module(pakiet)
    except BaseException:
        del sys.modules[modul]
        raise
    setattr(wtyczki, nazwa, pakiet)
    return pakiet


def wczytaj(wpisy, baza: Path) -> list[Wtyczka]:
    """Wtyczki z TURBO_WTYCZKI; każdy błąd to czytelny wyjątek przy starcie."""
    wynik: dict[str, Wtyczka] = {}
    for katalog in _katalogi(wpisy, baza):
        nazwa = katalog.name
        if not WZOR_NAZWY.match(nazwa) or nazwa in ZAJETE:
            raise _blad(
                nazwa,
                "nazwa katalogu musi pasować do [a-z][a-z0-9_]* "
                f"i nie może być żadną z: {', '.join(sorted(ZAJETE))}",
            )
        if nazwa in wynik:
            if wynik[nazwa].katalog == katalog:
                continue
            raise _blad(
                nazwa, f"dwie wtyczki o tej nazwie: {wynik[nazwa].katalog} i {katalog}"
            )
        try:
            pakiet = _importuj(nazwa, katalog)
        except Exception as blad:
            raise _blad(
                nazwa,
                f"nie daje się zaimportować ({katalog}/__init__.py): "
                f"{type(blad).__name__}: {blad}",
            ) from blad
        w = Wtyczka(
            nazwa,
            katalog,
            f"wtyczki.{nazwa}",
            dict(getattr(pakiet, "SLOTY", {})),
            dict(getattr(pakiet, "USTAWIENIA", {})),
            (pakiet.__doc__ or "").strip().split("\n")[0],
            dict(getattr(pakiet, "PLIKI_GLOWNE", {})),
            dict(getattr(pakiet, "FORMATY_REKORDU", {})),
            dict(getattr(pakiet, "DOPISKI_POL", {})),
            getattr(pakiet, "DOPISEK_POWIAZANEGO", None),
        )
        for pole in w.dopiski_pol:
            if not WZOR_POLA.match(pole):
                raise _blad(
                    nazwa,
                    f"DOPISKI_POL: „{pole}” to nie pole (schemat.element[.kwalifikator])",
                )
        for slot, szablon in w.sloty.items():
            if slot not in SLOTY:
                raise _blad(nazwa, f"nieznany slot „{slot}” (są: {', '.join(SLOTY)})")
            if not (katalog / "templates" / szablon).is_file():
                raise _blad(nazwa, f"slot „{slot}”: brak szablonu templates/{szablon}")
        for zmienna in w.ustawienia:
            if not re.match(r"^TURBO_[A-Z0-9_]+$", zmienna):
                raise _blad(
                    nazwa,
                    f"ustawienie „{zmienna}” musi zaczynać się "
                    "od TURBO_ i mieć wielkie litery",
                )
        _sprawdz_adresy(w, wynik.values())
        wynik[nazwa] = w
    return list(wynik.values())


def _sprawdz_adresy(w: Wtyczka, wczesniejsze):
    """PLIKI_GLOWNE i FORMATY_REKORDU: poprawne i niczyje."""
    for plik in w.pliki_glowne:
        if not WZOR_PLIKU_GLOWNEGO.match(plik) or plik in PLIKI_TURBO:
            raise _blad(
                w.nazwa,
                f"PLIKI_GLOWNE: „{plik}” to nie nazwa pliku (np. llms.txt) "
                f"albo plik Turbo ({', '.join(sorted(PLIKI_TURBO))})",
            )
        for inna in wczesniejsze:
            if plik in inna.pliki_glowne:
                raise _blad(
                    w.nazwa, f"PLIKI_GLOWNE: „{plik}” ma już wtyczka {inna.nazwa}"
                )
    for rozszerzenie, (typ, _widok) in w.formaty_rekordu.items():
        if not WZOR_ROZSZERZENIA.match(rozszerzenie) or "/" not in typ:
            raise _blad(
                w.nazwa,
                f"FORMATY_REKORDU: „{rozszerzenie}” → {typ!r}: rozszerzenie "
                "[a-z0-9]{1,8} i typ MIME (text/markdown)",
            )
        for inna in wczesniejsze:
            if rozszerzenie in inna.formaty_rekordu:
                raise _blad(
                    w.nazwa,
                    f"FORMATY_REKORDU: „{rozszerzenie}” ma już wtyczka {inna.nazwa}",
                )


def _wartosc(zmienna, tekst, domyslna):
    if isinstance(domyslna, bool):
        if tekst.strip().lower() in ("1", "true", "yes", "on"):
            return True
        if tekst.strip().lower() in ("0", "false", "no", "off", ""):
            return False
    elif isinstance(domyslna, int):
        try:
            return int(tekst)
        except ValueError:
            pass
    else:
        return tekst
    raise ImproperlyConfigured(
        f"{zmienna}={tekst!r}: oczekiwano {type(domyslna).__name__}"
    )


def ustawienia(wtyczki, srodowisko, istniejace) -> dict[str, object]:
    """Ustawienia wtyczek: wartość z .env albo domyślna z ``USTAWIENIA``."""
    wynik = {}
    for w in wtyczki:
        for zmienna, domyslna in w.ustawienia.items():
            if zmienna in istniejace or zmienna in wynik:
                raise _blad(w.nazwa, f"ustawienie {zmienna} już istnieje")
            tekst = srodowisko.get(zmienna)
            wynik[zmienna] = (
                domyslna if tekst is None else _wartosc(zmienna, tekst, domyslna)
            )
    return wynik


def nadpisanie(*wpisy) -> dict[str, object]:
    """Ustawienia do ``override_settings`` z włączonymi wtyczkami (testy)."""
    import os

    from django.conf import settings

    lista = wczytaj(wpisy, Path(settings.BASE_DIR))
    nowe = [w.modul for w in lista if w.modul not in settings.INSTALLED_APPS]
    return {
        "TURBO_WTYCZKI": lista,
        "INSTALLED_APPS": [*settings.INSTALLED_APPS, *nowe],
        **ustawienia(lista, os.environ, set()),
    }


def szablony_slotu(nazwa) -> list[str]:
    from django.conf import settings

    return [w.sloty[nazwa] for w in settings.TURBO_WTYCZKI if nazwa in w.sloty]


def adresy():
    """Wzorce URL wtyczek, każda pod ``__turbo__/<nazwa>/``, i ich PLIKI_GLOWNE."""
    from django.conf import settings
    from django.urls import include, path
    from django.utils.module_loading import import_string

    wynik = []
    for w in settings.TURBO_WTYCZKI:
        if w.ma_adresy:
            wynik.append(path(f"__turbo__/{w.nazwa}/", include(f"{w.modul}.urls")))
        for plik, widok in w.pliki_glowne.items():
            wynik.append(path(plik, import_string(f"{w.modul}.{widok}")))
    return wynik


def dopiski_pola(pole) -> list:
    """Funkcje (rekord, pole, Wartosc, request) → HTML wtyczek dla pola."""
    from django.conf import settings
    from django.utils.module_loading import import_string

    return [
        import_string(f"{w.modul}.{w.dopiski_pol[pole]}")
        for w in settings.TURBO_WTYCZKI
        if pole in w.dopiski_pol
    ]


def dopiski_powiazanych() -> list:
    """Funkcje (rekord, Powiazany, request) → HTML wtyczek."""
    from django.conf import settings
    from django.utils.module_loading import import_string

    return [
        import_string(f"{w.modul}.{w.dopisek_powiazanego}")
        for w in settings.TURBO_WTYCZKI
        if w.dopisek_powiazanego
    ]


def formaty_rekordu() -> dict[str, tuple[str, object]]:
    """Rozszerzenie → (typ MIME, widok(request, identyfikator)) z FORMATY_REKORDU."""
    from django.conf import settings
    from django.utils.module_loading import import_string

    return {
        rozszerzenie: (typ, import_string(f"{w.modul}.{widok}"))
        for w in settings.TURBO_WTYCZKI
        for rozszerzenie, (typ, widok) in w.formaty_rekordu.items()
    }


# --- API dla wtyczek ------------------------------------------------------------


def rekord_publiczny(identyfikator, request):
    """Rekord widoczny dla anonima albo Http404.

    Jedyna droga wtyczki do danych rekordu: widoczność (embargo, zastrzeżenie,
    wycofanie, pola ukryte) liczy ``turbo/widocznosc.py`` i ``turbo/metadane.py``,
    jak dla strony rekordu. Wtyczka nie pyta bazy sama.
    """
    from django.http import Http404

    from turbo.metadane import jezyk_dspace
    from turbo.rekord import uuid_rekordu, wczytaj_rekord
    from turbo.widocznosc import StanRekordu

    uuid = uuid_rekordu(identyfikator)
    rekord = (
        wczytaj_rekord(uuid, jezyk=jezyk_dspace(request.LANGUAGE_CODE))
        if uuid
        else None
    )
    if rekord is None or rekord.stan != StanRekordu.PUBLICZNY:
        raise Http404
    return rekord


def rekordy_publiczne(uuidy, request):
    """Wiele rekordów naraz (np. z wyszukiwarki), tylko publiczne, z widocznymi
    metadanymi, bez plików i powiązań; kolejność jak ``uuidy``."""
    from turbo.metadane import jezyk_dspace
    from turbo.rekord import rekordy_z_metadanymi

    return rekordy_z_metadanymi(uuidy, jezyk=jezyk_dspace(request.LANGUAGE_CODE))


def odcisk_rekordu(request, identyfikator, *args, **kwargs):
    """Odcisk do ``turbo.cache.cache_strony`` dla widoków wtyczki o rekordzie."""
    from turbo.rekord import odcisk_rekordu as odcisk
    from turbo.rekord import uuid_rekordu

    uuid = uuid_rekordu(identyfikator)
    return odcisk(uuid) if uuid else None
