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


def _kod_rekordu(rest, uuid):
    odp = rest.get(f"core/items/{uuid}")
    # Wycofany: REST 200 z withdrawn=true, Turbo celowo 410 (nagrobek jak
    # w Angularze, bez metadanych): docs/specification.md, rozdz. 5.
    if odp.status_code == 200 and odp.json().get("withdrawn"):
        return "wycofany"
    return odp.status_code


def test_rekordy(rest):
    stany = stany_rekordow()
    kody = _rownolegle(lambda u: _kod_rekordu(rest, u), list(stany))
    rozne = {
        u: (stany[u], k)
        for u, k in kody.items()
        if (k == 200) != (stany[u] == StanRekordu.PUBLICZNY)
        and (k == "wycofany") != (stany[u] == StanRekordu.WYCOFANY)
    }
    assert rozne == {}


def _w_widocznym_pakiecie(rest, uuid):
    """Czy REST pokazuje anonimowi pakiet z tym plikiem (lista plików rekordu)."""
    odp = rest.get(f"core/bitstreams/{uuid}/bundle")
    return odp.status_code == 200


def test_pliki(rest):
    """Turbo wydaje plik ⇔ REST wydaje anonimowi jego treść (nie metadane:
    metadane pliku z READ dla innej grupy też dają 200).

    Wyjątek celowy: plik z READ w pakiecie bez READ (REST wyda treść, ale nie
    pokaże go na liście) — Turbo go nie zna (docs/specification.md, rozdz. 5).
    """
    stany = widocznosc_plikow()
    kody = _rownolegle(
        lambda u: rest.head(f"core/bitstreams/{u}/content").status_code, list(stany)
    )
    rozne = {
        u: (stany[u].stan, k)
        for u, k in kody.items()
        if (k == 200) != (stany[u].stan == StanPliku.PUBLICZNY)
    }
    rozne = {
        u: r
        for u, r in rozne.items()
        if not (r == (StanPliku.BRAK, 200) and not _w_widocznym_pakiecie(rest, u))
    }
    assert rozne == {}


def _pliki_rest(rest, uuid):
    """Pliki ORIGINAL, które REST pokazuje anonimowi na liście pakietów rekordu."""
    odp = rest.get(
        f"core/items/{uuid}/bundles?size=100&embed=bitstreams&embed.size=bitstreams=1000"
    )
    odp.raise_for_status()
    return {
        b["uuid"]
        for p in odp.json().get("_embedded", {}).get("bundles", [])
        if p["name"] == "ORIGINAL"
        for b in p["_embedded"]["bitstreams"]["_embedded"]["bitstreams"]
    }


def test_lista_plikow_rekordow(rest):
    """Pliki na stronie rekordu = pliki ORIGINAL z pakietów, które REST
    pokazuje anonimowi (pakiet bez READ znika razem z plikami)."""
    from turbo.rekord import wczytaj_rekord

    publiczne = [u for u, s in stany_rekordow().items() if s == StanRekordu.PUBLICZNY]
    z_rest = _rownolegle(lambda u: _pliki_rest(rest, u), publiczne)
    rozne = {}
    for u in publiczne:
        turbo = {p.uuid for p in wczytaj_rekord(u).pliki_glowne}
        if turbo != z_rest[u]:
            rozne[u] = (sorted(turbo - z_rest[u]), sorted(z_rest[u] - turbo))
    assert rozne == {}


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
