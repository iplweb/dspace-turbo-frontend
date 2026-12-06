"""Paleta trybu jasnego i ciemnego: kopia engine/palette.ts (bez derivePalette)."""

from turbo.wyglad.kolory import (
    darken,
    from_hsl,
    kontrast,
    lighten,
    luminancja,
    mix,
    parsuj,
    readable_hsl,
    readable_on_all,
    to_hsl,
    z_alfa,
)


def settle(c, tryb):
    """Kolory tekstu czytelne na każdym tle, na którym leżą (palette.ts)."""
    karta = lighten(c["background"], 0.05) if tryb == "dark" else c["background"]
    strona = [c["background"], c["surface"], karta]
    return {
        **c,
        "primary": readable_hsl(c["primary"], c["background"], 3),
        "link": readable_on_all(c["link"], strona),
        "muted": readable_on_all(c["muted"], strona),
        "headerText": readable_hsl(c["headerText"], c["headerBg"]),
        "navText": readable_hsl(c["navText"], c["navBg"]),
        "footerText": readable_hsl(c["footerText"], c["footerBg"]),
    }


def flatten(kolor, pod):
    """Kolor półprzezroczysty położony na tle — jako pełny."""
    c = parsuj(kolor)
    if not c or c[3] >= 1:
        return kolor
    return mix(pod, z_alfa(kolor, 1), c[3])


def _czytelny(kolor, tlo, minimum, przesun):
    if kontrast(kolor, tlo) >= minimum:
        return kolor
    return readable_hsl(przesun(kolor), tlo, minimum)


def inny_tryb(tryb):
    return "light" if tryb == "dark" else "dark"


def kolory_przeciwne(c, z_trybu):
    return settle(_przeciwne(c, z_trybu), inny_tryb(z_trybu))


def _przeciwne(c, z_trybu):
    zrodlo = c["background"] if to_hsl(c["background"])[1] > 0.08 else c["primary"]
    th, ts, _, _ = to_hsl(zrodlo)
    tint_s = min(ts, 0.4) * 0.45
    tekst_h, tekst_s, _, _ = to_hsl(c["text"])
    if z_trybu == "light":
        tlo = from_hsl(th, tint_s, 0.09)
        powierzchnia = from_hsl(th, tint_s, 0.13)
        tekst = from_hsl(tekst_h, min(tekst_s, 0.12), 0.9)

        def lift(kolor):
            h, s, l, _ = to_hsl(kolor)
            jasnosc = max(l, 1 - l) if s < 0.1 else max(l, 0.35 + (1 - l) * 0.35)
            return from_hsl(h, min(s, 0.7), jasnosc)

        def ciemny_pasek(kolor, jasnosc, maks):
            h, s, l, _ = to_hsl(kolor)
            if luminancja(kolor) > 0.35:
                return from_hsl(th, tint_s, jasnosc)
            return from_hsl(h, s * 0.85, min(l, maks))

        header_bg = ciemny_pasek(c["headerBg"], 0.065, 0.2)
        nav_bg = ciemny_pasek(c["navBg"], 0.12, 0.22)
        footer_bg = ciemny_pasek(c["footerBg"], 0.065, 0.14)
        nakladka = parsuj(c["bannerOverlay"])
        if nakladka and luminancja(z_alfa(c["bannerOverlay"], 1)) > 0.35:
            banner_overlay = z_alfa(tlo, max(nakladka[3], 0.7))
        else:
            banner_overlay = c["bannerOverlay"]
        return {
            "primary": readable_hsl(lift(c["primary"]), tlo, 3),
            "accent": readable_hsl(lift(c["accent"]), tlo, 3),
            "link": readable_hsl(lift(c["link"]), tlo, 4.5),
            "background": tlo,
            "surface": powierzchnia,
            "text": tekst,
            "muted": readable_hsl(mix(tekst, tlo, 0.38), tlo, 4.5),
            "border": from_hsl(th, tint_s, 0.23),
            "headerBg": header_bg,
            "headerText": _czytelny(c["headerText"], header_bg, 4.5, lift),
            "navBg": nav_bg,
            "navText": _czytelny(c["navText"], nav_bg, 4.5, lift),
            "footerBg": footer_bg,
            "footerText": _czytelny(c["footerText"], footer_bg, 4.5, lift),
            "bannerText": _czytelny(
                c["bannerText"], flatten(banner_overlay, "#000000"), 4.5, lift
            ),
            "bannerOverlay": banner_overlay,
        }
    # ciemny → jasny
    tlo = from_hsl(th, tint_s, 0.985)
    powierzchnia = from_hsl(th, max(tint_s, 0.12), 0.95)
    tekst = from_hsl(tekst_h, min(tekst_s, 0.25), 0.14)

    def lower(kolor):
        h, s, l, _ = to_hsl(kolor)
        return from_hsl(h, s, min(l, 1 - l) if s < 0.1 else min(l, 0.5))

    def jasny_pasek(kolor, jasnosc):
        s = to_hsl(kolor)[1]
        if s > 0.3 and luminancja(kolor) > 0.02:
            return kolor
        return from_hsl(th, tint_s, jasnosc)

    header_bg = jasny_pasek(c["headerBg"], 1)
    nav_bg = jasny_pasek(c["navBg"], 0.97)
    footer_bg = jasny_pasek(c["footerBg"], 0.93)
    return {
        "primary": readable_hsl(lower(c["primary"]), tlo, 3),
        "accent": readable_hsl(lower(c["accent"]), tlo, 3),
        "link": readable_hsl(lower(c["link"]), tlo, 4.5),
        "background": tlo,
        "surface": powierzchnia,
        "text": tekst,
        "muted": readable_hsl(mix(tekst, tlo, 0.4), tlo, 4.5),
        "border": from_hsl(th, max(tint_s, 0.1), 0.86),
        "headerBg": header_bg,
        "headerText": _czytelny(c["headerText"], header_bg, 4.5, lower),
        "navBg": nav_bg,
        "navText": _czytelny(c["navText"], nav_bg, 4.5, lower),
        "footerBg": footer_bg,
        "footerText": _czytelny(c["footerText"], footer_bg, 4.5, lower),
        "bannerText": c["bannerText"],
        "bannerOverlay": c["bannerOverlay"],
    }


def kolory_trybu(motyw, tryb):
    """schemeColors: własna paleta motywu albo wyprowadzona przeciwna."""
    if tryb == motyw["mode"]:
        return motyw["colors"]
    return {
        **kolory_przeciwne(motyw["colors"], motyw["mode"]),
        **motyw["scheme"]["alternate"],
    }


def tryb_domyslny(motyw):
    """defaultScheme: 'light', 'dark' albo 'system'."""
    d = motyw["scheme"]["default"]
    return motyw["mode"] if d == "theme" else d


__all__ = ["darken", "flatten", "kolory_trybu", "settle", "tryb_domyslny"]
