"""Środowisko Jinja2 dla szablonów Turbo (turbo/templates, motyw, wtyczki).

Szablony są w Jinja2: renderują się ok. 2 razy szybciej niż w języku szablonów
Django (docs/themes.md). Tłumaczenia idą przez gettext Django (te same katalogi
w locale/ i w wtyczkach), więc ``{{ _("Text") }}``, ``{{ pgettext("ctx",
"Text") }}`` i ``{% trans %}…{% endtrans %}`` dają te same msgid co dawniej
``{% translate %}`` i ``{% blocktranslate %}``.
"""

import html
import importlib

import jinja2
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.template import TemplateSyntaxError, defaultfilters
from django.template.backends import jinja2 as django_jinja2
from django.templatetags.static import static
from django.urls import reverse
from django.utils import translation
from django.utils.html import json_script
from django.utils.timezone import template_localtime
from jinja2 import nodes
from jinja2.ext import Extension, InternationalizationExtension
from markupsafe import Markup, escape

from turbo import filtry


def date(wartosc, format=None):
    """Filtr ``date`` Django; czas w strefie TIME_ZONE, jak w szablonach Django
    (tam silnik przelicza datę przed filtrem z ``expects_localtime``)."""
    return defaultfilters.date(template_localtime(wartosc), format)


def url(nazwa, *args, **kwargs):
    """Adres widoku po nazwie: ``{{ url("cytowania", rekord.uuid) }}``."""
    return reverse(nazwa, args=args or None, kwargs=kwargs or None)


FILTRY = {
    # Filtry Django, których używają szablony (te same wyniki co dawniej).
    "date": date,
    "filesizeformat": defaultfilters.filesizeformat,
    "truncatewords": defaultfilters.truncatewords,
    "truncatechars": defaultfilters.truncatechars,
    "yesno": defaultfilters.yesno,
    "escapejs": defaultfilters.escapejs_filter,
    "urlencode": defaultfilters.urlencode,
    "json_script": json_script,
    # Filtry Turbo (etykiety jak w Angularze, obrazy).
    **{
        nazwa: getattr(filtry, nazwa)
        for nazwa in (
            "etykieta_fasety",
            "etykieta_filtra",
            "wartosc_fasety",
            "etykieta_sortowania",
            "etykieta_indeksu",
            "typ",
            "klucz",
            "plakietka_typu",
            "czesc_nazwy",
            "srcset",
            "domyslny_wariant",
            "rozmiary_banera",
            "srcset_x",
            "pierwszy_zapasowy",
        )
    },
}

FUNKCJE = {
    "static": static,
    "url": url,
    "get_language": translation.get_language,
    **{
        nazwa: getattr(filtry, nazwa)
        for nazwa in (
            "tekst_angulara",
            "ustawienie",
            "ikona",
            "dopisek",
            "dopisek_pola",
            "dopisek_powiazanego",
        )
    },
}


class Brak(jinja2.ChainableUndefined):
    """Brakująca zmienna jak w szablonach Django: pusty tekst, fałsz w porównaniu.

    Także ``brak.x.y`` to pusty tekst, a ``{% if brak > 1 %}`` jest fałszem,
    zamiast błędu.
    """

    __slots__ = ()

    def _falsz(self, *args, **kwargs):
        return False

    __lt__ = __le__ = __gt__ = __ge__ = _falsz


class Sloty(Extension):
    """``{% slot "nazwa" %}`` i ``{% slot "nazwa" "klasa" %}``: szablony wtyczek
    w miejscu ``nazwa`` (turbo/wtyczki.py), z kontekstem strony w tym miejscu
    (jak ``{% include %}``). Z ``klasa``: niepusty slot w ``<div class="klasa">``.
    Bez wtyczek nic nie wypisuje."""

    tags = frozenset({"slot"})

    def parse(self, parser):
        from turbo.wtyczki import SLOTY

        lineno = next(parser.stream).lineno
        # Same napisy, jak w Django: {% slot "nazwa" "klasa" %} (parse_expression
        # skleiłby dwa sąsiednie napisy w jeden).
        nazwa = parser.stream.expect("string").value
        klasa = None
        if parser.stream.current.type == "string":
            klasa = next(parser.stream).value
        if nazwa not in SLOTY:
            parser.fail(f"nieznany slot wtyczek: {nazwa}", lineno)
        petla = nodes.For(
            nodes.Name("slot_szablon_", "store"),
            self.call_method("_szablony", [nodes.Const(nazwa)]),
            [nodes.Include(nodes.Name("slot_szablon_", "load"), True, False)],
            [],
            None,
            False,
        )
        if klasa is None:
            return petla.set_lineno(lineno)
        html = nodes.Name("slot_html_", "load")
        return [
            nodes.AssignBlock(nodes.Name("slot_html_", "store"), None, [petla]),
            nodes.If(
                html,
                [
                    nodes.Output(
                        [
                            nodes.TemplateData(f'<div class="{escape(klasa)}">'),
                            html,
                            nodes.TemplateData("</div>"),
                        ]
                    )
                ],
                [],
                [],
            ),
        ]

    @staticmethod
    def _szablony(nazwa):
        from turbo.wtyczki import szablony_slotu

        return szablony_slotu(nazwa)


class Html(Markup):
    """Bezpieczny HTML, który wstawiane wartości escape'uje jak Django
    (``&quot;``, ``&#x27;``; MarkupSafe pisze ``&#34;``, ``&#39;``)."""

    __slots__ = ()

    @classmethod
    def escape(cls, s):
        if hasattr(s, "__html__"):
            return cls(s.__html__())
        return cls(html.escape(str(s)))


