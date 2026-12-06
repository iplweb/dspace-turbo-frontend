"""Dokument wyglądu → zmienne CSS Turbo (odpowiednik engine/render.ts).

Kolory trybu liczymy tak samo jak Angular (paleta.kolory_trybu, te same
pochodne co modeColors w render.ts: wypełnienie przycisków, kolor linku po
najechaniu, tło kart, stopka według wariantu). Turbo nie ma Bootstrapa, więc
zamiast --bs-* i --ds-* wypisuje własne zmienne, których używa style.css.

Oba tryby są w CSS, gdy odwiedzający może przełączać (scheme.toggle) albo
decyduje urządzenie ('system'); bieżący wybiera atrybut
<html data-bs-theme> — jak w Angularze, z tym samym ciasteczkiem
dsColorScheme.

Bez Django: korzysta z tego też podgląd w konfiguratorze.
"""

from dataclasses import dataclass, field

from turbo.wyglad.kolory import (
    away,
    ciemny,
    darken,
    kontrast,
    lighten,
    mix,
    readable_hsl,
    shade,
    solid_fill,
    tekst_na,
    z_alfa,
)
from turbo.wyglad.motyw import fonty
from turbo.wyglad.paleta import flatten, inny_tryb, kolory_trybu, tryb_domyslny

SYSTEM_SANS = (
    'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'
)
FALLBACK = {
    "system": SYSTEM_SANS,
    "sans": SYSTEM_SANS,
    "display": SYSTEM_SANS,
    "serif": 'Georgia, Cambria, "Times New Roman", Times, serif',
    "slab": 'Rockwell, "Roboto Slab", Georgia, serif',
    "mono": "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
}
# Szerokość treści na progach Bootstrapa (containerCss w render.ts).
PROGI = ("576px", "768px", "992px", "1200px", "1400px")
SZEROKOSC = {
    "narrow": ("540px", "720px", "860px", "860px", "860px"),
    "standard": ("540px", "720px", "960px", "1140px", "1320px"),
    "wide": ("540px", "720px", "960px", "1280px", "1520px"),
    "full": ("none",) * 5,
}
CIENIE = {  # (spoczynek, najechanie) jak w render.ts
    "none": ("none", "none"),
    "soft": (
        "0 1px 2px rgba(0,0,0,.06),0 4px 14px rgba(0,0,0,.06)",
        "0 4px 10px rgba(0,0,0,.08),0 12px 28px rgba(0,0,0,.10)",
    ),
    "strong": (
        "0 2px 6px rgba(0,0,0,.14),0 10px 30px rgba(0,0,0,.14)",
        "0 6px 14px rgba(0,0,0,.18),0 18px 40px rgba(0,0,0,.18)",
    ),
}


def stos_czcionek(identyfikator):
    f = fonty().get(identyfikator) or fonty()["system"]
    zapas = FALLBACK[f["category"]]
    return f'"{f["family"]}", {zapas}' if f["family"] else zapas


def czcionki_do_pobrania(motyw):
    """Id czcionek z plikami (bez systemowej), bez powtórzeń."""
    t = motyw["typography"]
    return [
        f
        for f in dict.fromkeys((t["body"], t["headings"]))
        if fonty().get(f, {}).get("pkg")
    ]


def kolory_pochodne(motyw, tryb):
    """To, co CSS maluje w danym trybie (modeColors z render.ts, część Turbo)."""
    c = kolory_trybu(motyw, tryb)
    dark = tryb == "dark"
    wariant = motyw["footer"]["variant"]
    karta = lighten(c["background"], 0.05) if dark else c["background"]
    fill = solid_fill(c["primary"])
    # Plakietki z liczbą pozycji (bg-secondary w Angularze).
    secondary = solid_fill(mix(c["muted"], c["text"], 0.3))
    if wariant == "light":
        stopka_tlo, stopka_tekst = c["surface"], c["text"]
    elif wariant == "dark" and not ciemny(c["footerBg"]):
        stopka_tlo, stopka_tekst = darken(c["footerBg"], 0.6), "#f1f3f5"
    elif wariant == "minimal":
        stopka_tlo, stopka_tekst = c["background"], c["muted"]
    else:
        stopka_tlo, stopka_tekst = c["footerBg"], c["footerText"]
    # Najechanie nigdy nie czyta się gorzej niż kolor, który zastępuje.
    if kontrast(c["accent"], c["headerBg"]) >= min(
        7, kontrast(c["headerText"], c["headerBg"])
    ):
        nav_hover = c["accent"]
    else:
        nav_hover = away(c["headerText"], c["headerBg"], 0.25)
    return {
        **c,
        "cardBg": karta,
        "fill": fill,
        "fillText": tekst_na(fill),
        "secondary": secondary,
        "secondaryText": tekst_na(secondary),
        "linkHover": away(c["link"], c["background"], 0.18),
        "navHover": nav_hover,
        "inputBg": lighten(c["background"], 0.06) if dark else c["background"],
        "footerBgFinal": stopka_tlo,
        "footerTextFinal": stopka_tekst,
        "footerLink": readable_hsl(stopka_tekst, stopka_tlo),
        "shadowColor": "rgba(0,0,0,.45)" if dark else "rgba(0,0,0,.12)",
        "bannerFlat": flatten(c["bannerOverlay"], "#000000"),
        "bannerLink": _link_na_banerze(
            c["accent"], flatten(c["bannerOverlay"], "#000000")
        ),
        # Menu po najechaniu (navHoverBg/navTextHover w render.ts).
        "navHoverBg": shade(c["navBg"], 0.06),
        "navTextHover": readable_hsl(c["navText"], shade(c["navBg"], 0.06)),
        "heroBg": darken(c["background"], 0.35)
        if dark
        else mix(c["surface"], c["text"], 0.88),
    }


