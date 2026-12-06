"""Aktualności: /news (archiwum) i /news/<adres> — jak w dspace-iplweb."""

from django.http import Http404
from django.shortcuts import render

from turbo import aktualnosci as A
from turbo.cache import cache_strony
from turbo.views_info import _odcisk


def _wpis(a, jezyk):
    return {
        "a": a,
        "data": A.data(a.date, jezyk),
        "zajawka": A.zajawka(a.html),
    }


def wpisy(lista, jezyk):
    return [_wpis(a, jezyk) for a in lista]


@cache_strony(_odcisk, ttl=3600, max_age=300)
def lista(request):
    try:
        numer = int(request.GET.get("page", "1"))
    except ValueError:
        numer = 1
    pozycje, numer, stron = A.strona(A.widoczne(request.LANGUAGE_CODE), numer)
    return render(
        request,
        "turbo/aktualnosci.html",
        {
            "wpisy": wpisy(pozycje, request.LANGUAGE_CODE),
            "numer": numer,
            "stron": stron,
            "numery": range(1, stron + 1),
        },
    )


@cache_strony(_odcisk, ttl=3600, max_age=300)
def wpis(request, adres):
    a = A.po_adresie(adres, request.LANGUAGE_CODE)
    if a is None:
        raise Http404
    html = A.oczysc(a.html)
    return render(
        request,
        "turbo/aktualnosc.html",
        {
            "a": a,
            "data": A.data(a.date, request.LANGUAGE_CODE),
            "html": html,
            "opis": A.zajawka(a.html, 200) or a.title,
            "obraz": A.pierwszy_obraz(html),
        },
    )
