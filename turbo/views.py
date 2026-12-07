from pathlib import Path

from django.conf import settings
from django.core import signing
from django.db import connection
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponsePermanentRedirect,
    HttpResponseRedirect,
    JsonResponse,
)
from django.shortcuts import render
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_POST

from turbo import rest, signposting, spekulacje, wtyczki
from turbo.baza import id_pola, wiersz
from turbo.cache import cache_strony
from turbo.metadane import jezyk_dspace
from turbo.rekord import (
    DC_TITLE,
    jako_uuid,
    odcisk_rekordu,
    ostatnie_rekordy,
    sciezka_rekordu,
    uuid_rekordu,
    wczytaj_rekord,
)
from turbo.scholar import meta_tagi
from turbo.uklad import sekcje, typ_encji
from turbo.widocznosc import (
    StanPliku,
    StanRekordu,
    stan_rekordu_sql,
    widocznosc_pliku,
)


def zdrowie(request):
    """Sprawdzenie dla healthchecka: baza odpowiada i sesja jest tylko do odczytu."""
    with connection.cursor() as kursor:
        kursor.execute("show transaction_read_only")
        (tylko_odczyt,) = kursor.fetchone()
    return JsonResponse({"baza": "ok", "tylko_odczyt": tylko_odczyt == "on"})


def do_panelu(request, *args, **kwargs):
    """Wszystko, czego Turbo nie obsługuje: ta sama ścieżka w panelu (Angular)."""
    return HttpResponseRedirect(settings.TURBO_PANEL_URL + request.get_full_path())


def _tresc_rest(uuid):
    """Adres treści pliku w REST: DSpace sam liczy pobranie w statystykach."""
    return f"{settings.DSPACE_REST_PUBLIC_URL}/api/core/bitstreams/{uuid}/content"


# --- strona rekordu ----------------------------------------------------------


def _odcisk_strony_rekordu(request, identyfikator, typ=None, pelny=False):
    uuid = uuid_rekordu(identyfikator)
    return odcisk_rekordu(uuid) if uuid else None


@cache_strony(_odcisk_strony_rekordu, ttl=3600)
def _strona_rekordu(request, identyfikator, typ=None, pelny=False):
    uuid = uuid_rekordu(identyfikator)
    if not uuid:
        raise Http404
    rekord = wczytaj_rekord(uuid, jezyk=jezyk_dspace(request.LANGUAGE_CODE))
    if rekord is None or rekord.stan == StanRekordu.BRAK:
        raise Http404
    if rekord.stan == StanRekordu.ZASTRZEZONY:
        return do_panelu(request)
    if rekord.stan == StanRekordu.WYCOFANY:
        return render(request, "turbo/wycofany.html", {"rekord": rekord}, status=410)

    # Adres kanoniczny jak w Angularze: encja → /entities/<typ>/<id>,
    # custom URL zamiast UUID.
    kanoniczna = rekord.sciezka + ("/full" if pelny else "")
    if request.path != kanoniczna:
        cel = kanoniczna
        if request.GET:
            cel += "?" + request.GET.urlencode()
        return HttpResponsePermanentRedirect(cel)

    odpowiedz = render(
        request,
        "turbo/rekord_pelny.html" if pelny else "turbo/rekord.html",
        {
            "rekord": rekord,
            "meta_tagi": meta_tagi(
                rekord,
                request.build_absolute_uri(rekord.sciezka),
                lambda plik: request.build_absolute_uri(
                    f"/bitstreams/{plik.uuid}/download"
                ),
            ),
            "panel_url": settings.TURBO_PANEL_URL + rekord.sciezka,
            "sekcje": sekcje(rekord),
            "typ_rekordu": typ_encji(rekord.typ),
            "znacznik_odslony": spekulacje.znacznik_odslony(rekord.uuid),
        },
    )
    if link := signposting.naglowek_link(rekord.uuid):
        odpowiedz["Link"] = link
    odpowiedz.turbo_odslona = rekord.uuid
    return odpowiedz


