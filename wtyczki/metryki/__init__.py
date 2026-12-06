"""Metryki: odznaki Dimensions, Altmetric i PlumX po DOI na stronie rekordu.

Każdy dostawca włączany osobno, wszystkie domyślnie wyłączone. Skrypty
dostawców ładowane dopiero, gdy blok jest blisko widoku, i (z wtyczką
zgoda_cookies) dopiero po zgodzie. Warunki dostawców: docs/plugins.md.
"""

SLOTY = {"rekord_boczny": "metryki/_odznaki.html"}

USTAWIENIA = {
    "TURBO_METRYKI_DIMENSIONS": False,
    "TURBO_METRYKI_ALTMETRIC": False,
    "TURBO_METRYKI_PLUMX": False,
    # 1 = bez pytania o zgodę (wtedy zgoda_cookies nie jest wymagana).
    "TURBO_METRYKI_BEZ_ZGODY": False,
}
