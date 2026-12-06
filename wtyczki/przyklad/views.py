from django.conf import settings
from django.shortcuts import render


def strona(request):
    return render(
        request, "przyklad/strona.html", {"tekst": settings.TURBO_PRZYKLAD_TEKST}
    )
