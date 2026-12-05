"""Język interfejsu, wybierany tak jak w dspace-angular (LocaleService).

Kolejność: ciasteczko ``dsLanguage`` (ta sama nazwa co w Angularze, więc wybór
z panelu działa też tu, gdy obie aplikacje są w jednej domenie), potem
``Accept-Language`` przeglądarki dopasowany do włączonych języków
(``TURBO_LANGUAGES``), na końcu język domyślny (pierwszy z listy).

Język nigdy nie trafia do adresu: adresy mają być takie same jak w Angularze.
Strony różnią się więc tylko językiem — klucz cache go zawiera
(turbo/cache.py), a odpowiedzi mają ``Vary: Cookie, Accept-Language``.
"""

from django.conf import settings
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.utils import translation
from django.utils.cache import patch_vary_headers
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation.trans_real import parse_accept_lang_header

# Ciasteczko Angulara (LANG_COOKIE w locale.service.ts).
CIASTECZKO = "dsLanguage"
ROK = 365 * 24 * 3600


def _wlaczone():
    """kod małymi literami → kod jak w konfiguracji (np. ``pt-br`` → ``pt-BR``)."""
    return {kod.lower(): kod for kod in settings.TURBO_LANGUAGES}


def _dopasuj(kod, wlaczone):
    kod = (kod or "").strip().strip('"').lower().replace("_", "-")
    if kod in wlaczone:
        return wlaczone[kod]
    return None


def jezyk_z_zadania(request):
    wlaczone = _wlaczone()
    if jezyk := _dopasuj(request.COOKIES.get(CIASTECZKO), wlaczone):
        return jezyk
    for kod, _waga in parse_accept_lang_header(
        request.headers.get("Accept-Language", "")
    ):
        if kod == "*":
            continue
        # Angular porównuje dokładnie; dodatkowo „pl-PL” trafia w „pl”,
        # bo przeglądarki nie zawsze wysyłają sam kod języka.
        if jezyk := _dopasuj(kod, wlaczone) or _dopasuj(kod.split("-")[0], wlaczone):
            return jezyk
    return settings.LANGUAGE_CODE


class JezykMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        jezyk = jezyk_z_zadania(request)
        translation.activate(jezyk)
        request.LANGUAGE_CODE = translation.get_language()
        odpowiedz = self.get_response(request)
        patch_vary_headers(odpowiedz, ("Cookie", "Accept-Language"))
        odpowiedz.headers.setdefault("Content-Language", request.LANGUAGE_CODE)
        return odpowiedz


def ustaw_jezyk(request):
    """Przełącznik języka bez JS: formularz POST → ciasteczko → ta sama strona."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    cel = request.POST.get("next") or "/home"
    if not url_has_allowed_host_and_scheme(
        cel, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        cel = "/home"
    odpowiedz = HttpResponseRedirect(cel, status=303)
    if jezyk := _dopasuj(request.POST.get("language"), _wlaczone()):
        # Bez HttpOnly: Angular czyta to ciasteczko z JS (js-cookie).
        odpowiedz.set_cookie(CIASTECZKO, jezyk, max_age=ROK, path="/", samesite="Lax")
    return odpowiedz
