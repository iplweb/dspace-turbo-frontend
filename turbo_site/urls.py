from django.urls import path, re_path

from turbo import views

# Ścieżki Angulara, które Turbo odsyła do panelu (ta sama ścieżka i query).
# communities/collections/search/browse/community-list/info: do czasu faz 2–3.
DO_PANELU = (
    "login|logout|register|forgot|mydspace|submit|import-external|workspaceitems"
    "|workflowitems|admin|access-control|processes|profile|notifications"
    "|suggestions|subscriptions|auditlogs|health|edit-items|external-login"
    "|review-account|email-confirmation|request-a-copy|statistics|reload"
    "|communities|collections|search|browse|community-list|info"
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
    # Handle
    path("handle/<str:prefiks>/<str:sufiks>", views.handle),
    re_path(r"^handle/(?P<prefiks>[^/]+)/(?P<sufiks>[^/]+)/.*$", views.handle),
    # Pliki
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
