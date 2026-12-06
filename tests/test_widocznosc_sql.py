"""Przypadki brzegowe widoczności na prawdziwym schemacie DSpace'a.

Każdy test zmienia dane w transakcji właściciela bazy, sprawdza decyzję Turbo
na tym samym kursorze i fixture wycofuje transakcję. Dane demo nie mają
rekordów wycofanych, prywatnych ani pod embargiem, więc tworzymy je tutaj.
"""

import datetime

import pytest
from django.test import override_settings
from django.utils import timezone

from turbo.metadane import metadane_obiektu
from turbo.widocznosc import (
    StanPliku,
    StanRekordu,
    kontener_publiczny,
    stan_rekordu,
    widocznosc_pliku,
)

ANONIM = "(select uuid from epersongroup where name = 'Anonymous')"


def _jeden(kursor, sql):
    kursor.execute(sql)
    wiersz = kursor.fetchone()
    assert wiersz, f"dane demo nie mają obiektu do testu: {sql}"
    return str(wiersz[0])


@pytest.fixture
def rekord(kursor_wlasciciela):
    """Publiczny rekord z publicznym plikiem w pakiecie ORIGINAL."""
    return _jeden(
        kursor_wlasciciela,
        f"""
        select i.uuid from item i
          join item2bundle ib on ib.item_id = i.uuid
          join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
          join resourcepolicy r on r.dspace_object = bb.bitstream_id
         where i.in_archive and not i.withdrawn
           and r.action_id = 0 and r.epersongroup_id = {ANONIM}
         limit 1
        """,
    )


@pytest.fixture
def plik(kursor_wlasciciela, rekord):
    return _jeden(
        kursor_wlasciciela,
        f"""
        select bb.bitstream_id from item2bundle ib
          join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
          join resourcepolicy r on r.dspace_object = bb.bitstream_id
         where ib.item_id = '{rekord}'
           and r.action_id = 0 and r.epersongroup_id = {ANONIM}
         limit 1
        """,
    )


def _ustaw_politike_read(kursor, obiekt, *, start=None, koniec=None, grupa=ANONIM):
    kursor.execute(
        "delete from resourcepolicy where dspace_object = %s and action_id = 0",
        (obiekt,),
    )
    kursor.execute(
        f"""
        insert into resourcepolicy
            (policy_id, action_id, dspace_object, epersongroup_id,
             start_date, end_date, resource_type_id)
        values (nextval('resourcepolicy_seq'), 0, %s, {grupa}, %s, %s, null)
        """,
        (obiekt, start, koniec),
    )


# Data w strefie Turbo, jak w widocznosc.DZIS (nie data systemu ani bazy).
DZIS = timezone.localdate()
JUTRO = DZIS + datetime.timedelta(days=1)
WCZORAJ = DZIS - datetime.timedelta(days=1)


def test_publiczny_rekord(kursor_wlasciciela, rekord):
    assert stan_rekordu(rekord, kursor_wlasciciela) == StanRekordu.PUBLICZNY


def test_wycofany_rekord(kursor_wlasciciela, rekord):
    # Tak robi ItemServiceImpl.withdraw: withdrawn, poza archiwum,
    # polityki READ zamienione na WITHDRAWN_READ (12).
    kursor_wlasciciela.execute(
        "update item set withdrawn = true, in_archive = false where uuid = %s",
        (rekord,),
    )
    kursor_wlasciciela.execute(
        "update resourcepolicy set action_id = 12 "
        "where dspace_object = %s and action_id = 0",
        (rekord,),
    )
    assert stan_rekordu(rekord, kursor_wlasciciela) == StanRekordu.WYCOFANY


def test_rekord_w_trakcie_deponowania(kursor_wlasciciela, rekord):
    kursor_wlasciciela.execute(
        "update item set in_archive = false where uuid = %s", (rekord,)
    )
    assert stan_rekordu(rekord, kursor_wlasciciela) == StanRekordu.BRAK


def test_nieistniejacy_rekord(kursor_wlasciciela):
    assert (
        stan_rekordu("00000000-0000-0000-0000-000000000000", kursor_wlasciciela)
        == StanRekordu.BRAK
    )


