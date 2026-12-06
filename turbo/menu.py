"""Menu nagłówka jak publiczne menu Angulara (DSpace 10).

Angular: „Communities & Collections”, „All of DSpace” (rozwijane: indeksy
przeglądania z /api/discover/browses, w tej samej kolejności) i „Statistics”
(gdy statystyki nie są tylko dla administratorów). Z ``header.megaMenu``
rozwijana lista staje się panelem na całą szerokość (style.css,
``data-ap-mega``). Bez JavaScriptu: ``<details>``/``<summary>``.
"""

import logging
from dataclasses import dataclass, field

import httpx
from django.conf import settings
from django.utils.translation import gettext_lazy as _

logger = logging.getLogger(__name__)

# „browse.comcol.by.<id>” / „menu.section.browse_global_by_<id>” w Angularze.
ETYKIETY_INDEKSOW = {
    "author": _("By Author"),
    "title": _("By Title"),
    "dateissued": _("By Issue Date"),
    "subject": _("By Subject"),
    "srsc": _("By Subject Category"),
}
# Gdy REST nie odpowiada: domyślne indeksy DSpace'a.
DOMYSLNE_INDEKSY = ("dateissued", "author", "title", "subject")


@dataclass
class Pozycja:
    etykieta: str
    url: str = ""
    podmenu: list[Pozycja] = field(default_factory=list)


def indeksy_przegladania():
    from turbo import solr

    try:
        return list(solr.konfiguracja().indeksy)
    except (httpx.HTTPError, KeyError, ValueError) as blad:
        logger.warning("Menu: indeksy przeglądania niedostępne (%s)", blad)
        return list(DOMYSLNE_INDEKSY)


def menu():
    """Pozycje menu nagłówka (bez logowania, które jest obok, jak w Angularze)."""
    przegladaj = [
        Pozycja(ETYKIETY_INDEKSOW.get(i, i), f"/browse/{i}")
        for i in indeksy_przegladania()
    ]
    pozycje = [
        Pozycja(_("Communities & Collections"), "/community-list"),
        Pozycja(_("All of DSpace"), podmenu=przegladaj),
    ]
    if not settings.DSPACE_STATYSTYKI_TYLKO_ADMIN:
        pozycje.append(Pozycja(_("Statistics"), "/statistics"))
    return pozycje
