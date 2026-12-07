import re

from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class AnalitykaConfig(AppConfig):
    name = "wtyczki.analityka"
    label = "analityka"
    verbose_name = "Analityka"

    def ready(self):
        s = settings
        wlaczone = {w.nazwa for w in s.TURBO_WTYCZKI}
        if not s.TURBO_ANALITYKA_BEZ_ZGODY and "zgoda_cookies" not in wlaczone:
            raise ImproperlyConfigured(
                "analityka: włącz też wtyczkę zgoda_cookies (TURBO_WTYCZKI="
                "zgoda_cookies,analityka) albo ustaw TURBO_ANALITYKA_BEZ_ZGODY=1"
            )
        if not (
            s.TURBO_ANALITYKA_MATOMO_URL
            or s.TURBO_ANALITYKA_GA4_ID
            or s.TURBO_ANALITYKA_PLAUSIBLE_DOMENA
        ):
            raise ImproperlyConfigured(
                "analityka: ustaw TURBO_ANALITYKA_MATOMO_URL (+ _SITE_ID), "
                "TURBO_ANALITYKA_GA4_ID albo TURBO_ANALITYKA_PLAUSIBLE_DOMENA"
            )
        if s.TURBO_ANALITYKA_MATOMO_URL and not (
            s.TURBO_ANALITYKA_MATOMO_URL.startswith("https://")
            and s.TURBO_ANALITYKA_MATOMO_URL.endswith("/")
            and s.TURBO_ANALITYKA_MATOMO_SITE_ID.isdigit()
        ):
            raise ImproperlyConfigured(
                "analityka: TURBO_ANALITYKA_MATOMO_URL to https://...com/ "
                "(z końcowym /), TURBO_ANALITYKA_MATOMO_SITE_ID liczba"
            )
        if s.TURBO_ANALITYKA_GA4_ID and not re.fullmatch(
            r"G-[A-Z0-9]+", s.TURBO_ANALITYKA_GA4_ID
        ):
            raise ImproperlyConfigured("analityka: TURBO_ANALITYKA_GA4_ID to G-XXXXXXX")