def test_niewyszukiwalny_rekord_jest_dostepny_z_linku(kursor_wlasciciela, rekord):
    kursor_wlasciciela.execute(
        "update item set discoverable = false where uuid = %s", (rekord,)
    )
    assert stan_rekordu(rekord, kursor_wlasciciela) == StanRekordu.PUBLICZNY


def test_rekord_bez_read_dla_anonima(kursor_wlasciciela, rekord):
    kursor_wlasciciela.execute(
        "delete from resourcepolicy where dspace_object = %s and action_id = 0",
        (rekord,),
    )
    assert stan_rekordu(rekord, kursor_wlasciciela) == StanRekordu.ZASTRZEZONY


@pytest.mark.parametrize(
    ("start", "koniec", "oczekiwany"),
    [
        (JUTRO, None, StanRekordu.ZASTRZEZONY),  # embargo na rekordzie
        (DZIS, None, StanRekordu.PUBLICZNY),  # embargo mija dziś
        (None, WCZORAJ, StanRekordu.ZASTRZEZONY),  # dostęp wygasł
        (None, DZIS, StanRekordu.PUBLICZNY),  # dostęp do końca dnia
    ],
)
def test_daty_polityki_rekordu(kursor_wlasciciela, rekord, start, koniec, oczekiwany):
    _ustaw_politike_read(kursor_wlasciciela, rekord, start=start, koniec=koniec)
    assert stan_rekordu(rekord, kursor_wlasciciela) == oczekiwany


def test_read_przez_grupe_nadrzedna_anonima(kursor_wlasciciela, rekord):
    # Anonymous jako podgrupa grupy X: polityka dla X obejmuje anonima.
    nadrzedna = "(select uuid from epersongroup where name = 'Administrator')"
    _ustaw_politike_read(kursor_wlasciciela, rekord, grupa=nadrzedna)
    assert stan_rekordu(rekord, kursor_wlasciciela) == StanRekordu.ZASTRZEZONY
    kursor_wlasciciela.execute(
        f"insert into group2groupcache (parent_id, child_id) "
        f"values ({nadrzedna}, {ANONIM})"
    )
    assert stan_rekordu(rekord, kursor_wlasciciela) == StanRekordu.PUBLICZNY


def test_publiczny_plik(kursor_wlasciciela, plik):
    assert widocznosc_pliku(plik, kursor_wlasciciela).stan == StanPliku.PUBLICZNY


def test_plik_pod_embargiem(kursor_wlasciciela, plik):
    za_rok = DZIS + datetime.timedelta(days=365)
    _ustaw_politike_read(kursor_wlasciciela, plik, start=za_rok)
    w = widocznosc_pliku(plik, kursor_wlasciciela)
    assert w.stan == StanPliku.EMBARGO
    assert w.dostepny_od == za_rok


def test_plik_bez_read(kursor_wlasciciela, plik):
    kursor_wlasciciela.execute(
        "delete from resourcepolicy where dspace_object = %s and action_id = 0",
        (plik,),
    )
    assert widocznosc_pliku(plik, kursor_wlasciciela).stan == StanPliku.ZASTRZEZONY


def test_plik_w_pakiecie_bez_read(kursor_wlasciciela, plik):
    """Pakiet ORIGINAL bez READ dla anonima (dane WSB): REST nie pokazuje
    pakietu ani plików, Turbo też nie — mimo READ na samym pliku."""
    kursor_wlasciciela.execute(
        """
        delete from resourcepolicy where action_id = 0 and dspace_object in (
            select bundle_id from bundle2bitstream where bitstream_id = %s)
        """,
        (plik,),
    )
    assert widocznosc_pliku(plik, kursor_wlasciciela).stan == StanPliku.BRAK


def test_usuniety_plik(kursor_wlasciciela, plik):
    kursor_wlasciciela.execute(
        "update bitstream set deleted = true where uuid = %s", (plik,)
    )
    assert widocznosc_pliku(plik, kursor_wlasciciela).stan == StanPliku.BRAK


