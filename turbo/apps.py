from pathlib import Path

from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class TurboConfig(AppConfig):
    name = "turbo"
    verbose_name = "DSpace Turbo"

    def ready(self):
        if settings.TURBO_MOTYW and not settings.TURBO_MOTYW.is_dir():
            raise ImproperlyConfigured(
                f"TURBO_MOTYW: nie ma katalogu {settings.TURBO_MOTYW} "
                "(ścieżka względna liczy się od katalogu Turbo)"
            )
        # Brak pliku wyglądu dawał po cichu wygląd DSpace'a (z przełącznikiem
        # trybu): lepiej błąd przy starcie.
        if (
            settings.TURBO_APPEARANCE == "file"
            and not Path(settings.TURBO_APPEARANCE_FILE).is_file()
        ):
            raise ImproperlyConfigured(
                f"TURBO_APPEARANCE=file, ale nie ma pliku {settings.TURBO_APPEARANCE_FILE} "
                "(TURBO_APPEARANCE_FILE; ścieżka względna liczy się od katalogu Turbo)"
            )