def _link_na_banerze(akcent, tlo):
    """bannerLink z render.ts: akcent, gdy czyta się jak tekst, inaczej jego odcień."""
    wlasny = readable_hsl(akcent, tlo, 7)
    if kontrast(wlasny, tlo) >= 4.5:
        return wlasny
    return tekst_na(tlo, darken(akcent, 0.6), lighten(akcent, 0.7))


@dataclass
class Para:
    co: str
    tekst: str
    tlo: str
    minimum: float
    wynik: float = field(init=False)

    def __post_init__(self):
        tlo = flatten(self.tlo, "#ffffff")
        self.tlo = tlo
        self.wynik = kontrast(flatten(self.tekst, tlo), tlo)

    @property
    def ok(self):
        return self.wynik >= self.minimum


def pary_kontrastu(motyw, tryb):
    """Pary tekst/tło, które maluje Turbo, z progiem WCAG AA."""
    d = kolory_pochodne(motyw, tryb)
    pary = [
        ("text", d["text"], d["background"]),
        ("muted text", d["muted"], d["background"]),
        ("links", d["link"], d["background"]),
        ("links (hover)", d["linkHover"], d["background"]),
        ("links on surfaces (filters, suggestions)", d["link"], d["surface"]),
        ("text on surfaces", d["text"], d["surface"]),
        ("muted text on surfaces", d["muted"], d["surface"]),
        ("text on cards", d["text"], d["cardBg"]),
        ("form fields", d["text"], d["inputBg"]),
        ("header text", d["headerText"], d["headerBg"]),
        ("header links (hover)", d["navHover"], d["headerBg"]),
        ("footer text", d["footerTextFinal"], d["footerBgFinal"]),
        ("footer links", d["footerLink"], d["footerBgFinal"]),
        ("buttons, badges, current page", d["fillText"], d["fill"]),
        ("item count badges", d["secondaryText"], d["secondary"]),
        ("banner text", d["bannerText"], d["bannerFlat"]),
        ("banner links", d["bannerLink"], d["bannerFlat"]),
        ("plain banner text", d["fillText"], d["fill"]),
        ("split banner text", d["text"], d["surface"]),
        # Nagłówki z tekstu banera (np. <h2> nad tytułem) mają kolor tekstu
        # banera (style.css: .baner :is(h1,…,h6){color:inherit}), nie --cichy.
        ("banner headings", d["bannerText"], d["bannerFlat"]),
        ("plain banner headings", d["fillText"], d["fill"]),
        ("split banner headings", d["text"], d["surface"]),
        ("menu bar (centered header, mega menu)", d["navText"], d["navBg"]),
        ("mega menu (hover)", d["navTextHover"], d["navHoverBg"]),
    ]
    return [Para(co, t, b, 4.5) for co, t, b in pary] + [
        Para("accent bar against the header (non-text)", d["accent"], d["headerBg"], 1)
    ]


def tryby(motyw):
    """renderedModes: oba, gdy można przełączać albo decyduje urządzenie."""
    domyslny = tryb_domyslny(motyw)
    if motyw["scheme"]["toggle"] or domyslny == "system":
        return [motyw["mode"], inny_tryb(motyw["mode"])]
    return [domyslny]


def _zmienne_trybu(motyw, tryb):
    d = kolory_pochodne(motyw, tryb)
    zmienne = {
        "--tlo": d["background"],
        "--karta": d["cardBg"],
        "--powierzchnia": d["surface"],
        "--tekst": d["text"],
        "--cichy": d["muted"],
        "--linia": d["border"],
        "--link": d["link"],
        "--link-hover": d["linkHover"],
        "--akcent": d["accent"],
        "--wypelnienie": d["fill"],
        "--wypelnienie-tekst": d["fillText"],
        "--plakietka": d["secondary"],
        "--plakietka-tekst": d["secondaryText"],
        "--pole-tlo": d["inputBg"],
        "--naglowek-tlo": d["headerBg"],
        "--naglowek-tekst": d["headerText"],
        "--naglowek-hover": d["navHover"],
        "--menu-tlo": d["navBg"],
        "--menu-tekst": d["navText"],
        "--stopka-tlo": d["footerBgFinal"],
        "--stopka-tekst": d["footerTextFinal"],
        "--stopka-link": d["footerLink"],
        "--zaznaczenie": z_alfa(d["primary"], 0.3),
        "--cien-kolor": d["shadowColor"],
        "--akcent-tlo": mix(d["surface"], d["primary"], 0.08),
        "--baner-tekst": d["bannerText"],
        "--baner-tlo": d["bannerOverlay"],
        "--baner-link": d["bannerLink"],
        "--hero-tlo": d["heroBg"],
        "--menu-hover-tlo": d["navHoverBg"],
        "--menu-hover-tekst": d["navTextHover"],
    }
    blok = ";".join(f"{k}:{v}" for k, v in zmienne.items())
    return f':root:where([data-bs-theme="{tryb}"]){{{blok};color-scheme:{tryb}}}'