def test_kolekcja_bez_read(kursor_wlasciciela):
    kolekcja = _jeden(kursor_wlasciciela, "select uuid from collection limit 1")
    assert kontener_publiczny(kolekcja, kursor_wlasciciela)
    kursor_wlasciciela.execute(
        "delete from resourcepolicy where dspace_object = %s and action_id = 0",
        (kolekcja,),
    )
    assert not kontener_publiczny(kolekcja, kursor_wlasciciela)


def _wartosci(kursor, rekord, pole):
    return [w.wartosc for w in metadane_obiektu(rekord, kursor=kursor).get(pole, [])]


def test_security_level_metadanych(kursor_wlasciciela):
    # Rekord z co najmniej trzema autorami: place 0, 1, 2 dostają poziomy 0, 1, 2.
    kursor_wlasciciela.execute(
        """
        select v.dspace_object_id from metadatavalue v
          join metadatafieldregistry f using (metadata_field_id)
          join metadataschemaregistry s using (metadata_schema_id)
          join item i on i.uuid = v.dspace_object_id
         where s.short_id = 'dc' and f.element = 'contributor'
           and f.qualifier = 'author' and v.place in (0, 1, 2)
         group by 1 having count(distinct v.place) = 3
         limit 1
        """
    )
    wiersz = kursor_wlasciciela.fetchone()
    assert wiersz, "dane demo nie mają rekordu z trzema autorami"
    rekord = str(wiersz[0])
    kursor_wlasciciela.execute(
        """
        update metadatavalue v set security_level = v.place
          from metadatafieldregistry f, metadataschemaregistry s
         where v.dspace_object_id = %s and v.place in (0, 1, 2)
           and f.metadata_field_id = v.metadata_field_id
           and s.metadata_schema_id = f.metadata_schema_id
           and s.short_id = 'dc' and f.element = 'contributor'
           and f.qualifier = 'author'
        """,
        (rekord,),
    )
    places = [
        w.place
        for w in metadane_obiektu(rekord, kursor=kursor_wlasciciela)[
            "dc.contributor.author"
        ]
    ]
    assert 0 in places
    assert 1 not in places
    assert 2 not in places


def test_security_level_nie_dotyczy_kolekcji(kursor_wlasciciela):
    kolekcja = _jeden(kursor_wlasciciela, "select uuid from collection limit 1")
    kursor_wlasciciela.execute(
        "update metadatavalue set security_level = 2 where dspace_object_id = %s",
        (kolekcja,),
    )
    assert metadane_obiektu(kolekcja, rekord=False, kursor=kursor_wlasciciela)


def test_ukryte_pole(kursor_wlasciciela, rekord):
    pole = next(iter(metadane_obiektu(rekord, kursor=kursor_wlasciciela)))
    with override_settings(DSPACE_UKRYTE_POLA=[pole]):
        assert pole not in metadane_obiektu(rekord, kursor=kursor_wlasciciela)
    assert pole in metadane_obiektu(rekord, kursor=kursor_wlasciciela)


def test_zdublowany_place_jedna_wartosc(kursor_wlasciciela, rekord):
    pole, wartosci = next(
        iter(metadane_obiektu(rekord, kursor=kursor_wlasciciela).items())
    )
    kursor_wlasciciela.execute(
        """
        insert into metadatavalue
            (metadata_value_id, metadata_field_id, text_value, place, dspace_object_id)
        select nextval('metadatavalue_seq'), metadata_field_id, 'DUBLET', place,
               dspace_object_id
          from metadatavalue where dspace_object_id = %s and place = %s
           and metadata_field_id = (
               select f.metadata_field_id from metadatafieldregistry f
                 join metadataschemaregistry s using (metadata_schema_id)
                where s.short_id || '.' || f.element
                      || coalesce('.' || f.qualifier, '') = %s)
         limit 1
        """,
        (rekord, wartosci[0].place, pole),
    )
    po = metadane_obiektu(rekord, kursor=kursor_wlasciciela)[pole]
    assert [w.wartosc for w in po] == [w.wartosc for w in wartosci]
