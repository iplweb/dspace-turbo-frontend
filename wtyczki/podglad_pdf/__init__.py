"""Podgląd PDF: pdf.js ładowany dopiero po kliknięciu „Podgląd”, tylko dla
plików, które anonim może pobrać. Włączenie: TURBO_WTYCZKI=podglad_pdf
(pdf.js: `make pdfjs`, docs/plugins.md)."""

SLOTY = {"rekord_boczny": "podglad_pdf/_podglad.html"}

USTAWIENIA = {
    # Większe pliki tylko do pobrania (MB; 0 = bez limitu).
    "TURBO_PODGLAD_PDF_MAKS_MB": 100,
}
