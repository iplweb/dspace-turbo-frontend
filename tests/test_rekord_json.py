"""Parytet: ``wczytaj_rekord`` z jednym zapytaniem JSON (TURBO_REKORD_SQL=json)
daje dokładnie ten sam ``Rekord`` co osobne zapytania (``wiersze``).

Porównujemy obiekty (``==``) i ich ``repr`` — ten drugi łapie też różnicę
typów (np. ``date`` kontra tekst z JSON-a, ``UUID`` kontra ``str``).

1. Każdy rekord z bazy demo w każdym języku interfejsu Turbo i dodatkowo
   z kilkoma obsługiwanymi językami DSpace'a (filtr języka metadanych).
2. Przypadki, których demo nie ma (wersje, embargo, pliki zastrzeżone,
   security_level, wycofany rekord …): zmiany w transakcji właściciela bazy,
   wycofywanej na końcu, i oba warianty czytają przez ten sam kursor.
"""

import datetime

import pytest
from django.conf import settings
from django.db import connection
from django.test import override_settings
from django.utils import timezone, translation

import turbo.metadane
import turbo.rekord
from turbo import baza
from turbo.rekord import wczytaj_rekord

ANONIM = "(select uuid from epersongroup where name = 'Anonymous')"


def _oba(uuid, jezyk, pelny=True):
    with override_settings(TURBO_REKORD_SQL="wiersze"):
        wiersze = wczytaj_rekord(uuid, jezyk=jezyk, pelny=pelny)
    with override_settings(TURBO_REKORD_SQL="json"):
        json = wczytaj_rekord(uuid, jezyk=jezyk, pelny=pelny)
    return wiersze, json


def _sprawdz(uuid, jezyk, pelny=True):
    wiersze, json = _oba(uuid, jezyk, pelny)
    assert json == wiersze, uuid
    assert repr(json) == repr(wiersze), uuid
    return wiersze


def _wszystkie_rekordy():
    with connection.cursor() as k:
        k.execute("select uuid from item order by uuid")
        return [str(w[0]) for w in k.fetchall()]


# Języki interfejsu Turbo, wariant regionalny i język spoza listy.
JEZYKI = [None, *(kod for kod, _ in settings.LANGUAGES), "pl_PL", "de"]


@pytest.mark.parametrize(
    "jezyki_dspace",
    [settings.DSPACE_JEZYKI, ["en", "pl", "de"], ["pl", "en_US"]],
    ids=lambda j: ",".join(j),
)
def test_kazdy_rekord_w_kazdym_jezyku(jezyki_dspace):
    rekordy = _wszystkie_rekordy()
    assert len(rekordy) > 100
    publicznych = 0
    with override_settings(DSPACE_JEZYKI=jezyki_dspace):
        for jezyk in JEZYKI:
            with translation.override(jezyk or settings.LANGUAGE_CODE):
                for uuid in rekordy:
                    rekord = _sprawdz(uuid, jezyk)
                    publicznych += rekord.stan == "publiczny"
    assert publicznych > 100 * len(JEZYKI)


def test_podstawy_bez_tresci():
    for uuid in _wszystkie_rekordy()[:50]:
        _sprawdz(uuid, "en", pelny=False)


def test_nieistniejacy_rekord():
    assert _oba("00000000-0000-0000-0000-000000000000", "en") == (None, None)


# --- przypadki brzegowe na kursorze właściciela -------------------------------


@pytest.fixture
def na_kursorze(kursor_wlasciciela, monkeypatch):
    """Oba warianty czytają przez kursor właściciela (widzą zmiany z transakcji)."""

    def wiersze(sql, parametry=None, kursor=None):
        return baza.wiersze(sql, parametry, kursor or kursor_wlasciciela)

    def wiersz(sql, parametry=None, kursor=None):
        wynik = wiersze(sql, parametry, kursor)
        return wynik[0] if wynik else None

    monkeypatch.setattr(turbo.rekord, "wiersze", wiersze)
    monkeypatch.setattr(turbo.rekord, "wiersz", wiersz)
    monkeypatch.setattr(turbo.metadane, "wiersze", wiersze)
    return kursor_wlasciciela


def _jeden(k, sql, *parametry):
    k.execute(sql, parametry)
    wiersz = k.fetchone()
    assert wiersz, f"dane demo nie mają obiektu do testu: {sql}"
    return str(wiersz[0])


def _rekordy_z_plikami(k, ile):
    """Publiczne rekordy z plikiem w pakiecie ORIGINAL (demo: po jednym)."""
    k.execute(
        """
        select distinct ib.item_id from item2bundle ib
          join metadatavalue bn on bn.dspace_object_id = ib.bundle_id
                               and bn.text_value = 'ORIGINAL'
          join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
          join item i on i.uuid = ib.item_id
         where i.in_archive and not i.withdrawn
         order by 1 limit %s
        """,
        (ile,),
    )
    wynik = [str(w[0]) for w in k.fetchall()]
    assert len(wynik) == ile, "dane demo nie mają rekordów z plikami"
    return wynik


