from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class KanalyConfig(AppConfig):
    name = "wtyczki.kanaly"
    label = "kanaly"
    verbose_name = "Kanały i eksport wyników"

    def ready(self):
        if not 1 <= settings.TURBO_KANALY_LICZBA <= 100:
            raise ImproperlyConfigured("kanaly: TURBO_KANALY_LICZBA od 1 do 100")
        if not 1 <= settings.TURBO_KANALY_EKSPORT_MAKS <= 5000:
            raise ImproperlyConfigured("kanaly: TURBO_KANALY_EKSPORT_MAKS od 1 do 5000")
