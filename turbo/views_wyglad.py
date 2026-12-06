"""Przełączniki wyglądu dla odwiedzających: tryb jasny/ciemny i zestaw (pokazy).

Oba działają bez JS (formularz POST → ciasteczko → powrót na tę samą stronę).
Tryb: ciasteczko dsColorScheme, to samo co w Angularze, więc wybór przenosi
się między panelem a Turbo w jednej domenie.
"""

from django.conf import settings
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.utils.http import url_has_allowed_host_and_scheme

from turbo.wyglad import CIASTECZKO_TRYBU, CIASTECZKO_ZESTAWU
from turbo.wyglad import motyw as M

ROK = 365 * 24 * 3600


def _powrot(request):
    cel = request.POST.get("next") or "/home"
    if not url_has_allowed_host_and_scheme(
        cel, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        cel = "/home"
    return HttpResponseRedirect(cel, status=303)


def tryb(request):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    odpowiedz = _powrot(request)
    if (wartosc := request.POST.get("tryb")) in ("light", "dark"):
        # Bez HttpOnly: skrypt w <head> (i Angular) czyta je z JS.
        odpowiedz.set_cookie(
            CIASTECZKO_TRYBU, wartosc, max_age=ROK, path="/", samesite="Lax"
        )
    return odpowiedz


def zestaw(request):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    odpowiedz = _powrot(request)
    if not settings.TURBO_THEME_PICKER:
        return odpowiedz
    wartosc = request.POST.get("zestaw", "")
    if wartosc in M.zestawy():
        odpowiedz.set_cookie(
            CIASTECZKO_ZESTAWU, wartosc, max_age=ROK, path="/", samesite="Lax"
        )
    else:  # „ustawienia repozytorium”: bez wybranego zestawu
        odpowiedz.delete_cookie(CIASTECZKO_ZESTAWU, path="/")
    return odpowiedz
