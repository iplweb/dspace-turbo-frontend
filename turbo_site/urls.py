from django.urls import path, re_path

from turbo import views, views_szukaj

# Ścieżki Angulara, które Turbo odsyła do panelu (ta sama ścieżka i query).
# communities/collections/community-list/info: do czasu fazy 3.
DO_PANELU = (
    "login|logout|register|forgot|mydspace|submit|import-external|workspaceitems"
    "|workflowitems|admin|access-control|processes|profile|notifications"
    "|suggestions|subscriptions|auditlogs|health|edit-items|external-login"
    "|review-account|email-confirmation|request-a-copy|statistics|reload"
    "|communities|collections|community-list|info"
)

urlpatterns = [
    path("", views.strona_glowna),
    path("home", views.tymczasowa_glowna, name="home"),
    path("robots.txt", views.robots),
    path("__turbo__/zdrowie", views.zdrowie, name="zdrowie"),
    path("__turbo__/miniatura/<str:uuid>", views.miniatura, name="miniatura"),
    # Rekordy
    path("items/<str:identyfikator>", views.strona_rekordu),
    path("items/<str:identyfikator>/full", views.strona_rekordu, {"pelny": True}),
    path("entities/<str:typ>/<str:identyfikator>", views.strona_rekordu),
    path(
        "entities/<str:typ>/<str:identyfikator>/full",
        views.strona_rekordu,
        {"pelny": True},
    ),
    re_path(r"^(items|entities)/.+$", views.do_panelu),
    # Wyszukiwarka i przeglądanie
    path("search", views_szukaj.szukaj),
    path("search/<str:configuration>", views_szukaj.szukaj),
    path("browse/<str:id>", views_szukaj.przegladaj),
    path("__turbo__/podpowiedzi", views_szukaj.podpowiedzi),
    re_path(r"^(search|browse)(/.*)?$", views.do_panelu),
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
    re_path(rf"^({DO_PANELU})(/.*)?$", views.do_panelu),
]
