"""Funkcje i filtry szablonów (turbo/jinja2_env.py).

Etykiety z tymi samymi kluczami i18n co dspace-angular (turbo/angular_labels.py),
dopiski wtyczek, ustawienia wtyczek, ikony, obrazy w kilku rozmiarach.
"""

import functools
from pathlib import Path

from jinja2 import pass_context
from markupsafe import Markup

from turbo import wtyczki
from turbo.angular_labels import LABELS
from turbo.uklad import typ_encji


def angular(klucz, domyslna):
    """Tekst klucza i18n Angulara albo ``domyslna``, gdy go nie znamy."""
    tekst = LABELS.get(klucz)
    return str(tekst) if tekst is not None else domyslna


def _dopiski(funkcje, *argumenty):
    # Wtyczka sama ucieka tekst z metadanych (format_html), jak w slotach.
    return Markup("".join(str(f(*argumenty)) for f in funkcje))


@pass_context
def dopisek(context, sekcja, indeks):
    """HTML wtyczek po wartości ``indeks`` sekcji (DOPISKI_POL); "" bez wtyczek."""
    if indeks >= len(sekcja.zrodla):
        return ""
    pole, wartosc = sekcja.zrodla[indeks]
    return dopisek_pola(context, pole, wartosc)


@pass_context
def dopisek_pola(context, pole, wartosc):
    if not (funkcje := wtyczki.dopiski_pola(pole)):
        return ""
    return _dopiski(
        funkcje, context.get("rekord"), pole, wartosc, context.get("request")
    )


@pass_context
def dopisek_powiazanego(context, powiazany):
    if not (funkcje := wtyczki.dopiski_powiazanych()):
        return ""
    return _dopiski(funkcje, context.get("rekord"), powiazany, context.get("request"))


def ustawienie(nazwa):
    """Ustawienie włączonej wtyczki (z jej USTAWIENIA) w szablonie:
    ``{{ ustawienie("TURBO_ZGODA_DNI") }}``. Tylko ustawienia wtyczek, żeby
    szablon nie sięgnął po SECRET_KEY czy hasło bazy."""
    from django.conf import settings

    if not any(nazwa in w.ustawienia for w in settings.TURBO_WTYCZKI):
        raise ValueError(f"{nazwa} to nie ustawienie wtyczki")
    return getattr(settings, nazwa)


def czesc_nazwy(nazwa, jezyki=""):
    """Część dwujęzycznej nazwy „Polska / English” w języku interfejsu.

    ``jezyki``: języki kolejnych części po przecinku, domyślnie TURBO_LANGUAGES.
    Inna liczba części albo inny język interfejsu: pierwsza część; nazwa bez
    „ / ” bez zmian. ``{{ w.nazwa|czesc_nazwy }}``, ``{{ x|czesc_nazwy("pl,en") }}``.
    """
    from django.conf import settings
    from django.utils.translation import get_language

    czesci = [c.strip() for c in str(nazwa).split(" / ")]
    if len(czesci) < 2:
        return nazwa
    kody = [k.strip() for k in jezyki.split(",") if k.strip()] or list(
        settings.TURBO_LANGUAGES
    )
    jezyk = get_language() or ""
    if len(kody) == len(czesci) and jezyk in kody:
        return czesci[kody.index(jezyk)]
    return czesci[0]


def etykieta_fasety(nazwa):
    """Nagłówek fasety: search.filters.filter.<nazwa>.head."""
    return angular(f"search.filters.filter.{nazwa}.head", nazwa)


IKONY = Path(__file__).resolve().parent / "ikony"


@functools.cache
def _ikona(nazwa):
    return (IKONY / f"{nazwa}.svg").read_text(encoding="utf-8")


def ikona(nazwa, klasa=""):
    """Ikona Font Awesome z turbo/ikony/ wstawiona w HTML (jak <i class="fas
    fa-…"> w Angularze, bez czcionki): 1em wysokości, kolor tekstu."""
    klasy = f"ikona {klasa}".strip()
    return Markup(
        _ikona(nazwa).replace(
            "<svg ", f'<svg class="{klasy}" aria-hidden="true" focusable="false" ', 1
        )
    )


