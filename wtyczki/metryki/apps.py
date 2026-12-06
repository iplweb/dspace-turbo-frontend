from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class MetrykiConfig(AppConfig):
    name = "wtyczki.metryki"
    label = "metryki"
    verbose_name = "Metryki (Dimensions, Altmetric, PlumX)"

    def ready(self):
        s = settings
        if not (
            s.TURBO_METRYKI_DIMENSIONS
            or s.TURBO_METRYKI_ALTMETRIC
            or s.TURBO_METRYKI_PLUMX
        ):
            raise ImproperlyConfigured(
                "metryki: włącz co najmniej jednego dostawcę: "
                "TURBO_METRYKI_DIMENSIONS=1, TURBO_METRYKI_ALTMETRIC=1 "
                "albo TURBO_METRYKI_PLUMX=1"
            )
        wlaczone = {w.nazwa for w in s.TURBO_WTYCZKI}
        if not s.TURBO_METRYKI_BEZ_ZGODY and "zgoda_cookies" not in wlaczone:
            raise ImproperlyConfigured(
                "metryki: skrypty dostawców pochodzą z ich serwerów; włącz też "
                "wtyczkę zgoda_cookies albo ustaw TURBO_METRYKI_BEZ_ZGODY=1"
            )