def strona_rekordu(request, identyfikator, typ=None, pelny=False):
    formaty = wtyczki.formaty_rekordu()
    if formaty and not pelny:
        # Accept: text/markdown (agent AI) → format wtyczki zamiast HTML.
        typy = {t: widok for t, widok in formaty.values()}
        wybrany = request.get_preferred_type(["text/html", *typy])
        if wybrany in typy:
            odpowiedz = typy[wybrany](request, identyfikator)
            patch_vary_headers(odpowiedz, ["Accept"])
            return odpowiedz
    odpowiedz = _strona_rekordu(request, identyfikator, typ=typ, pelny=pelny)
    if formaty:
        patch_vary_headers(odpowiedz, ["Accept"])
    # Odsłona także przy trafieniu w cache (cel zapisany przy stronie, turbo/cache.py).
    cel = getattr(odpowiedz, "turbo_odslona", None)
    if (
        cel
        and odpowiedz.status_code in (200, 304)
        and request.method == "GET"
        # Z wyprzedzeniem (Speculation Rules): liczy skrypt po wejściu czytelnika.
        and not spekulacje.z_wyprzedzeniem(request)
    ):
        rest.zarejestruj_odslone(request, cel)
    return odpowiedz


def rekord_w_formacie(request, identyfikator, rozszerzenie, typ=None):
    """/items/<id>.<rozszerzenie>: format z FORMATY_REKORDU wtyczki; bez takiego
    formatu to zwykła strona rekordu (custom URL może mieć kropkę)."""
    if (format := wtyczki.formaty_rekordu().get(rozszerzenie)) is None:
        return strona_rekordu(request, f"{identyfikator}.{rozszerzenie}", typ=typ)
    return format[1](request, identyfikator)


# --- wersje ------------------------------------------------------------------

SQL_WERSJA = f"""
    select i.uuid, {stan_rekordu_sql("i")},
           (select v.text_value from metadatavalue v
             where v.dspace_object_id = i.uuid
               and v.metadata_field_id = {id_pola("'dspace.entity.type'")}
             order by v.place limit 1),
           (select v.text_value from metadatavalue v
             where v.dspace_object_id = i.uuid
               and v.metadata_field_id = {id_pola("'dspace.customurl'")}
             order by v.place limit 1)
      from versionitem w join item i on i.uuid = w.item_id
     where w.versionitem_id = %(id)s
"""


def wersja(request, id):
    """/items/version/<id>: Angular (VersionPageComponent) przenosi na rekord."""
    if settings.DSPACE_WERSJE_TYLKO_ADMIN:
        return do_panelu(request)
    w = wiersz(SQL_WERSJA, {"id": int(id)}) if id.isdigit() else None
    if not w:
        raise Http404
    uuid, stan, typ, custom_url = w
    if stan == StanRekordu.BRAK:
        raise Http404
    if stan != StanRekordu.PUBLICZNY:
        return do_panelu(request)
    return HttpResponseRedirect(sciezka_rekordu(str(uuid), typ, custom_url))


def nie_ma(request, *args, **kwargs):
    """Adres, którego Angular nie zna (np. /items/<id>/versions): 404."""
    raise Http404


# --- handle ------------------------------------------------------------------

# resource_type_id z org.dspace.core.Constants
TYPY_HANDLE = {2: "items", 3: "collections", 4: "communities"}

SQL_HANDLE = f"""
    select h.resource_type_id, h.resource_id,
           (select v.text_value from metadatavalue v
             where v.dspace_object_id = h.resource_id
               and v.metadata_field_id = {id_pola("'dspace.entity.type'")}
             order by v.place limit 1),
           (select v.text_value from metadatavalue v
             where v.dspace_object_id = h.resource_id
               and v.metadata_field_id = {id_pola("'dspace.customurl'")}
             order by v.place limit 1)
      from handle h where h.handle = %(handle)s
"""


SQL_UUID = SQL_HANDLE.replace(
    "select h.resource_type_id, h.resource_id,",
    """select case when exists (select 1 from item where uuid = %(uuid)s) then 2
                when exists (select 1 from collection where uuid = %(uuid)s) then 3
                when exists (select 1 from community where uuid = %(uuid)s) then 4
           end, h.resource_id,""",
).replace(
    "from handle h where h.handle = %(handle)s",
    "from (select %(uuid)s::uuid as resource_id) h",
)


def handle(request, prefiks, sufiks):
    return _do_obiektu(wiersz(SQL_HANDLE, {"handle": f"{prefiks}/{sufiks}"}))


