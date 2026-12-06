"""Kolory: kopia engine/color.ts silnika wyglądu dspace-iplweb (te same wyniki).

Zgodność z TypeScriptem pilnuje tests/test_wyglad.py na wektorach
wyeksportowanych z silnika (bin/appearance_export.mts).
"""

import math
import re

HEX = re.compile(r"^#([0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})$", re.IGNORECASE)
_NUM = r"\s*(-?(?:\d+(?:\.\d+)?|\.\d+))(%?)\s*"
RGB = re.compile(rf"^rgba?\({_NUM},{_NUM},{_NUM}(?:,{_NUM})?\)$", re.IGNORECASE)
RGB_SPACE = re.compile(rf"^rgba?\({_NUM}\s{_NUM}\s{_NUM}(?:/{_NUM})?\)$", re.IGNORECASE)


def _round(x):
    """Math.round z JS (połówki w górę), nie zaokrąglanie bankierskie."""
    return math.floor(x + 0.5)


def jest_kolorem(wartosc):
    """isThemeColor: tylko postaci, które można wstawić do CSS bez ucieczek."""
    return isinstance(wartosc, str) and (
        wartosc == "transparent"
        or bool(HEX.match(wartosc) or RGB.match(wartosc) or RGB_SPACE.match(wartosc))
    )


def _kanal(v, pct, maks=255):
    n = float(v)
    n = n / 100 * maks if pct == "%" else n
    return max(0.0, min(maks, n))


def _alfa(v, pct):
    if v is None:
        return 1.0
    n = float(v)
    return max(0.0, min(1.0, n / 100 if pct == "%" else n))


def _hsl_na_rgb(h, s, l):
    hue = ((h % 360) + 360) % 360 / 360
    if s == 0:
        return l * 255, l * 255, l * 255
    q = l * (1 + s) if l < 0.5 else l + s - l * s
    p = 2 * l - q

    def f(t):
        if t < 0:
            t += 1
        if t > 1:
            t -= 1
        if t < 1 / 6:
            return p + (q - p) * 6 * t
        if t < 1 / 2:
            return q
        if t < 2 / 3:
            return p + (q - p) * (2 / 3 - t) * 6
        return p

    return f(hue + 1 / 3) * 255, f(hue) * 255, f(hue - 1 / 3) * 255


def parsuj(tekst):
    """(r, g, b, a) albo None. #hex, rgb()/rgba(), transparent."""
    w = tekst.strip().lower()
    if w == "transparent":
        return (0.0, 0.0, 0.0, 0.0)
    if m := HEX.match(w):
        h = m.group(1)
        if len(h) <= 4:
            h = "".join(c + c for c in h)
        a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)
    if m := RGB.match(w) or RGB_SPACE.match(w):
        g = m.groups()
        return (
            _kanal(g[0], g[1]),
            _kanal(g[2], g[3]),
            _kanal(g[4], g[5]),
            _alfa(g[6], g[7]),
        )
    return None


def _hex2(n):
    return format(_round(n), "02x")


def na_hex(r, g, b, a=1.0):
    baza = f"#{_hex2(r)}{_hex2(g)}{_hex2(b)}"
    return baza + _hex2(a * 255) if a < 1 else baza


def trojka(kolor):
    r, g, b, _ = parsuj(kolor) or (0, 0, 0, 1)
    return f"{_round(r)}, {_round(g)}, {_round(b)}"


def mix(a, b, waga):
    x, y = parsuj(a), parsuj(b)
    if not x or not y:
        return a
    w = max(0.0, min(1.0, waga))
    return na_hex(*(x[i] + (y[i] - x[i]) * w for i in range(4)))


def darken(c, ile):
    return mix(c, "#000000", ile)


def lighten(c, ile):
    return mix(c, "#ffffff", ile)


def z_alfa(kolor, a):
    c = parsuj(kolor)
    return na_hex(c[0], c[1], c[2], max(0.0, min(1.0, a))) if c else kolor


def luminancja(kolor):
    c = parsuj(kolor)
    if not c:
        return 0.0

    def lin(v):
        s = v / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2])


def kontrast(a, b):
    la, lb = luminancja(a), luminancja(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def tekst_na(tlo, ciemny="#212529", jasny="#ffffff"):
    return ciemny if kontrast(tlo, ciemny) >= kontrast(tlo, jasny) else jasny


def ciemny(kolor):
    return luminancja(kolor) < 0.18


def shade(kolor, ile):
    return lighten(kolor, ile) if luminancja(kolor) < 0.08 else darken(kolor, ile)


def _hsl_z_rgb(r, g, b):
    r, g, b = r / 255, g / 255, b / 255
    mx, mn = max(r, g, b), min(r, g, b)
    l = (mx + mn) / 2
    if mx == mn:
        return 0.0, 0.0, l
    d = mx - mn
    s = d / (2 - mx - mn) if l > 0.5 else d / (mx + mn)
    if mx == r:
        h = (g - b) / d + (6 if g < b else 0)
    elif mx == g:
        h = (b - r) / d + 2
    else:
        h = (r - g) / d + 4
    return h * 60, s, l


def rotate_hue(kolor, stopnie):
    c = parsuj(kolor)
    if not c:
        return kolor
    if max(c[:3]) == min(c[:3]):
        return kolor
    h, s, l = _hsl_z_rgb(*c[:3])
    return na_hex(*_hsl_na_rgb(h + stopnie, s, l), c[3])


def readable_on(kolor, tlo, minimum=4.5):
    c = kolor
    for _ in range(14):
        if kontrast(c, tlo) >= minimum:
            break
        c = lighten(c, 0.12) if ciemny(tlo) else darken(c, 0.12)
    return c


def to_hsl(kolor):
    c = parsuj(kolor) or (0, 0, 0, 1)
    h, s, l = _hsl_z_rgb(*c[:3])
    return h, s, l, c[3]


def from_hsl(h, s, l, a=1.0):
    r, g, b = _hsl_na_rgb(h, max(0.0, min(1.0, s)), max(0.0, min(1.0, l)))
    return na_hex(r, g, b, a)


def readable_hsl(kolor, tlo, minimum=4.5):
    h, s, l, _ = to_hsl(kolor)
    w_gore = ciemny(tlo)
    wynik = from_hsl(h, s, l)
    i = 1
    while i <= 40 and kontrast(wynik, tlo) < minimum:
        wynik = from_hsl(h, s, l + (1 - l) * i / 40 if w_gore else l * (1 - i / 40))
        i += 1
    return wynik


def solid_fill(kolor, minimum=4.5):
    fg = tekst_na(kolor)
    return kolor if kontrast(fg, kolor) >= minimum else readable_hsl(kolor, fg, minimum)


def away(kolor, tlo, ile):
    return lighten(kolor, ile) if ciemny(tlo) else darken(kolor, ile)


def readable_on_all(kolor, tla, minimum=4.5):
    wynik = kolor
    for _ in range(4):
        najgorsze = tla[0]
        for b in tla[1:]:
            if kontrast(wynik, b) < kontrast(wynik, najgorsze):
                najgorsze = b
        if kontrast(wynik, najgorsze) >= minimum:
            break
        wynik = readable_hsl(wynik, najgorsze, minimum)
    return wynik
