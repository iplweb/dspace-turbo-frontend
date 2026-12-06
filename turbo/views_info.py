"""Strony /info/* — tekst jak w Angularze.

Strona z motywu: szablon ``turbo/info/strony/<nazwa>.html`` (rozszerza
``turbo/info.html``) obsługuje ``/info/<nazwa>``. Tak motyw dodaje strony,
które fork Angulara ma w swoim motywie (np. polityka cookies), i podmienia
treść wbudowanych — jak szablon motywu Angulara, wygrywa z metadanymi Site.

Bez strony z motywu: regulamin z metadanych ``dc.rights`` obiektu Site
w języku czytelnika, potem ``en`` (``EndUserAgreementContentComponent``),
a bez nich tekst domyślny dspace-angulara; polityka prywatności
z ``dspace.cms.privacy-statement`` (edytor treści stosu dspace-iplweb), a bez
niej tekst domyślny (``turbo/info/*_domysln*.html``). Pozostałe /info/*
(formularz uwag, ustawienia dostępności) zostają w panelu.
Różnice względem Angulara: docs/differences.md.
"""

from django.shortcuts import render
from django.template import TemplateDoesNotExist
from django.template.loader import get_template
from django.utils.html import linebreaks
from django.utils.translation import gettext_lazy as _

from turbo.baza import id_pola, wiersz, wiersze
from turbo.cache import cache_strony
from turbo.kontenery import bezpieczny_html
from turbo.views import do_panelu

SQL_TEKST_SITE = """
    select v.text_lang, v.text_value from metadatavalue v
     where v.dspace_object_id = (select uuid from site limit 1)
       and v.metadata_field_id = {pole}
       and coalesce(v.text_value, '') <> ''
     order by v.place
"""


def tekst_site(pole, jezyk):
    """Wartość pola Site w języku czytelnika, potem angielska; HTML oczyszczony."""
    wartosci = dict(reversed(wiersze(SQL_TEKST_SITE.format(pole=id_pola(f"'{pole}'")))))
    for kod in (jezyk, (jezyk or "").split("-")[0], "en"):
        if tekst := wartosci.get(kod):
            # Wartość z edytora treści to HTML; zwykły tekst (DSpace bez
            # edytora, markdown w Angularze) pokazujemy jako akapity.
            return bezpieczny_html(tekst if "<" in tekst else linebreaks(tekst))
    return ""


SQL_ODCISK = """
    select coalesce(max(v.metadata_value_id), 0) || ':' || count(*)
      from metadatavalue v where v.dspace_object_id = (select uuid from site limit 1)
"""


def _odcisk(request, *args, **kwargs):
    """Zmiana metadanych Site (edytor treści) = nowa strona."""
    return wiersz(SQL_ODCISK)[0]


def strona_motywu(nazwa):
    """Szablon strony /info/<nazwa> z motywu albo None."""
    try:
        return get_template(f"turbo/info/strony/{nazwa}.html")
    except TemplateDoesNotExist:
        return None


@cache_strony(_odcisk, ttl=3600, max_age=300)
def strona(request, nazwa):
    """/info/<nazwa> z motywu; bez szablonu ta sama ścieżka w panelu."""
    if (szablon := strona_motywu(nazwa)) is None:
        return do_panelu(request)
    return render(request, szablon.template.name)


@cache_strony(_odcisk, ttl=3600, max_age=300)
def prywatnosc(request):
    if strona_motywu("privacy"):
        return render(request, "turbo/info/strony/privacy.html")
    return render(
        request,
        "turbo/info.html",
        {
            "tytul": _("Privacy Statement"),
            "tekst": tekst_site("dspace.cms.privacy-statement", request.LANGUAGE_CODE),
            "domyslny": "turbo/info/prywatnosc_domyslna.html",
        },
    )


@cache_strony(_odcisk, ttl=3600, max_age=300)
def regulamin(request):
    if strona_motywu("end-user-agreement"):
        return render(request, "turbo/info/strony/end-user-agreement.html")
    return render(
        request,
        "turbo/info.html",
        {
            "tytul": _("End User Agreement"),
            "tekst": tekst_site("dc.rights", request.LANGUAGE_CODE),
            "domyslny": "turbo/info/regulamin_domyslny.html",
        },
    )