def po_identyfikatorze(request, typ, reszta):
    """/id/handle/<handle>, /id/uuid/<uuid>, /id/<prefiks>/<numer> jak lookup-guard
    w Angularze (nieznany typ = stary adres handle)."""
    if typ == "uuid":
        uuid = jako_uuid(reszta)
        if not uuid:
            raise Http404
        return _do_obiektu(wiersz(SQL_UUID, {"uuid": uuid}))
    if typ == "handle":
        typ, _, reszta = reszta.removeprefix("hdl:").partition("/")
    if not reszta or "/" in reszta:
        raise Http404
    return handle(request, typ, reszta)


def _do_obiektu(w):
    if not w or w[1] is None or w[0] not in TYPY_HANDLE:
        raise Http404
    typ_zasobu, uuid, encja, custom_url = w
    if TYPY_HANDLE[typ_zasobu] == "items":
        cel = sciezka_rekordu(str(uuid), encja, custom_url)
    else:
        cel = f"/{TYPY_HANDLE[typ_zasobu]}/{uuid}"
    return HttpResponsePermanentRedirect(cel)


# --- pliki -------------------------------------------------------------------


def pobierz_plik(request, uuid):
    uuid = jako_uuid(uuid)
    if not uuid:
        raise Http404
    stan = widocznosc_pliku(uuid).stan
    if stan == StanPliku.BRAK:
        raise Http404
    if stan != StanPliku.PUBLICZNY:
        # Embargo, zastrzeżony: logowanie i request-a-copy są w panelu.
        return do_panelu(request)
    return HttpResponseRedirect(_tresc_rest(uuid))


SQL_PLIK_PO_HANDLE = f"""
    select b.uuid from handle h
      join item2bundle ib on ib.item_id = h.resource_id
      join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
      join bitstream b on b.uuid = bb.bitstream_id
      left join metadatavalue n on n.dspace_object_id = b.uuid
           and n.metadata_field_id = {DC_TITLE}
     where h.handle = %(handle)s and not b.deleted
       and (b.sequence_id = %(seq)s or (%(seq)s is null and n.text_value = %(nazwa)s))
     order by b.sequence_id
     limit 1
"""


def _plik_po_handle(handle, sekwencja=None, nazwa=None):
    w = wiersz(SQL_PLIK_PO_HANDLE, {"handle": handle, "seq": sekwencja, "nazwa": nazwa})
    return str(w[0]) if w else None


def plik_stary_handle(request, prefiks, sufiks, nazwa):
    """/bitstream/handle/<p>/<s>/<nazwa>?sequence=N (adresy z DSpace 6)."""
    sekwencja = request.GET.get("sequence", "")
    uuid = _plik_po_handle(
        f"{prefiks}/{sufiks}",
        sekwencja=int(sekwencja) if sekwencja.isdigit() else None,
        nazwa=nazwa,
    )
    if not uuid:
        raise Http404
    return HttpResponsePermanentRedirect(f"/bitstreams/{uuid}/download")


def plik_stary_sekwencja(request, prefiks, sufiks, sekwencja, nazwa):
    """/bitstream/<p>/<s>/<sekwencja>/<nazwa>."""
    uuid = _plik_po_handle(f"{prefiks}/{sufiks}", sekwencja=sekwencja)
    if not uuid:
        raise Http404
    return HttpResponsePermanentRedirect(f"/bitstreams/{uuid}/download")


SQL_PLIK_W_ASSETSTORE = """
    select b.internal_id, b.store_number, f.mimetype from bitstream b
      left join bitstreamformatregistry f
             on f.bitstream_format_id = b.bitstream_format_id
     where b.uuid = %(uuid)s
"""


