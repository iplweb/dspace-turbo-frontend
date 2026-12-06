"""Dokument wyglądu (JSON jak dspace.cms.theme): zestawy i walidacja.

Ten sam schemat co silnik wyglądu dspace-iplweb (engine/theme.model.ts,
engine/validate.ts). Turbo czyta tylko to, czego używa (kolory, tryb jasny
i ciemny, typografia, kształt, szerokość, stopka); reszta dokumentu
(układy nagłówka, strony głównej, CSS administratora) jest ignorowana.

Bez Django: korzysta z tego też konfigurator (bin/configure.py).
"""

import copy
import json
from functools import cache
from pathlib import Path

from turbo.wyglad.kolory import jest_kolorem

PLIK_ZESTAWOW = Path(__file__).with_name("presets.json")

MODES = ("light", "dark")
SCHEME_DEFAULTS = ("theme", "light", "dark", "system")
HEADING_CASES = ("none", "uppercase", "small-caps")
BUTTON_STYLES = ("rounded", "pill", "square")
SHADOWS = ("none", "soft", "strong")
DENSITIES = ("compact", "normal", "spacious")
WIDTHS = ("narrow", "standard", "wide", "full")
FOOTER_VARIANTS = ("default", "minimal", "centered", "dark", "light")


@cache
def _dane():
    return json.loads(PLIK_ZESTAWOW.read_text(encoding="utf-8"))


def domyslny():
    """DEFAULT_THEME: oryginalny wygląd DSpace'a 10."""
    return copy.deepcopy(_dane()["default"])


def zestawy():
    """{id: dokument} wszystkich gotowych zestawów, w kolejności z silnika."""
    return {p["id"]: p["theme"] for p in _dane()["presets"]}


def zestaw(identyfikator):
    t = zestawy().get(identyfikator)
    return copy.deepcopy(t) if t is not None else None


def fonty():
    """{id: definicja} czcionek z silnika (engine/fonts.ts)."""
    return {f["id"]: f for f in _dane()["fonts"]}


def waliduj(dane, baza=None):
    """(motyw, błędy). Pola nieznane albo złe zostają z ``baza`` (domyślnie DSpace).

    Jak validateTheme: wartości spoza listy odrzucane, liczby przycinane do
    zakresu, kolory tylko w ścisłych postaciach (bez ucieczek w CSS).
    """
    bledy = []
    wynik = copy.deepcopy(baza) if baza is not None else domyslny()
    if not isinstance(dane, dict):
        return wynik, ["theme: not a JSON object"]

    def grupa(klucz):
        v = dane.get(klucz)
        if v is None:
            return {}
        if not isinstance(v, dict):
            bledy.append(f"{klucz}: not an object")
            return {}
        return v

    def jedno_z(zrodlo, sciezka, klucz, dozwolone, cel, pole):
        if klucz not in zrodlo:
            return
        v = zrodlo[klucz]
        if v not in dozwolone:
            bledy.append(f"{sciezka}.{klucz}: {v!r} is not one of {dozwolone}")
            return
        cel[pole] = v

    def liczba(zrodlo, sciezka, klucz, od, do, cel, calkowita=False):
        if klucz not in zrodlo:
            return
        v = zrodlo[klucz]
        if isinstance(v, bool) or not isinstance(v, int | float):
            bledy.append(f"{sciezka}.{klucz}: expected a number")
            return
        przyciete = max(od, min(do, round(v) if calkowita else v))
        if przyciete != v:
            bledy.append(f"{sciezka}.{klucz}: {v} adjusted to {przyciete}")
        cel[klucz] = przyciete

    def tak_nie(zrodlo, sciezka, klucz, cel):
        if klucz not in zrodlo:
            return
        if not isinstance(zrodlo[klucz], bool):
            bledy.append(f"{sciezka}.{klucz}: expected true or false")
            return
        cel[klucz] = zrodlo[klucz]

    for klucz, maks in (("name", 120), ("preset", 40)):
        v = dane.get(klucz)
        if isinstance(v, str) and len(v) <= maks:
            wynik[klucz] = v
    jedno_z(dane, "theme", "mode", MODES, wynik, "mode")

    def kolory_do(zrodlo, sciezka, cel):
        for k, v in zrodlo.items():
            if k not in wynik["colors"]:
                bledy.append(f"{sciezka}.{k}: unknown colour")
            elif not jest_kolorem(v):
                bledy.append(f"{sciezka}.{k}: {v!r} is not a colour")
            else:
                cel[k] = v

    kolory_do(grupa("colors"), "colors", wynik["colors"])

    sc = grupa("scheme")
    jedno_z(sc, "scheme", "default", SCHEME_DEFAULTS, wynik["scheme"], "default")
    tak_nie(sc, "scheme", "toggle", wynik["scheme"])
    if "alternate" in sc:
        if isinstance(sc["alternate"], dict):
            wynik["scheme"]["alternate"] = {}
            kolory_do(sc["alternate"], "scheme.alternate", wynik["scheme"]["alternate"])
        else:
            bledy.append("scheme.alternate: not an object")

    t, ty = grupa("typography"), wynik["typography"]
    for klucz in ("body", "headings"):
        if klucz in t:
            if t[klucz] in fonty():
                ty[klucz] = t[klucz]
            else:
                bledy.append(f"typography.{klucz}: unknown font {t[klucz]!r}")
    liczba(t, "typography", "baseSize", 12, 22, ty)
    liczba(t, "typography", "headingWeight", 300, 900, ty, calkowita=True)
    ty["headingWeight"] = round(ty["headingWeight"] / 100) * 100
    jedno_z(t, "typography", "headingCase", HEADING_CASES, ty, "headingCase")
    liczba(t, "typography", "headingSpacing", -0.05, 0.3, ty)
    liczba(t, "typography", "lineHeight", 1.2, 2, ty)

    s, ks = grupa("shape"), wynik["shape"]
    liczba(s, "shape", "radius", 0, 32, ks, calkowita=True)
    jedno_z(s, "shape", "buttons", BUTTON_STYLES, ks, "buttons")
    jedno_z(s, "shape", "shadow", SHADOWS, ks, "shadow")
    jedno_z(s, "shape", "density", DENSITIES, ks, "density")
    jedno_z(grupa("layout"), "layout", "width", WIDTHS, wynik["layout"], "width")
    tak_nie(grupa("header"), "header", "accentBar", wynik["header"])
    jedno_z(
        grupa("footer"),
        "footer",
        "variant",
        FOOTER_VARIANTS,
        wynik["footer"],
        "variant",
    )
    return wynik, bledy


def z_pliku(dane):
    """Plik wyglądu Turbo: ``preset`` + nadpisania (ten sam schemat)."""
    baza = zestaw(dane.get("preset")) if isinstance(dane, dict) else None
    return waliduj(dane, baza)