def wypisz(wartosc):
    """``finalize`` środowiska: ``{{ x }}`` escape'owane jak w Django, bajt
    w bajt. Bezpieczny HTML (``|safe``, Markup, SafeString) bez zmian.

    ``html.escape`` to dokładnie ``django.utils.html.escape`` (bez jego
    otoczki: ta funkcja działa przy każdym ``{{ }}``)."""
    typ = type(wartosc)
    if typ is str:
        return Markup(html.escape(wartosc))
    if typ is int or hasattr(wartosc, "__html__"):
        return wartosc
    return Markup(html.escape(str(wartosc)))


class Tlumaczenia(InternationalizationExtension):
    """``jinja2.ext.i18n``, ale zmienne w ``{% trans %}`` escape'owane jak
    w ``{% blocktranslate %}`` Django (``wypisz``), bajt w bajt."""

    def _make_node(self, singular, plural, context, variables, *reszta):
        variables = {
            nazwa: self.call_method("_wypisz", [wartosc])
            for nazwa, wartosc in variables.items()
        }
        return super()._make_node(singular, plural, context, variables, *reszta)

    @staticmethod
    def _wypisz(wartosc):
        return wypisz(wartosc)


def _bezpieczny(funkcja):
    """Tłumaczenie jako bezpieczny HTML, jak ``{% translate "…" %}`` w Django;
    zmienne w ``{% trans %}`` escape'owane jak w ``{% blocktranslate %}``."""

    def tlumacz(*argumenty):
        return Html(funkcja(*argumenty))

    return tlumacz


def _dodaj(slownik, nowe, wtyczka, rodzaj):
    for nazwa, funkcja in nowe.items():
        if nazwa in slownik:
            raise ImproperlyConfigured(
                f"TURBO_WTYCZKI: wtyczka „{wtyczka}”: {rodzaj} „{nazwa}” już istnieje"
            )
        slownik[nazwa] = funkcja


def environment(**opcje):
    # Django ustawia już autoescape i auto_reload (= DEBUG: w produkcji
    # szablony wczytane raz, restart po zmianie motywu, jak dotąd).
    opcje["undefined"] = Brak
    # Django zostawia końcowy znak nowej linii pliku; ta sama treść stron.
    opcje["keep_trailing_newline"] = True
    # Te same encje co w Django (&quot; &#x27;), nie &#34; &#39; z MarkupSafe.
    opcje["finalize"] = wypisz
    # Szablony wtyczek (templates/ każdej) po szablonach Turbo i motywu.
    katalogi = list(getattr(opcje.get("loader"), "searchpath", [])) + [
        str(w.katalog / "templates") for w in settings.TURBO_WTYCZKI
    ]
    opcje["loader"] = jinja2.FileSystemLoader(katalogi)
    opcje.setdefault("extensions", []).extend([Tlumaczenia, Sloty])
    env = jinja2.Environment(**opcje)
    env.filters.update(FILTRY)
    env.globals.update(FUNKCJE)
    # Funkcje i filtry wtyczek z ich szablony.py (FUNKCJE, FILTRY).
    for w in settings.TURBO_WTYCZKI:
        if (w.katalog / "szablony.py").is_file():
            modul = importlib.import_module(f"{w.modul}.szablony")
            _dodaj(env.globals, getattr(modul, "FUNKCJE", {}), w.nazwa, "funkcja")
            _dodaj(env.filters, getattr(modul, "FILTRY", {}), w.nazwa, "filtr")
    # Tekst tłumaczenia jest bezpieczny (jak literał w {% translate %} Django),
    # a zmienne wstawione w {% trans %} są escape'owane (jak w
    # {% blocktranslate %}). Stary styl gettext Jinja2: ``%`` tylko w blokach
    # ze zmiennymi, te same msgid co w Django.
    env.install_gettext_callables(
        gettext=_bezpieczny(translation.gettext),
        ngettext=_bezpieczny(translation.ngettext),
        pgettext=_bezpieczny(translation.pgettext),
        npgettext=_bezpieczny(translation.npgettext),
        newstyle=False,
    )
    return env


class Jinja2(django_jinja2.Jinja2):
    """Backend Jinja2 Django z kolejnością kontekstu jak w RequestContext.

    Różnice wobec ``django.template.backends.jinja2.Jinja2``: kontekst widoku
    ma pierwszeństwo przed procesorami kontekstu (tak było w szablonach Django)
    i nie ma ``csrf_input``/``csrf_token`` (Turbo nie ma formularzy z CSRF).
    """

    def from_string(self, template_code):
        return Szablon(self.env.from_string(template_code), self)

    def get_template(self, template_name):
        szablon = super().get_template(template_name)
        return Szablon(szablon.template, self)


class Szablon(django_jinja2.Template):
    def render(self, context=None, request=None):
        if request is None:
            kontekst = dict(context or {})
        else:
            kontekst = {"request": request}
            for procesor in self.backend.template_context_processors:
                kontekst.update(procesor(request))
            if context:
                kontekst.update(context)
        try:
            return self.template.render(kontekst)
        except jinja2.TemplateSyntaxError as blad:
            nowy = TemplateSyntaxError(blad.args)
            nowy.template_debug = django_jinja2.get_exception_info(blad)
            raise nowy from blad