@dataclass
class Wyglad:
    css: str
    atrybuty: dict
    czcionki: list
    ostrzezenia: list


def renderuj(motyw):
    """CSS (zmienne obu trybów + typografia i kształt) i atrybuty <html>."""
    from django.conf import settings

    if not settings.TURBO_APPEARANCE_FONTS:
        # Czcionki daje motyw Turbo (motyw.css): z ustawień wyglądu tylko
        # systemowe, nic do pobrania.
        t = {**motyw["typography"], "body": "system", "headings": "system"}
        motyw = {**motyw, "typography": t}
    t, ks = motyw["typography"], motyw["shape"]
    promien = ks["radius"]
    przycisk = {"pill": "50rem", "square": "0"}.get(ks["buttons"], f"{promien}px")
    gestosc = {"compact": ".75", "spacious": "1.35"}.get(ks["density"], "1")
    wspolne = {
        "--czcionka": stos_czcionek(t["body"]),
        "--czcionka-naglowkow": stos_czcionek(t["headings"]),
        "--waga-naglowkow": str(t["headingWeight"]),
        "--odstep-naglowkow": f"{t['headingSpacing']}em",
        "--wielkie-naglowki": "uppercase"
        if t["headingCase"] == "uppercase"
        else "none",
        "--kapitaliki": "small-caps" if t["headingCase"] == "small-caps" else "normal",
        "--interlinia": str(t["lineHeight"]),
        "--promien": f"{promien}px",
        "--promien-przycisku": przycisk,
        "--cien": CIENIE[ks["shadow"]][0],
        "--cien-hover": CIENIE[ks["shadow"]][1],
        "--logo": f"{motyw['header']['logoHeight']}px",
        "--kolumny": str(motyw["results"]["columns"]),
        "--gestosc": gestosc,
        "--pasek-akcentu": "5px" if motyw["header"]["accentBar"] else "0px",
    }
    css = [
        ":root{"
        + ";".join(f"{k}:{v}" for k, v in wspolne.items())
        + f";font-size:{t['baseSize']}px}}",
        *(_zmienne_trybu(motyw, tryb) for tryb in tryby(motyw)),
        *(
            f"@media (min-width:{prog}){{:root{{--szerokosc:{w}}}}}"
            for prog, w in zip(PROGI, SZEROKOSC[motyw["layout"]["width"]], strict=True)
        ),
    ]
    ostrzezenia = [
        f"{tryb}: low contrast {p.wynik:.1f}:1 (needs {p.minimum}:1) for {p.co}"
        for tryb in tryby(motyw)
        for p in pary_kontrastu(motyw, tryb)
        if not p.ok
    ]
    domyslny = tryb_domyslny(motyw)
    atrybuty = {
        "data-bs-theme": motyw["mode"] if domyslny == "system" else domyslny,
        "data-ap-scheme": domyslny,
        "data-ap": motyw.get("preset") or "custom",
        # Układy (style.css): te same atrybuty co w Angularze (render.ts).
        "data-ap-header": motyw["header"]["variant"],
        "data-ap-banner": motyw["home"]["banner"],
        "data-ap-results": motyw["results"]["layout"],
        "data-ap-filters": motyw["results"]["filters"],
        "data-ap-item": motyw["item"]["layout"],
        "data-ap-footer": motyw["footer"]["variant"],
        "data-ap-width": motyw["layout"]["width"],
        "data-ap-recent": motyw["home"]["recent"],
        "data-ap-communities": motyw["home"]["communities"],
        "data-ap-search": motyw["home"]["search"],
    }
    if motyw["scheme"]["toggle"]:
        atrybuty["data-ap-toggle"] = ""
    if motyw["header"]["sticky"]:
        atrybuty["data-ap-sticky"] = ""
    if motyw["header"]["megaMenu"]:
        atrybuty["data-ap-mega"] = ""
    if not motyw["results"]["thumbnails"]:
        atrybuty["data-ap-no-thumbnails"] = ""
    return Wyglad("\n".join(css), atrybuty, czcionki_do_pobrania(motyw), ostrzezenia)
