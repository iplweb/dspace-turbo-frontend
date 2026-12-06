"""Aktualności (news) dspace-iplweb: pole Site ``dspace.cms.news``.

Każda wartość to obiekt JSON (dspace-iplweb docs/news.md):
``{"id", "title", "date": "RRRR-MM-DD", "html", "lang": "" | kod języka,
"pinned", "hidden", "slug"}``. Parsowanie, kolejność, zajawki i czyszczenie
HTML jak w ``news.model.ts`` frontendu Angulara, żeby obie strony pokazywały
to samo. Ukryte aktualności Turbo pomija zawsze (nie ma administratorów).
"""

import datetime
import json
import re
import unicodedata
from dataclasses import dataclass
from html import unescape

import nh3
from babel.dates import format_date

from turbo.baza import id_pola, wiersze

POLE = "dspace.cms.news"
LIMIT_HTML = 20000
ZAJAWKA = 220
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LANG_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})?$")

# Lista dozwolonych jak sanitizeNewsHtml; <h1> staje się <h2>.
TAGI = {
    "p", "br", "hr", "h2", "h3", "h4", "h5", "h6", "strong", "b", "em", "i",
    "u", "s", "strike", "del", "ins", "mark", "small", "sub", "sup", "code",
    "pre", "blockquote", "span", "div", "ul", "ol", "li", "a", "img", "figure",
    "figcaption", "table", "caption", "thead", "tbody", "tfoot", "tr", "th", "td",
}  # fmt: skip
ATRYBUTY = {
    "ol": {"start", "reversed"},
    "a": {"href", "title", "target"},
    "img": {"src", "alt", "title", "width", "height"},
    "th": {"colspan", "rowspan", "scope"},
    "td": {"colspan", "rowspan"},
}
LICZBOWE = {"width", "height", "colspan", "rowspan", "start"}


@dataclass
class Aktualnosc:
    id: str
    title: str
    date: str
    html: str
    lang: str
    pinned: bool
    hidden: bool
    slug: str

    @property
    def sciezka(self):
        return f"/news/{self.slug}"


def _data_ok(tekst):
    try:
        datetime.date.fromisoformat(tekst)
    except ValueError:
        return False
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", tekst))


def slugify(tekst):
    for a, b in (("łŁ", "l"), ("ßẞ", "ss"), ("æÆ", "ae"), ("øØ", "o"), ("đĐ", "d")):
        tekst = re.sub(f"[{a}]", b, tekst)
    tekst = unicodedata.normalize("NFKD", tekst)
    tekst = re.sub(r"[̀-ͯ]", "", tekst).lower()
    tekst = re.sub(r"[^a-z0-9]+", "-", tekst).strip("-")
    return tekst[:80].rstrip("-")


def parsuj(wartosc):
    """parseNewsValue: Aktualnosc albo None (zła wartość jest pomijana)."""
    if not isinstance(wartosc, str) or len(wartosc) > LIMIT_HTML + 2000:
        return None
    try:
        o = json.loads(wartosc)
    except json.JSONDecodeError:
        return None
    if not isinstance(o, dict):
        return None

    def s(k):
        return o[k] if isinstance(o.get(k), str) else ""

    a = Aktualnosc(
        id=s("id"),
        title=s("title").strip(),
        date=s("date"),
        html=s("html"),
        lang=s("lang"),
        pinned=o.get("pinned") is True,
        hidden=o.get("hidden") is True,
        slug=s("slug"),
    )
    if not a.slug and a.title:
        a.slug = slugify(a.title) or a.id.lower()
    poprawna = (
        ID_RE.match(a.id)
        and a.title
        and len(a.title) <= 200
        and _data_ok(a.date)
        and len(a.html) <= LIMIT_HTML
        and (a.lang == "" or LANG_RE.match(a.lang))
        and SLUG_RE.match(a.slug)
        and len(a.slug) <= 80
    )
    return a if poprawna else None


SQL = """
    select v.text_value from metadatavalue v
     where v.dspace_object_id = (select uuid from site limit 1)
       and v.metadata_field_id = {pole}
     order by v.place
"""


def wszystkie():
    """parseNews: poprawne wartości bez powtórzonych id i adresów."""
    wynik, idy, slugi = [], set(), set()
    for (wartosc,) in wiersze(SQL.format(pole=id_pola(f"'{POLE}'"))):
        a = parsuj(wartosc)
        if a is None or a.id in idy or a.slug in slugi:
            continue
        idy.add(a.id)
        slugi.add(a.slug)
        wynik.append(a)
    return wynik


def posortuj(lista):
    """sortNews: przypięte, potem najnowsze, potem po tytule."""
    lista = sorted(lista, key=lambda a: a.title)
    lista.sort(key=lambda a: a.date, reverse=True)
    lista.sort(key=lambda a: not a.pinned)
    return lista


