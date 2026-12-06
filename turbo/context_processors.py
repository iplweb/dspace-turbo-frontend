from functools import lru_cache

from django.conf import settings
from django.contrib.staticfiles import finders

from turbo import branding, wyglad
from turbo.wyglad import motyw as M
from turbo.wyglad.nazwy import nazwa_zestawu


@lru_cache(maxsize=64)
def _plik_czcionki(identyfikator):
    """Arkusz czcionki z make fonts, jeśli jest (inaczej zapasowy krój)."""
    sciezka = f"turbo/fonty/{identyfikator}.css"
    return sciezka if finders.find(sciezka) else None


def turbo(request):
    wyg, motyw, _ = wyglad.wyglad_dla(request)
    atrybuty = dict(wyg.atrybuty)
    if tryb := wyglad.tryb_z_ciasteczka(request, motyw):
        atrybuty["data-bs-theme"] = tryb
    return {
        "nazwa_repozytorium": settings.TURBO_NAZWA,
        # Logo i favicon z site/branding/ (TURBO_SITE_DIR) albo z motywu.
        "logo": branding.logo(),
        "favicony": branding.favicony(),
        # Przełącznik języka tylko, gdy jest z czego wybierać.
        "jezyki": settings.LANGUAGES if len(settings.LANGUAGES) > 1 else [],
        "wyglad_css": wyg.css,
        "wyglad_atrybuty": atrybuty,
        "wyglad_tryb": atrybuty["data-bs-theme"],
        "wyglad_przelacznik": motyw["scheme"]["toggle"],
        "wyglad_czcionki": [
            p for f in wyg.czcionki if (p := _plik_czcionki(f)) is not None
        ],
        "zestawy": (
            [(i, nazwa_zestawu(i)) for i in M.zestawy()]
            if settings.TURBO_THEME_PICKER
            else []
        ),
        "zestaw_wybrany": request.COOKIES.get(wyglad.CIASTECZKO_ZESTAWU, ""),
    }
