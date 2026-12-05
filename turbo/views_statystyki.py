"""Strony statystyk odsłon — adresy i zawartość jak w Angularze.

``/statistics`` (cała witryna), ``/statistics/items/<id>``,
``/statistics/entities/<typ>/<id>``, ``/statistics/collections/<uuid>``,
``/statistics/communities/<uuid>``. Gdy DSpace pokazuje statystyki tylko
administratorom (``usage-statistics.authorization.admin.usage``), wszystko
idzie do panelu.
"""

import time

from django.conf import settings
from django.http import Http404
from django.shortcuts import render
from django.utils.translation import gettext as _

from turbo import statystyki
from turbo.baza import id_pola, wiersz, wiersze
from turbo.cache import cache_strony
from turbo.rekord import jako_uuid, sciezka_rekordu, uuid_rekordu
from turbo.views import do_panelu
from turbo.widocznosc import (
    StanRekordu,
    kontener_publiczny,
    stan_rekordu,
    stan_rekordu_sql,
)

# Odsłony przybywają cały czas: strona żyje w cache najwyżej 5 minut.
OKNO = 300


def _odcisk(request, *args, **kwargs):
    return str(int(time.time() // OKNO))


TYTUL = f"""
    (select v.text_value from metadatavalue v
      where v.dspace_object_id = o.uuid
        and v.metadata_field_id = {id_pola("'dc.title'")}
      order by v.place limit 1)
"""

SQL_OBIEKT = {
    statystyki.ITEM: f"select o.uuid, o.item_id, {TYTUL} from item o",
    statystyki.COLLECTION: (
        f"select o.uuid, o.collection_id, {TYTUL} from collection o"
    ),
    statystyki.COMMUNITY: f"select o.uuid, o.community_id, {TYTUL} from community o",
}


def _obiekt(typ, uuid):
    w = wiersz(SQL_OBIEKT[typ] + " where o.uuid = %(uuid)s", {"uuid": uuid})
    if not w:
        return None
    return statystyki.Obiekt(str(w[0]), typ, w[1], w[2] or "")


def _strona(request, obj):
    raporty = statystyki.raporty(obj)
    return render(
        request,
        "turbo/statystyki.html",
        {
            "nazwa": obj.nazwa,
            "raporty": [(statystyki.TYTULY[r.typ], r) for r in raporty if r.punkty],
        },
    )


@cache_strony(_odcisk, ttl=OKNO, max_age=60)
def statystyki_rekordu(request, identyfikator, typ=None):
    if settings.DSPACE_STATYSTYKI_TYLKO_ADMIN:
        return do_panelu(request)
    uuid = uuid_rekordu(identyfikator)
    if not uuid:
        raise Http404
    stan = stan_rekordu(uuid)
    if stan == StanRekordu.BRAK:
        raise Http404
    if stan != StanRekordu.PUBLICZNY:
        return do_panelu(request)
    return _strona(request, _obiekt(statystyki.ITEM, uuid))


@cache_strony(_odcisk, ttl=OKNO, max_age=60)
def statystyki_kontenera(request, rodzaj, uuid):
    if settings.DSPACE_STATYSTYKI_TYLKO_ADMIN:
        return do_panelu(request)
    uuid = jako_uuid(uuid)
    typ = statystyki.COMMUNITY if rodzaj == "communities" else statystyki.COLLECTION
    obj = _obiekt(typ, uuid) if uuid else None
    if obj is None:
        raise Http404
    if not kontener_publiczny(uuid):
        return do_panelu(request)
    return _strona(request, obj)


SQL_REKORDY = f"""
    select o.uuid::text, o.item_id, {TYTUL}, {stan_rekordu_sql("o")},
           exists (select 1 from handle h where h.resource_id = o.uuid),
           (select v.text_value from metadatavalue v
             where v.dspace_object_id = o.uuid
               and v.metadata_field_id = {id_pola("'dspace.entity.type'")}
             order by v.place limit 1)
      from item o
     where o.uuid::text = any(%(id)s) or o.item_id::text = any(%(id)s)
"""


@cache_strony(_odcisk, ttl=OKNO, max_age=60)
def statystyki_witryny(request):
    """Najczęściej oglądane rekordy (raport TotalVisits obiektu Site).

    Jak DSpace: rekord bez handle'a albo nieistniejący wypada z listy.
    W odróżnieniu od REST-a tytuł niepublicznego rekordu nie jest pokazywany.
    """
    if settings.DSPACE_STATYSTYKI_TYLKO_ADMIN:
        return do_panelu(request)
    top = statystyki.najczesciej_ogladane()
    rekordy = {}
    for u, legacy, tytul, stan, ma_handle, typ in wiersze(
        SQL_REKORDY, {"id": [i for i, _n in top]}
    ):
        if ma_handle:
            rekordy[u] = rekordy[str(legacy)] = (u, tytul, stan, typ)
    punkty = []
    for i, n in top:
        if i not in rekordy:
            continue
        u, tytul, stan, typ = rekordy[i]
        publiczny = stan == StanRekordu.PUBLICZNY
        punkty.append(
            (
                tytul if publiczny else _("(item not available)"),
                sciezka_rekordu(u, typ) if publiczny else None,
                n,
            )
        )
    return render(request, "turbo/statystyki_witryny.html", {"punkty": punkty})
