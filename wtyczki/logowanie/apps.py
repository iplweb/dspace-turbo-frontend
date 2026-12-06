import re

from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

# Ścieżka na domenie Turbo: przeglądarka musi wysłać hasło i dostać ciasteczko
# uwierzytelnienia na domenie REST, a czytać nagłówki odpowiedzi może tylko
# z tej samej domeny.
SCIEZKA_REST = re.compile(r"^/[A-Za-z0-9._~/-]*$")


class LogowanieConfig(AppConfig):
    name = "wtyczki.logowanie"
    label = "logowanie"
    verbose_name = "Logowanie do panelu z nagłówka"

    def ready(self):
        rest = settings.TURBO_LOGOWANIE_REST
        if not SCIEZKA_REST.match(rest) or rest.startswith("//") or rest.endswith("/"):
            raise ImproperlyConfigured(
                "logowanie: TURBO_LOGOWANIE_REST to ścieżka REST DSpace'a na "
                f"domenie Turbo, np. /server (jest {rest!r}); REST na innej "
                "domenie nie jest obsługiwany"
            )