def widoczne(jezyk):
    """visibleNews: nieukryte, dla wszystkich języków albo dla tego."""
    return posortuj([a for a in wszystkie() if not a.hidden and a.lang in ("", jezyk)])


def po_adresie(slug, jezyk):
    """Aktualność pod /news/<adres>; ukryta albo w innym języku = brak (404)."""
    return next((a for a in widoczne(jezyk) if a.slug == slug), None)


def _url_ok(url, rodzaj):
    niewidoczne = "[\\x00-\\x20\\x7f-\\x9f\\xad\\u200b-\\u200f\\u2028\\u2029\\ufeff]"
    czysty = re.sub(niewidoczne, "", unescape(url))
    if not czysty:
        return False
    if m := re.match(r"^([a-z][a-z0-9+.-]*):", czysty, re.IGNORECASE):
        dozwolone = (
            ("http", "https", "mailto", "tel")
            if rodzaj == "link"
            else ("http", "https")
        )
        return m[1].lower() in dozwolone
    return not re.match(r"^[/\\]{2}", czysty)


def _filtr(tag, atrybut, wartosc):
    if atrybut == "href" and not _url_ok(wartosc, "link"):
        return None
    if atrybut == "src" and not _url_ok(wartosc, "image"):
        return None
    if atrybut in LICZBOWE and not re.fullmatch(r"\d{1,4}", wartosc.strip()):
        return None
    if atrybut == "target" and wartosc.strip().lower() != "_blank":
        return None
    if atrybut == "scope" and wartosc.strip().lower() not in (
        "row", "col", "rowgroup", "colgroup",
    ):  # fmt: skip
        return None
    return wartosc


def oczysc(html):
    """sanitizeNewsHtml przez nh3 (ta sama lista tagów, atrybutów i adresów)."""
    html = re.sub(r"<(/?)h1\b", r"<\1h2", html or "", flags=re.IGNORECASE)
    czysty = nh3.clean(
        html,
        tags=TAGI,
        attributes=ATRYBUTY,
        attribute_filter=_filtr,
        url_schemes={"http", "https", "mailto", "tel"},
        link_rel=None,
        strip_comments=True,
    )
    # Link w nowym oknie: rel="noopener noreferrer" (jak w Angularze).
    czysty = re.sub(
        r'<a ([^>]*target="_blank"[^>]*)>',
        lambda m: f'<a {m[1]} rel="noopener noreferrer">',
        czysty,
    )
    # <img> bez src nic nie pokaże: Angular go usuwa.
    return re.sub(r"<img(?![^>]*\ssrc=)[^>]*>", "", czysty)


def na_tekst(html):
    """htmlToText: zwykły tekst (zajawki, opis w <meta>)."""
    t = re.sub(r"<!--[\s\S]*?(-->|$)", " ", html or "")
    t = re.sub(
        r"<(script|style|template|noscript|svg|math)\b[\s\S]*?(</\1\s*>|$)",
        " ",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"</?(p|div|br|li|h[1-6]|tr|td|th|blockquote|ul|ol|pre|hr|figure|figcaption)\b[^>]*>",
        " ",
        t,
        flags=re.IGNORECASE,
    )
    t = unescape(re.sub(r"<[^>]*>", "", t))
    return re.sub(r"\s+", " ", t).strip()


def zajawka(html, maks=ZAJAWKA):
    """excerpt: do ``maks`` znaków, ucięte na spacji, z wielokropkiem."""
    tekst = na_tekst(html)
    if len(tekst) <= maks:
        return tekst
    ciecie = tekst[: maks + 1]
    spacja = ciecie.rfind(" ")
    krotszy = ciecie[:spacja] if spacja > maks * 0.6 else tekst[:maks]
    return re.sub(r"[\s,.;:–—-]+$", "", krotszy) + "…"


def data(tekst, jezyk):
    """formatNewsDate: data „długa” w języku interfejsu (Intl dateStyle long)."""
    try:
        return format_date(datetime.date.fromisoformat(tekst), "long", locale=jezyk)
    except ValueError:
        return tekst


def pierwszy_obraz(html):
    """og:image: pierwszy obraz z bezwzględnym adresem http(s)."""
    if m := re.search(r'<img\b[^>]*\ssrc="([^"]+)"', html):
        src = unescape(m[1])
        if re.match(r"^https?://", src, re.IGNORECASE) and _url_ok(src, "image"):
            return src
    return None


def strona(lista, numer, rozmiar=10):
    """paginate: (pozycje, numer, liczba stron)."""
    stron = max(1, -(-len(lista) // rozmiar))
    numer = min(max(1, numer), stron)
    return lista[(numer - 1) * rozmiar : numer * rozmiar], numer, stron
