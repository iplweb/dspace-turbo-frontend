"""/info/privacy i /info/end-user-agreement — tekst jak w Angularze.

Regulamin: metadane ``dc.rights`` obiektu Site w języku czytelnika, potem
``en`` (``EndUserAgreementContentComponent``), a bez nich tekst domyślny
dspace-angulara. Polityka prywatności: ``dspace.cms.privacy-statement`` obiektu
Site (edytor treści stosu dspace-iplweb), a bez niej tekst domyślny.
Teksty domyślne są w ``turbo/info/*.html`` — motyw może je podmienić.
/info/feedback (formularz) i reszta /info zostają w panelu.
"""

from django.shortcuts import render
from django.utils.html import linebreaks
from django.utils.translation import gettext_lazy as _

from turbo.baza import id_pola, wiersz, wiersze
from turbo.cache import cache_strony
from turbo.kontenery import bezpieczny_html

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


@cache_strony(_odcisk, ttl=3600, max_age=300)
def prywatnosc(request):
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
    return render(
        request,
        "turbo/info.html",
        {
            "tytul": _("End User Agreement"),
            "tekst": tekst_site("dc.rights", request.LANGUAGE_CODE),
            "domyslny": "turbo/info/regulamin_domyslny.html",
        },
    )
