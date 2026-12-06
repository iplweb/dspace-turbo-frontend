"""Wygląd strony z tych samych ustawień co frontend Angulara.

Źródło (``TURBO_APPEARANCE``):

- ``panel`` (domyślnie): pole Site ``dspace.cms.theme``, które zapisuje edytor
  wyglądu w panelu; bez niego oryginalny wygląd DSpace'a (zestaw ``dspace``);
- id gotowego zestawu (``dspace``, ``night``, ``minimal``…);
- ``file``: plik JSON (``TURBO_APPEARANCE_FILE``) — ``preset`` + nadpisania,
  zapisuje go konfigurator (``make web-configure``).

Z ``TURBO_THEME_PICKER=1`` odwiedzający może wybrać zestaw (ciasteczko
``turboTheme``) — do pokazów. Klucz cache stron zawiera wersję wyglądu
i tryb z ciasteczka ``dsColorScheme`` (``klucz_cache``).

Moduły ``kolory``, ``paleta``, ``motyw`` i ``css`` nie zależą od Django
(korzysta z nich konfigurator); Django jest potrzebne tylko tutaj.
"""

import hashlib
import json
import logging
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

CIASTECZKO_TRYBU = "dsColorScheme"  # to samo co w Angularze (appearance.service)
CIASTECZKO_ZESTAWU = "turboTheme"


def _sql_motywu_panelu():
    from turbo.baza import id_pola

    return f"""
        select v.text_value from metadatavalue v
         where v.dspace_object_id = (select uuid from site limit 1)
           and v.metadata_field_id = {id_pola("'dspace.cms.theme'")}
         order by v.place limit 1
    """


def _z_panelu():
    """Tekst JSON z Site, najwyżej raz na 30 s (jak generacja list)."""
    from django.core.cache import cache
    from django.db import DatabaseError

    from turbo.baza import wiersz

    klucz = "turbo:wyglad:panel"
    if (tekst := cache.get(klucz)) is None:
        try:
            w = wiersz(_sql_motywu_panelu())
        except DatabaseError:
            # Bez bazy strona błędu i tak ma się wyrenderować: wygląd DSpace'a.
            logger.exception("Wygląd: nie da się odczytać dspace.cms.theme")
            return ""
        tekst = (w[0] if w else None) or ""
        cache.set(klucz, tekst, 30)
    return tekst


@lru_cache(maxsize=32)
def _z_json(tekst, tryb_pliku):
    from turbo.wyglad import motyw as M

    try:
        dane = json.loads(tekst)
    except json.JSONDecodeError as blad:
        logger.warning("Wygląd: zły JSON (%s), wygląd DSpace'a", blad)
        return M.zestaw("dspace")
    motyw, bledy = M.z_pliku(dane) if tryb_pliku else M.waliduj(dane)
    for b in bledy:
        logger.info("Wygląd: %s", b)
    return motyw


def _z_pliku(sciezka):
    from turbo.wyglad import motyw as M

    try:
        tekst = Path(sciezka).read_text(encoding="utf-8")
    except FileNotFoundError:
        logger.warning("Wygląd: brak pliku %s, wygląd DSpace'a", sciezka)
        return M.zestaw("dspace")
    return _z_json(tekst, True)


def motyw_dla(request):
    """Dokument wyglądu dla tego żądania."""
    from django.conf import settings

    from turbo.wyglad import motyw as M

    if settings.TURBO_THEME_PICKER and (
        wybrany := M.zestaw(request.COOKIES.get(CIASTECZKO_ZESTAWU, ""))
    ):
        return wybrany
    zrodlo = settings.TURBO_APPEARANCE
    if zrodlo == "panel":
        tekst = _z_panelu()
        return _z_json(tekst, False) if tekst else M.zestaw("dspace")
    if zrodlo == "file":
        return _z_pliku(settings.TURBO_APPEARANCE_FILE)
    return M.zestaw(zrodlo) or M.zestaw("dspace")


@lru_cache(maxsize=64)
def _renderuj(tekst):
    from turbo.wyglad.css import renderuj

    wyglad = renderuj(json.loads(tekst))
    for o in wyglad.ostrzezenia:
        logger.info("Wygląd: %s", o)
    return wyglad


def wyglad_dla(request):
    """(Wyglad, motyw, wersja) dla tego żądania; liczone raz na żądanie."""
    if (gotowy := getattr(request, "_turbo_wyglad", None)) is not None:
        return gotowy
    motyw = motyw_dla(request)
    tekst = json.dumps(motyw, sort_keys=True)
    wersja = hashlib.blake2b(tekst.encode(), digest_size=6).hexdigest()
    request._turbo_wyglad = (_renderuj(tekst), motyw, wersja)
    return request._turbo_wyglad


def tryb_z_ciasteczka(request, motyw):
    """light/dark z dsColorScheme — tylko gdy motyw pozwala przełączać."""
    tryb = request.COOKIES.get(CIASTECZKO_TRYBU)
    if motyw["scheme"]["toggle"] and tryb in ("light", "dark"):
        return tryb
    return None


def klucz_cache(request):
    """Część klucza cache stron: wersja wyglądu i tryb z ciasteczka."""
    _, motyw, wersja = wyglad_dla(request)
    return f"{wersja}:{tryb_z_ciasteczka(request, motyw) or ''}"
