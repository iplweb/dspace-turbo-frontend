from django.apps import AppConfig


class CytowaniaConfig(AppConfig):
    name = "wtyczki.cytowania"
    label = "cytowania"
    verbose_name = "Eksport cytowań"

    def ready(self):
        # Zły TURBO_CYTOWANIA_STYLE: błąd przy starcie, nie przy pierwszym kliknięciu.
        from . import formaty

        formaty.style()
