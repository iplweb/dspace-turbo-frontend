"""Publiczny adres Turbo (TURBO_PUBLIC_URL) zamiast nagłówka Host.

Adresy bezwzględne (link rel=canonical, og:url, mapa witryny, robots.txt,
JSON-LD wtyczek) Django buduje z Host i schematu żądania. Za proxy albo przez
tunel to bywa http://127.0.0.1:8100; z TURBO_PUBLIC_URL wszystkie są takie same
niezależnie od tego, którędy przyszło żądanie.
"""

from urllib.parse import urlsplit

from django.conf import settings


class AdresPublicznyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        adres = (
            urlsplit(settings.TURBO_PUBLIC_URL) if settings.TURBO_PUBLIC_URL else None
        )
        self.schemat = adres.scheme if adres else None
        self.host = adres.netloc if adres else None

    def __call__(self, request):
        if self.host:
            request.META["HTTP_HOST"] = self.host
            request.META.pop("HTTP_X_FORWARDED_HOST", None)
            request.META["wsgi.url_scheme"] = self.schemat
            request.META["SERVER_PORT"] = "443" if self.schemat == "https" else "80"
        return self.get_response(request)
