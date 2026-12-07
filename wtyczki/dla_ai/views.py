"""llms.txt (https://llmstxt.org/) i rekord w Markdownie. Dane tylko z funkcji
Turbo z regułami widoczności: rekord_publiczny (pola ukryte, embargo,
zastrzeżenie), rekordy_publiczne, kontenery.zbiory_glowne (Solr, publiczne)."""

import re

from django.conf import settings
from django.http import HttpResponse
from django.template.defaultfilters import filesizeformat
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from turbo import solr
from turbo.cache import cache_strony
from turbo.kontenery import zbiory_glowne
from turbo.uklad import AKAPIT, LICENCJA, sekcje
from turbo.views_szukaj import generacja
from turbo.wtyczki import odcisk_rekordu, rekord_publiczny, rekordy_publiczne

TYP = "text/markdown; charset=utf-8"
_ZNAKI = re.compile(r"([\\`*_\[\]<>#|])")


def md(tekst: str) -> str:
    """Tekst z metadanych jako zwykły tekst w Markdownie (bez składni i HTML)."""
    return _ZNAKI.sub(r"\\\1", " ".join(str(tekst).split()))


def _akapity(tekst: str) -> str:
    return "\n\n".join(md(a) for a in re.split(r"\n\s*\n", str(tekst)) if a.strip())


def _odpowiedz(tekst):
    odpowiedz = HttpResponse(tekst, content_type=TYP)
    odpowiedz["X-Robots-Tag"] = "noindex"  # strona HTML jest kanoniczna
    return odpowiedz


@cache_strony(odcisk_rekordu, ttl=3600)
def rekord_md(request, identyfikator):
    r = rekord_publiczny(identyfikator, request)
    adres = request.build_absolute_uri(r.sciezka)
    linie = [f"# {md(r.pierwsza('dc.title') or r.uuid)}", ""]
    opisy = []
    for s in sekcje(r):
        if s.rodzaj == AKAPIT:
            opisy.append(
                f"## {md(s.etykieta)}\n\n"
                + "\n\n".join(_akapity(w) for w in s.wartosci)
            )
        elif s.rodzaj == LICENCJA:
            wartosci = [f"[{md(t)}]({a})" if a else md(t) for t, a in s.wartosci]
            linie.append(f"- **{md(s.etykieta)}:** {'; '.join(wartosci)}")
        else:
            linie.append(
                f"- **{md(s.etykieta)}:** {'; '.join(md(w) for w in s.wartosci)}"
            )
    if r.kolekcje:
        kolekcje = "; ".join(
            f"[{md(k.nazwa)}]({request.build_absolute_uri(k.sciezka)})"
            for k in r.kolekcje
        )
        linie.append(f"- **{_('Collections')}:** {kolekcje}")
    linie.append(f"- **{_('Item page')}:** {adres}")
    linie += ["", *opisy]
    publiczne = [p for p in r.pliki if p.publiczny]
    if publiczne:
        linie += [f"## {_('Files')}", ""]
        for p in publiczne:
            pobierz = request.build_absolute_uri(f"/bitstreams/{p.uuid}/download")
            linie.append(
                f"- [{md(p.nazwa)}]({pobierz}) ({p.mimetype or '?'}, {filesizeformat(p.rozmiar)})"
            )
        linie.append("")
    return _odpowiedz("\n".join(linie).strip() + "\n")


def _odcisk(request, *args, **kwargs):
    return generacja()


@cache_strony(_odcisk, ttl=3600, max_age=600)
def llms_txt(request):
    pelny = request.build_absolute_uri
    opis = settings.TURBO_DLA_AI_OPIS or _(
        "Institutional repository: scholarly publications, theses and data, "
        "with metadata and open access files."
    )
    linie = [
        f"# {md(settings.TURBO_NAZWA)}",
        "",
        f"> {md(opis)}",
        "",
        _(
            "Every item page has a Markdown version: add .md to its address "
            "(for example %(przyklad)s) or send Accept: text/markdown. Only public "
            "metadata and files are included."
        )
        % {"przyklad": pelny("/items/") + "<uuid>.md"},
        "",
        f"- [{_('Search')}]({pelny('/search')}?query=...): "
        + _("full-text search, HTML"),
    ]
    if any(w.nazwa == "kanaly" for w in settings.TURBO_WTYCZKI):
        linie.append(
            f"- [{_('Recent items')} (Atom)]({pelny('/__turbo__/kanaly/atom')})"
        )
    zbiory = zbiory_glowne()
    if zbiory:
        linie += ["", f"## {_('Communities')}", ""]
        linie += [
            f"- [{md(z.nazwa)}]({pelny(z.sciezka)}): "
            + ngettext("%(n)s item", "%(n)s items", z.liczba) % {"n": z.liczba}
            + (f". {md(z.krotki_opis)}" if z.krotki_opis else "")
            for z in zbiory
        ]
    najnowsze = rekordy_publiczne(
        solr.ostatnio_dodane(settings.TURBO_DLA_AI_NAJNOWSZE), request
    )
    if najnowsze:
        linie += ["", f"## {_('Recent items')}", ""]
        for r in najnowsze:
            autorzy = r.wartosci("dc.contributor.author", "dc.creator")
            rok = (r.pierwsza("dc.date.issued") or "")[:4]
            dopisek = ", ".join(x for x in (md("; ".join(autorzy[:3])), rok) if x)
            linie.append(
                f"- [{md(r.pierwsza('dc.title') or r.uuid)}]({pelny(r.sciezka)}.md)"
                + (f": {dopisek}" if dopisek else "")
            )
    return _odpowiedz("\n".join(linie) + "\n")