def _pliki_oryginalu(k, rekord):
    k.execute(
        """
        select bb.bitstream_id from item2bundle ib
          join metadatavalue bn on bn.dspace_object_id = ib.bundle_id
                               and bn.text_value = 'ORIGINAL'
          join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
         where ib.item_id = %s order by bb.bitstream_order
        """,
        (rekord,),
    )
    return [str(w[0]) for w in k.fetchall()]


def _polityka_read(k, obiekt, *, start=None, koniec=None):
    k.execute(
        "delete from resourcepolicy where dspace_object = %s and action_id = 0",
        (obiekt,),
    )
    k.execute(
        f"""
        insert into resourcepolicy
            (policy_id, action_id, dspace_object, epersongroup_id,
             start_date, end_date, resource_type_id)
        values (nextval('resourcepolicy_seq'), 0, %s, {ANONIM}, %s, %s, null)
        """,
        (obiekt, start, koniec),
    )


def _osoba_z_publikacjami(k):
    return _jeden(
        k,
        """
        select r.right_id from relationship r
          join relationship_type rt on rt.id = r.type_id
         where rt.leftward_type = 'isAuthorOfPublication'
         group by 1 having count(*) >= 3 order by count(*) desc, 1 limit 1
        """,
    )


def _sprawdz_na_kursorze(*uuidy):
    for jezyk in ("en", "pl"):
        with translation.override(jezyk):
            for uuid in uuidy:
                _sprawdz(uuid, jezyk)


def test_pliki_embargo_zastrzezone_usuniete(na_kursorze):
    k = na_kursorze
    embargo, zastrzezony = _rekordy_z_plikami(k, 2)
    plik_e, plik_z = (
        _pliki_oryginalu(k, embargo)[0],
        _pliki_oryginalu(k, zastrzezony)[0],
    )
    dzis = timezone.localdate()
    _polityka_read(k, plik_e, start=dzis + datetime.timedelta(days=30))
    k.execute(
        "delete from resourcepolicy where dspace_object = %s and action_id = 0",
        (plik_z,),
    )
    w = wczytaj_rekord(embargo, jezyk="en").pliki[0].widocznosc
    assert w.stan == "embargo"
    assert w.dostepny_od == dzis + datetime.timedelta(days=30)
    assert wczytaj_rekord(zastrzezony, jezyk="en").pliki[0].widocznosc.stan == (
        "zastrzezony"
    )
    _sprawdz_na_kursorze(embargo, zastrzezony)
    # Pakiet bez READ: pliki zostają z BRAK; usunięty plik nie wchodzi wcale.
    k.execute(
        """
        delete from resourcepolicy where action_id = 0 and dspace_object in (
            select bundle_id from bundle2bitstream where bitstream_id = %s)
        """,
        (plik_e,),
    )
    k.execute("update bitstream set deleted = true where uuid = %s", (plik_z,))
    assert wczytaj_rekord(embargo, jezyk="en").pliki[0].widocznosc.stan == "brak"
    assert wczytaj_rekord(zastrzezony, jezyk="en").pliki == []
    _sprawdz_na_kursorze(embargo, zastrzezony)


def test_metadane_security_level_jezyki_dublety(na_kursorze):
    k = na_kursorze
    rekord = _rekordy_z_plikami(k, 1)[0]
    k.execute(
        """
        update metadatavalue set security_level = place %% 3
         where dspace_object_id = %s
        """,
        (rekord,),
    )
    # Te same pola w kilku językach i bez języka; zdublowany place.
    k.execute(
        """
        insert into metadatavalue
            (metadata_value_id, metadata_field_id, text_value, text_lang, place,
             dspace_object_id, authority, confidence)
        select nextval('metadatavalue_seq'), metadata_field_id,
               text_value || ' [' || j || ']', nullif(j, '-'), place, dspace_object_id,
               'auth-' || j, 600
          from metadatavalue, unnest(array['pl', 'en', 'en_US', '-', 'de']) j
         where dspace_object_id = %s
        """,
        (rekord,),
    )
    for jezyki in (["en"], ["pl", "en"], ["de", "pl", "en_US"]):
        with override_settings(DSPACE_JEZYKI=jezyki):
            _sprawdz_na_kursorze(rekord)
    with override_settings(DSPACE_UKRYTE_POLA=["dc.title", "dc.contributor.author"]):
        _sprawdz_na_kursorze(rekord)


