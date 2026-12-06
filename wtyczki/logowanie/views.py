from django.conf import settings
from django.http import HttpResponseRedirect


def sciezka_w_panelu(nastepna: str) -> str:
    """Ścieżka strony w panelu: ta sama co w Turbo (adresy jak w Angularze).

    Tylko ścieżka na tej samej domenie; adres z innym hostem, ``//host``,
    ukośnik wsteczny albo strona samego Turbo (``/__turbo__/``) dają ``/``.
    """
    if (
        not nastepna.startswith("/")
        or nastepna.startswith(("//", "/__turbo__/"))
        or "\\" in nastepna
        or any(ord(z) < 32 for z in nastepna)
    ):
        return "/"
    return nastepna


def do_panelu(request):
    """Po zalogowaniu: ta sama strona w panelu, który przejmie sesję."""
    sciezka = sciezka_w_panelu(request.GET.get("next", "/"))
    return HttpResponseRedirect(settings.TURBO_PANEL_URL + sciezka)
