"""makemessages, który rozumie szablony Jinja2 (turbo/jinja2_env.py).

Zwykły makemessages czyta szablony jako szablony Django. Tu teksty z szablonów
wyciąga Jinja2 (``{{ _() }}``, ``pgettext``, ``{% trans %}``) i zapisuje je jako
wywołania gettext w pseudo-Pythonie dla xgettext, w tych samych wierszach co w
szablonie. Reszta (pliki .py, scalanie .po) bez zmian.
"""

from pathlib import Path

from django.conf import settings
from django.core.management.commands import makemessages
from django.test import override_settings

from turbo.jinja2_env import environment

_ENV = None


def _srodowisko():
    global _ENV
    if _ENV is None:
        _ENV = environment()
    return _ENV


def jako_python(zrodlo):
    """Wywołania gettext z szablonu Jinja2, każde w swoim wierszu."""
    wiersze = [""] * (zrodlo.count("\n") + 1)
    for numer, funkcja, wiadomosc in _srodowisko().extract_translations(zrodlo):
        argumenty = wiadomosc if isinstance(wiadomosc, tuple) else (wiadomosc,)
        tekst = ", ".join("None" if a is None else repr(a) for a in argumenty)
        wiersze[numer - 1] += f"{funkcja}({tekst}); "
    return "\n".join(wiersze)


class BuildFile(makemessages.BuildFile):
    def preprocess(self):
        if not self.is_templatized or self.domain != "django":
            return super().preprocess()
        with open(self.path, encoding="utf-8") as plik:
            zrodlo = plik.read()
        with open(self.work_path, "w", encoding="utf-8") as plik:
            plik.write(jako_python(zrodlo))


class Command(makemessages.Command):
    build_file_class = BuildFile

    def handle(self, *args, **options):
        # W katalogu wtyczki (make messages): tylko jej locale/, nie locale/ Turbo
        # (katalog Turbo zawiera wtyczki/, więc teksty trafiłyby tam).
        if Path.cwd().resolve() != Path(settings.BASE_DIR).resolve():
            with override_settings(LOCALE_PATHS=[]):
                return super().handle(*args, **options)
        return super().handle(*args, **options)
