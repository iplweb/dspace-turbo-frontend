"""Test parytetu: decyzje Turbo = decyzje REST DSpace'a dla anonima.

Dla KAŻDEGO rekordu, pliku, zbioru i kolekcji w bazie pytamy REST jako anonim
i porównujemy z Turbo. Do tego metadane każdego publicznego rekordu muszą się
zgadzać wartość po wartości (wyłapuje rozjazd konfiguracji metadata.hide.*
i security_level). Każda różnica to potencjalny wyciek albo brak treści, więc
test blokuje wydanie.
"""

from concurrent.futures import ThreadPoolExecutor

import pytest

from turbo.metadane import metadane_obiektu
from turbo.widocznosc import (
    StanPliku,
    StanRekordu,
    kontenery_publiczne,
    stany_rekordow,
    widocznosc_plikow,
)

ROWNOLEGLOSC = 8


def _rownolegle(funkcja, elementy):
    with ThreadPoolExecutor(ROWNOLEGLOSC) as pula:
        return dict(zip(elementy, pula.map(funkcja, elementy), strict=True))


def _rozbieznosci(turbo, rest_publiczny):
    return {
        uuid: (turbo[uuid], kod)
        for uuid, kod in rest_publiczny.items()
        if (kod == 200) != turbo[uuid]
    }


def test_rekordy(rest):
    stany = stany_rekordow()
    kody = _rownolegle(lambda u: rest.get(f"core/items/{u}").status_code, list(stany))
    publiczne = {u: s == StanRekordu.PUBLICZNY for u, s in stany.items()}
    assert _rozbieznosci(publiczne, kody) == {}


def test_pliki(rest):
    stany = widocznosc_plikow()
    kody = _rownolegle(
        lambda u: rest.get(f"core/bitstreams/{u}").status_code, list(stany)
    )
    publiczne = {u: w.stan == StanPliku.PUBLICZNY for u, w in stany.items()}
    assert _rozbieznosci(publiczne, kody) == {}


def test_zbiory_i_kolekcje(rest):
    stany = kontenery_publiczne()

    def kod(uuid):
        # Nie wiemy z góry, czy to zbiór, czy kolekcja: 404 w jednym = pytamy drugi.
        odp = rest.get(f"core/communities/{uuid}")
        if odp.status_code == 404:
            odp = rest.get(f"core/collections/{uuid}")
        return odp.status_code

    assert _rozbieznosci(stany, _rownolegle(kod, list(stany))) == {}


def _metadane_rest(json):
    """(pole, place) → (wartość, język) oraz klucze zajęte przez metadane wirtualne.

    Metadane wirtualne (relacje encji) składa dopiero faza 1. Wirtualna wartość
    z tym samym (pole, place) co wartość z bazy wypiera ją w REST (wirtualne są
    pierwsze na liście, a TreeSet po place zostawia pierwszą), więc takie klucze
    wyłączamy z porównania po obu stronach.
    """
    zwykle, wirtualne = {}, set()
    for pole, wartosci in json["metadata"].items():
        for w in wartosci:
            klucz = (pole, w["place"])
            if (w.get("authority") or "").startswith("virtual::"):
                wirtualne.add(klucz)
            else:
                zwykle[klucz] = (w["value"], w["language"])
    return zwykle, wirtualne


def _metadane_turbo(uuid):
    return {
        (pole, w.place): (w.wartosc, w.jezyk)
        for pole, wartosci in metadane_obiektu(uuid).items()
        for w in wartosci
    }


def _zdublowane_place():
    """(uuid, pole, place) z więcej niż jedną wartością w bazie."""
    from django.db import connection

    with connection.cursor() as k:
        k.execute(
            """
            select v.dspace_object_id, s.short_id, f.element, f.qualifier, v.place
              from metadatavalue v
              join metadatafieldregistry f using (metadata_field_id)
              join metadataschemaregistry s using (metadata_schema_id)
             group by 1, 2, 3, 4, 5 having count(*) > 1
            """
        )
        return {
            (str(u), ".".join(x for x in (sch, el, kw) if x), pl)
            for u, sch, el, kw, pl in k.fetchall()
        }


def test_metadane_publicznych_rekordow(rest):
    publiczne = [u for u, s in stany_rekordow().items() if s == StanRekordu.PUBLICZNY]
    if not publiczne:
        pytest.skip("brak publicznych rekordów w bazie")
    z_rest = _rownolegle(
        lambda u: _metadane_rest(rest.get(f"core/items/{u}").json()), publiczne
    )
    # Przy zdublowanym place REST wybiera wartość przypadkowo (kolejność wierszy),
    # więc tam sprawdzamy tylko, że obie strony mają jedną wartość pod tym kluczem.
    dublety = _zdublowane_place()
    rozne = {}
    for uuid in publiczne:
        turbo = _metadane_turbo(uuid)
        rest_zwykle, rest_wirtualne = z_rest[uuid]
        for klucz in rest_wirtualne:
            turbo.pop(klucz, None)
        for klucz in [k for k in turbo if (uuid, *k) in dublety]:
            assert klucz in rest_zwykle
            turbo.pop(klucz)
            rest_zwykle.pop(klucz)
        if turbo != rest_zwykle:
            rozne[uuid] = {
                "tylko_turbo": sorted(set(turbo.items()) - set(rest_zwykle.items())),
                "tylko_rest": sorted(set(rest_zwykle.items()) - set(turbo.items())),
            }
    assert rozne == {}
