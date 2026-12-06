from pathlib import Path

from django.apps import AppConfig
from django.core.exceptions import ImproperlyConfigured

PDFJS = Path(__file__).parent / "static" / "podglad_pdf" / "pdfjs"


class PodgladPdfConfig(AppConfig):
    name = "wtyczki.podglad_pdf"
    label = "podglad_pdf"
    verbose_name = "Podgląd PDF"

    def ready(self):
        if not (PDFJS / "pdf.min.mjs").is_file():
            raise ImproperlyConfigured(
                f"podglad_pdf: nie ma pdf.js w {PDFJS}; uruchom `make pdfjs` "
                "(uv run python wtyczki/podglad_pdf/pobierz.py)"
            )
