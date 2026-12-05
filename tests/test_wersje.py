"""Historia wersji rekordu: kolejność, bieżąca, najnowsza — jak DSpace i Angular.

Demo nie ma wersji, więc tworzymy historię w transakcji właściciela bazy
(wycofywanej na końcu) i sprawdzamy zapytania Turbo na tym samym kursorze.
"""

import datetime

import pytest
from django.test import Client, override_settings

from turbo.baza import wiersz
from turbo.rekord import SQL_ODCISK, wersje_rekordu
from turbo.views import SQL_WERSJA
from turbo.widocznosc import StanRekordu


def _rekordy(kursor, ile):
    kursor.execute(
        """
        select i.uuid from item i
         where i.in_archive and not i.withdrawn
           and not exists (select 1 from versionitem v where v.item_id = i.uuid)
         order by i.uuid limit %s
        """,
        (ile,),
    )
    return [str(w[0]) for w in kursor.fetchall()]


@pytest.fixture
def historia(kursor_wlasciciela):
    """Trzy wersje: 1 i 2 w archiwum, 3 w przygotowaniu (in_archive = false)."""
    k = kursor_wlasciciela
    v1, v2, v3 = _rekordy(k, 3)
    k.execute("update item set in_archive = false where uuid = %s", (v3,))
    k.execute(
        "select coalesce(max(versionhistory_id), 0) + 1,"
        " (select coalesce(max(versionitem_id), 0) from versionitem)"
        " from versionhistory"
    )
    vh, vi = k.fetchone()
    k.execute("insert into versionhistory (versionhistory_id) values (%s)", (vh,))
    data = datetime.datetime(2026, 1, 2, 3, 4, 5)
    for numer, uuid in enumerate((v1, v2, v3), start=1):
        k.execute(
            "insert into versionitem (versionitem_id, version_number, version_date,"
            " version_summary, versionhistory_id, item_id)"
            " values (%s, %s, %s, %s, %s, %s)",
            (vi + numer, numer, data, f"zmiana {numer}", vh, uuid),
        )
    return k, (v1, v2, v3), vi


def test_kolejnosc_i_biezaca(historia):
    k, (v1, v2, _v3), _ = historia
    wersje = wersje_rekordu(v1, k)
    # Jak VersionDAOImpl.findVersionsWithItems: numer malejąco.
    assert [w.numer for w in wersje] == [3, 2, 1]
    assert [w.biezaca for w in wersje] == [False, False, True]
    assert [w.w_archiwum for w in wersje] == [False, True, True]
    assert wersje[2].opis == "zmiana 1"
    # Wersja w przygotowaniu nie jest publiczna: bez adresu strony.
    assert wersje[0].sciezka is None
    assert wersje[1].sciezka.endswith(v2)


def test_najnowsza_wersja_to_pierwsza_z_historii(historia):
    """Najnowsza = najwyższy numer, także w przygotowaniu (getLatestVersion)."""
    from turbo.rekord import Rekord

    k, (_v1, v2, _v3), _ = historia
    rekord = Rekord(v2, StanRekordu.PUBLICZNY, None, True, None)
    rekord.wersje = wersje_rekordu(v2, k)
    assert rekord.numer_wersji == 2
    assert rekord.najnowsza_wersja.numer == 3


def test_adres_wersji_prowadzi_do_rekordu(historia):
    k, (_v1, v2, _v3), vi = historia
    uuid, stan, _typ, _url = wiersz(SQL_WERSJA, {"id": vi + 2}, k)
    assert (str(uuid), stan) == (v2, StanRekordu.PUBLICZNY)
    _, stan3, _, _ = wiersz(SQL_WERSJA, {"id": vi + 3}, k)
    assert stan3 == StanRekordu.BRAK  # w przygotowaniu: 404


def test_nowa_wersja_zmienia_odcisk_starej(kursor_wlasciciela):
    k = kursor_wlasciciela
    v1, v2 = _rekordy(k, 2)
    przed = wiersz(SQL_ODCISK, {"uuid": v1}, k)
    k.execute(
        "insert into versionhistory (versionhistory_id)"
        " select coalesce(max(versionhistory_id), 0) + 1 from versionhistory"
        " returning versionhistory_id"
    )
    (vh,) = k.fetchone()
    for numer, uuid in enumerate((v1, v2), start=1):
        k.execute(
            "insert into versionitem (versionitem_id, version_number,"
            " versionhistory_id, item_id)"
            " select coalesce(max(versionitem_id), 0) + 1, %s, %s, %s"
            " from versionitem",
            (numer, vh, uuid),
        )
    assert wiersz(SQL_ODCISK, {"uuid": v1}, k) != przed


def test_tylko_dla_administratora_bez_historii(historia):
    k, (v1, _, _), _ = historia
    with override_settings(DSPACE_WERSJE_TYLKO_ADMIN=True):
        assert wersje_rekordu(v1, k) == []


@pytest.fixture
def klient():
    with override_settings(
        ALLOWED_HOSTS=["testserver"],
        TURBO_STATYSTYKI=False,
        TURBO_CACHE=False,
        TURBO_PANEL_URL="https://panel.test",
    ):
        yield Client()


def test_adresy_wersji_jak_w_angularze(klient):
    assert klient.get("/items/version/999999999").status_code == 404
    assert klient.get("/items/version/abc").status_code == 404
    (uuid,) = wiersz("select uuid from item where in_archive limit 1")
    # Angular nie ma ścieżki /items/<id>/versions (historia jest na stronie).
    assert klient.get(f"/items/{uuid}/versions").status_code == 404
    with override_settings(DSPACE_WERSJE_TYLKO_ADMIN=True):
        odp = klient.get("/items/version/1")
    assert odp["Location"] == "https://panel.test/items/version/1"


def test_szablony_historii_wersji(historia):
    from django.template.loader import render_to_string

    from turbo.rekord import Rekord

    k, (_v1, v2, _v3), vi = historia
    rekord = Rekord(v2, StanRekordu.PUBLICZNY, None, True, None)
    rekord.wersje = wersje_rekordu(v2, k)
    tabela = render_to_string("turbo/_wersje.html", {"rekord": rekord})
    assert "You are viewing version 2 of this item." in tabela
    assert f'<a href="/items/version/{vi + 2}">2</a> *' in tabela
    assert '3 <span class="cichy">(in progress)</span>' in tabela
    uwaga = render_to_string("turbo/_wersja_uwaga.html", {"rekord": rekord})
    # Najnowsza (3) jest w przygotowaniu: komunikat bez linku.
    assert "This is not the latest version" in uwaga
    assert "<a " not in uwaga