def miniatura(request, uuid):
    """Miniatura z assetstore (bez statystyk), a gdy go nie ma — przez REST."""
    uuid = jako_uuid(uuid)
    if not uuid or widocznosc_pliku(uuid).stan != StanPliku.PUBLICZNY:
        raise Http404
    if katalog := settings.DSPACE_ASSETSTORE_DIR:
        internal_id, magazyn, mime = wiersz(SQL_PLIK_W_ASSETSTORE, {"uuid": uuid})
        # DSBitStoreService: trzy poziomy katalogów po dwa znaki internal_id.
        czesci = (internal_id[0:2], internal_id[2:4], internal_id[4:6], internal_id)
        sciezka = Path(katalog, *czesci)
        if magazyn == 0 and sciezka.is_file():
            odpowiedz = FileResponse(
                sciezka.open("rb"), content_type=mime or "image/jpeg"
            )
            odpowiedz["Cache-Control"] = "public, max-age=86400"
            return odpowiedz
    return HttpResponseRedirect(_tresc_rest(uuid))


def robots(request):
    tresc = "\n".join(
        [
            "User-agent: *",
            "Disallow: /search",
            "Disallow: /browse",
            "Disallow: /__turbo__/",
            f"Sitemap: {request.build_absolute_uri('/sitemap_index.xml')}",
            "",
        ]
    )
    return HttpResponse(tresc, content_type="text/plain")


def strona_glowna(request):
    # 301 jak w specyfikacji (rozdz. 4) i w Angularze.
    return HttpResponsePermanentRedirect("/home")


def _odcisk_glownej(request, *args, **kwargs):
    """Nowy rekord (generacja) albo zmiana Site (teksty, aktualności, motyw)."""
    from turbo.views_info import _odcisk
    from turbo.views_szukaj import generacja

    return f"{generacja()}|{_odcisk(request)}"


@cache_strony(_odcisk_glownej, ttl=300, max_age=60)
def glowna(request):
    """Strona główna: sekcje w kolejności i stylach z ustawień wyglądu (home)."""
    from turbo import aktualnosci, branding, kontenery, obrazy
    from turbo.views_aktualnosci import wpisy
    from turbo.views_info import tekst_site
    from turbo.views_szukaj import _liczba, _paginacja
    from turbo.wyglad import wyglad_dla

    _, motyw, _ = wyglad_dla(request)
    home = motyw["home"]
    jezyk = request.LANGUAGE_CODE
    sekcje = [
        s for s in home["order"] if not (s == "banner" and home["banner"] == "none")
    ]
    kontekst = {"sekcje": sekcje, "home": home}
    if "header" in sekcje:
        kontekst["naglowek_strony"] = tekst_site("dspace.cms.home-header", jezyk)
    if "banner" in sekcje:
        kontekst["tekst_banera"] = tekst_site("dspace.cms.home-news", jezyk)
        if home["banner"] != "plain" and (baner := branding.baner()):
            kontekst["baner"] = baner
            kontekst["baner_warianty"] = obrazy.warianty(baner)
            kontekst["podpis_banera"] = branding.podpis_banera()
    if "news" in sekcje and settings.TURBO_HOME_NEWS > 0:
        kontekst["aktualnosci"] = wpisy(
            aktualnosci.widoczne(jezyk)[: settings.TURBO_HOME_NEWS], jezyk
        )
    if "communities" in sekcje:
        # Jak ds-top-level-community-list: po 5 na stronę, ?tl.page=N.
        zbiory = kontenery.zbiory_glowne()
        na_stronie = settings.TURBO_HOME_COMMUNITIES
        ostatnia = max(1, (len(zbiory) + na_stronie - 1) // na_stronie)
        strona = min(_liczba(request.GET, "tl.page", 1), ostatnia)
        kontekst["zbiory"] = zbiory[(strona - 1) * na_stronie : strona * na_stronie]
        kontekst["paginacja"] = _paginacja(
            request, "tl", strona, na_stronie, len(zbiory)
        )
    if "recent" in sekcje and settings.TURBO_HOME_RECENT > 0:
        kontekst["rekordy"] = ostatnie_rekordy(
            jezyk_dspace(jezyk), limit=settings.TURBO_HOME_RECENT
        )
    return render(request, "turbo/home.html", kontekst)


@require_POST
def odslona(request):
    """Odsłona strony wyrenderowanej z wyprzedzeniem, wysłana po wejściu czytelnika."""
    try:
        cel, typ = spekulacje.odczytaj_znacznik(request.POST.get("z", ""))
    except signing.BadSignature, ValueError:
        return HttpResponseBadRequest()
    rest.zarejestruj_odslone(request, cel, typ=typ, referer=request.POST.get("r", ""))
    return HttpResponse(status=204)