def test_stany_rekordu(na_kursorze):
    k = na_kursorze
    wycofany, zastrzezony, deponowany = (
        str(w[0])
        for w in (
            k.execute(
                "select uuid from item where in_archive and not withdrawn"
                " order by uuid limit 3"
            ).fetchall()
        )
    )
    k.execute(
        "update item set withdrawn = true, in_archive = false where uuid = %s",
        (wycofany,),
    )
    k.execute(
        "delete from resourcepolicy where dspace_object = %s and action_id = 0",
        (zastrzezony,),
    )
    k.execute("update item set in_archive = false where uuid = %s", (deponowany,))
    for uuid, stan in (
        (wycofany, "wycofany"),
        (zastrzezony, "zastrzezony"),
        (deponowany, "brak"),
    ):
        assert wczytaj_rekord(uuid, jezyk="en").stan == stan
        _sprawdz_na_kursorze(uuid)


def test_powiazania_niepubliczne_i_bez_metadanych(na_kursorze):
    k = na_kursorze
    osoba = _osoba_z_publikacjami(k)
    k.execute(
        """
        select r.left_id from relationship r where r.right_id = %s
         order by r.right_place limit 3
        """,
        (osoba,),
    )
    pierwsza, druga, trzecia = (str(w[0]) for w in k.fetchall())
    k.execute(
        "delete from resourcepolicy where dspace_object = %s and action_id = 0",
        (pierwsza,),
    )
    k.execute("delete from metadatavalue where dspace_object_id = %s", (druga,))
    # Ten sam rekord w dwóch grupach (druga relacja innego typu).
    k.execute(
        """
        insert into relationship (id, left_id, type_id, right_id, left_place,
                                  right_place)
        select nextval('relationship_id_seq'), left_id,
               (select rt.id from relationship_type rt where rt.id <> r.type_id
                 order by rt.id limit 1),
               right_id, 0, 0
          from relationship r where left_id = %s and right_id = %s
        """,
        (trzecia, osoba),
    )
    _sprawdz_na_kursorze(osoba, trzecia)


def test_kolekcje_i_okruszki(na_kursorze):
    k = na_kursorze
    rekord = _rekordy_z_plikami(k, 1)[0]
    # Rekord w trzech kolekcjach, jedna bez tytułu.
    k.execute(
        """
        insert into collection2item (collection_id, item_id)
        select c.uuid, %s from collection c
         where not exists (select 1 from collection2item ci
                            where ci.item_id = %s and ci.collection_id = c.uuid)
         order by c.uuid limit 2
        """,
        (rekord, rekord),
    )
    k.execute(
        """
        delete from metadatavalue where dspace_object_id = (
            select ci.collection_id from collection2item ci
              join item i on i.uuid = ci.item_id
             where ci.item_id = %s and ci.collection_id <> i.owning_collection
             order by 1 limit 1)
        """,
        (rekord,),
    )
    _sprawdz_na_kursorze(rekord)
    # Bez kolekcji właścicielskiej (NULL): kolejność po nazwie.
    k.execute("update item set owning_collection = null where uuid = %s", (rekord,))
    _sprawdz_na_kursorze(rekord)
    # Bez żadnej kolekcji: ani kolekcji, ani okruszków.
    k.execute("delete from collection2item where item_id = %s", (rekord,))
    assert wczytaj_rekord(rekord, jezyk="en").okruszki == []
    _sprawdz_na_kursorze(rekord)


def test_wersje(na_kursorze):
    k = na_kursorze
    v1, v2, v3 = (
        str(w[0])
        for w in k.execute(
            """
            select i.uuid from item i
             where i.in_archive and not i.withdrawn
               and not exists (select 1 from versionitem v where v.item_id = i.uuid)
             order by i.uuid limit 3
            """
        ).fetchall()
    )
    k.execute("update item set in_archive = false where uuid = %s", (v3,))
    vh, vi = k.execute(
        "select coalesce(max(versionhistory_id), 0) + 1,"
        " (select coalesce(max(versionitem_id), 0) from versionitem)"
        " from versionhistory"
    ).fetchone()
    k.execute("insert into versionhistory (versionhistory_id) values (%s)", (vh,))
    daty = (
        datetime.datetime(2026, 1, 2, 3, 4, 5, 123456),
        None,
        datetime.datetime(2026, 1, 3),
    )
    for numer, (uuid, data) in enumerate(zip((v1, v2, v3), daty), start=1):
        k.execute(
            "insert into versionitem (versionitem_id, version_number, version_date,"
            " version_summary, versionhistory_id, item_id)"
            " values (%s, %s, %s, %s, %s, %s)",
            (
                vi + numer,
                numer,
                data,
                f"zmiana {numer}" if numer != 2 else None,
                vh,
                uuid,
            ),
        )
    assert [w.numer for w in wczytaj_rekord(v1, jezyk="en").wersje] == [3, 2, 1]
    _sprawdz_na_kursorze(v1, v2)
    with override_settings(DSPACE_WERSJE_TYLKO_ADMIN=True):
        assert wczytaj_rekord(v1, jezyk="en").wersje == []
        _sprawdz_na_kursorze(v1, v2)
