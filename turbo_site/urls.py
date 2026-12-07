import re

from django.conf import settings
from django.urls import path, re_path

from turbo import (
    branding,
    jezyk,
    obrazy,
    silnik,
    views,
    views_aktualnosci,
    views_info,
    views_kontenery,
    views_signposting,
    views_statystyki,
    views_szukaj,
    views_wyglad,
    wtyczki,
)

# Ścieżki Angulara, które Turbo odsyła do panelu (ta sama ścieżka i query).
# Pod communities/collections/statistics/info Turbo obsługuje strony
# publiczne; resztę tych ścieżek (edycja, formularze) łapią wzorce niżej.
DO_PANELU = (
    "login|logout|register|forgot|mydspace|submit|import-external|workspaceitems"
    "|workflowitems|admin|access-control|processes|profile|notifications"
    "|suggestions|subscriptions|auditlogs|health|edit-items|external-login"
    "|review-account|email-confirmation|request-a-copy|reload"
    "|communities|collections|community-list|info|statistics"
)

# Signposting pod adresem interfejsu (turbo/views_signposting.py).
SIGNPOSTING = re.escape(settings.DSPACE_SIGNPOSTING_PATH)
UUID = r"(?P<uuid>[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"


def _kontenery(rodzaj):
    """Strony zbioru albo kolekcji: zakładki jak w Angularze."""
    r = {"rodzaj": rodzaj}
    return [
        # create: formularz w panelu (UUID nigdy tak nie wygląda).
        path(f"{rodzaj}/create", views.do_panelu),
        path(f"{rodzaj}/<str:uuid>", views_kontenery.kontener, r),
        path(f"{rodzaj}/<str:uuid>/search", views_kontenery.kontener, r),
        path(
            f"{rodzaj}/<str:uuid>/subcoms-cols",
            views_kontenery.kontener,
            {**r, "sekcja": "subcoms-cols"},
        ),
        path(
            f"{rodzaj}/<str:uuid>/browse/<str:indeks>",
            views_kontenery.kontener,
            {**r, "sekcja": "browse"},
        ),
    ]


urlpatterns = [
    # Wtyczki: każda pod __turbo__/<nazwa>/ (turbo/wtyczki.py).
    *wtyczki.adresy(),
    path("", views.strona_glowna),
    path("home", views.glowna, name="home"),
    path("robots.txt", views.robots),
    path("__turbo__/zdrowie", views.zdrowie, name="zdrowie"),
    # Przepis klucza cache dla silnika przed Turbo (turbo/silnik.py, silnik-go/, silnik-rust/).
    path("__turbo__/silnik/przepis", silnik.widok_przepisu),
    path("__turbo__/jezyk", jezyk.ustaw_jezyk, name="jezyk"),
    path("__turbo__/tryb", views_wyglad.tryb, name="tryb"),
    path("__turbo__/odslona", views.odslona, name="odslona"),
    path(
        "__turbo__/branding/<str:nazwa>.<str:skrot>.<str:rozszerzenie>",
        branding.serwuj,
        name="branding",
    ),
    path(
        "__turbo__/obraz/<str:nazwa>.<str:skrot>.<int:szerokosc>.<str:format>",
        obrazy.serwuj,
        name="obraz",
    ),
    path("news", views_aktualnosci.lista, name="aktualnosci"),
    path("news/<slug:adres>", views_aktualnosci.wpis, name="aktualnosc"),
    path("__turbo__/zestaw", views_wyglad.zestaw, name="zestaw"),
    path("__turbo__/miniatura/<str:uuid>", views.miniatura, name="miniatura"),
    # Rekordy
    re_path(
        r"^items/(?P<identyfikator>[^/]+)\.(?P<rozszerzenie>[a-z0-9]{1,8})$",
        views.rekord_w_formacie,
    ),
    re_path(
        r"^entities/(?P<typ>[^/]+)/(?P<identyfikator>[^/]+)\.(?P<rozszerzenie>[a-z0-9]{1,8})$",
        views.rekord_w_formacie,
    ),
    path("items/<str:identyfikator>", views.strona_rekordu),
    path("items/<str:identyfikator>/full", views.strona_rekordu, {"pelny": True}),
    path("entities/<str:typ>/<str:identyfikator>", views.strona_rekordu),
    path(
        "entities/<str:typ>/<str:identyfikator>/full",
        views.strona_rekordu,
        {"pelny": True},
    ),
    # Wersje: /items/version/<id> przenosi na rekord; .../versions Angular nie zna.
    path("items/version/<str:id>", views.wersja),
    path("items/<str:identyfikator>/versions", views.nie_ma),
    re_path(r"^(items|entities)/.+$", views.do_panelu),
    # Wyszukiwarka i przeglądanie
    path("search", views_szukaj.szukaj),
    path("search/<str:configuration>", views_szukaj.szukaj),
    path("browse/<str:id>", views_szukaj.przegladaj),
    path("__turbo__/podpowiedzi", views_szukaj.podpowiedzi),
    path("__turbo__/faseta/<str:nazwa>", views_szukaj.podpowiedzi_fasety),
    re_path(r"^(search|browse)(/.*)?$", views.do_panelu),
    # Zbiory i kolekcje
    path("community-list", views_kontenery.lista_zbiorow),
    *_kontenery("communities"),
    *_kontenery("collections"),
    # Statystyki odsłon
    path("statistics", views_statystyki.statystyki_witryny),
    path("statistics/items/<str:identyfikator>", views_statystyki.statystyki_rekordu),
    path(
        "statistics/entities/<str:typ>/<str:identyfikator>",
        views_statystyki.statystyki_rekordu,
    ),
    path(
        "statistics/communities/<str:uuid>",
        views_statystyki.statystyki_kontenera,
        {"rodzaj": "communities"},
    ),
    path(
        "statistics/collections/<str:uuid>",
        views_statystyki.statystyki_kontenera,
        {"rodzaj": "collections"},
    ),
    # Informacje: wbudowane, strony z motywu, reszta (formularz uwag,
    # ustawienia dostępności) w panelu (docs/differences.md).
    path("info/privacy", views_info.prywatnosc),
    path("info/end-user-agreement", views_info.regulamin),
    path("info/<slug:nazwa>", views_info.strona),
    # Handle
    path("handle/<str:prefiks>/<str:sufiks>", views.handle),
    re_path(r"^handle/(?P<prefiks>[^/]+)/(?P<sufiks>[^/]+)/.*$", views.handle),
    # Pliki
    path("id/<str:typ>/<path:reszta>", views.po_identyfikatorze),
    path("bitstreams/<str:uuid>/download", views.pobierz_plik),
    re_path(r"^bitstreams/.+$", views.do_panelu),
    path(
        "bitstream/handle/<str:prefiks>/<str:sufiks>/<path:nazwa>",
        views.plik_stary_handle,
    ),
    path(
        "bitstream/<str:prefiks>/<str:sufiks>/<int:sekwencja>/<path:nazwa>",
        views.plik_stary_sekwencja,
    ),
    # Signposting: zestawy linków z bazy, reszta (describedby, pliki) z REST-u.
    re_path(rf"^{SIGNPOSTING}/links/{UUID}$", views_signposting.linki),
    re_path(rf"^{SIGNPOSTING}/linksets/{UUID}$", views_signposting.zestaw),
    re_path(rf"^{SIGNPOSTING}/linksets/{UUID}/json$", views_signposting.zestaw_json),
    re_path(rf"^{SIGNPOSTING}(?:/.*)?$", views_signposting.do_rest),
    re_path(rf"^({DO_PANELU})(/.*)?$", views.do_panelu),
]