def tekst_angulara(*czesci, domyslna=""):
    """Tekst klucza i18n Angulara sklejonego z ``czesci``:
    ``{{ tekst_angulara("search.filters.filter.", nazwa, ".label", domyslna="…") }}``."""
    return angular("".join(str(c) for c in czesci), domyslna)


def etykieta_filtra(nazwa):
    """Zastosowany filtr: search.filters.applied.f.<nazwa>."""
    return angular(f"search.filters.applied.f.{nazwa}", etykieta_fasety(nazwa))


def wartosc_fasety(wartosc, nazwa):
    """Wartość fasety: search.filters.<nazwa>.<wartość>, inaczej bez zmian."""
    return angular(f"search.filters.{nazwa}.{wartosc}", wartosc)


def etykieta_sortowania(pole, kierunek):
    """sorting.<pole>.<ASC|DESC>."""
    return angular(f"sorting.{pole}.{kierunek.upper()}", f"{pole} {kierunek}")


def etykieta_indeksu(nazwa):
    """Indeks przeglądania: browse.metadata.<id>."""
    return angular(f"browse.metadata.{nazwa}", nazwa)


def typ(nazwa):
    """Typ encji na etykiecie przy rekordzie."""
    return typ_encji(nazwa)


def klucz(slownik, nazwa):
    """``slownik|klucz("data-ap-recent")`` — klucze z myślnikiem."""
    return slownik.get(nazwa) if slownik else None


def plakietka_typu(nazwa):
    """Plakietka typu nad tytułem wiersza wyników (ds-type-badge Angulara):
    <typ>.listelement.badge, dla pozycji bez typu encji „Item”."""
    if not nazwa:
        return angular("item.listelement.badge", "Item")
    return angular(f"{nazwa.lower()}.listelement.badge", typ_encji(nazwa))


# --- obrazy w kilku rozmiarach (turbo/obrazy.py) ---------------------------------


def _format_oryginalu(plik):
    return {"jpeg": "jpg"}.get(plik.rozszerzenie, plik.rozszerzenie)


def srcset(warianty, oryginal):
    """``srcset`` z szerokościami; oryginał na końcu, gdy nie jest ogromny."""
    from turbo.obrazy import SZEROKOSCI

    czesci = [f"{w.url} {w.szerokosc}w" for w in warianty]
    if (
        warianty
        and warianty[0].format == _format_oryginalu(oryginal)
        and oryginal.szerokosc <= max(SZEROKOSCI[oryginal.nazwa])
    ):
        czesci.append(f"{oryginal.url} {oryginal.szerokosc}w")
    return ", ".join(czesci)


def domyslny_wariant(warianty, oryginal):
    """``src`` dla przeglądarek bez ``srcset``: zapasowy format, ok. 1280 px."""
    lista = list(warianty.values())[-1] if warianty else []
    if not lista:
        return oryginal.url
    return min(lista, key=lambda w: abs(w.szerokosc - 1280)).url


def rozmiary_banera(wariant):
    """``sizes`` banera: w wariancie ``split`` zdjęcie zajmuje pół ekranu."""
    if wariant == "split":
        return "(min-width: 48rem) 50vw, 100vw"
    return "100vw"


def srcset_x(warianty, oryginal):
    """``srcset`` logo z gęstościami: 1×, 2× (oryginał jako 2×, gdy nie ma węższego)."""
    if not warianty:
        return ""
    czesci = [f"{warianty[0].url} 1x"]
    if len(warianty) > 1:
        czesci.append(f"{warianty[1].url} 2x")
    elif warianty[0].format == _format_oryginalu(oryginal):
        czesci.append(f"{oryginal.url} 2x")
    return ", ".join(czesci)


def pierwszy_zapasowy(warianty):
    """Adres 1× w zapasowym formacie (ostatnim na liście)."""
    return list(warianty.values())[-1][0].url
