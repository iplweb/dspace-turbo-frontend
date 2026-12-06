# Plugins: extra features switched on by configuration

A **plugin** adds a feature to Turbo: a "Cite" button, an extra page, a block on
the home page. A **theme** (`TURBO_MOTYW`, `docs/themes.md`) changes how Turbo
looks. Use a theme for appearance and a plugin for functionality. The two are
independent and can be combined.

Without plugins Turbo works exactly as before. The slots described below render
nothing, and the HTML is byte for byte the same (`tests/test_wtyczki.py` checks
this).

## Switching plugins on

One line in `.env`:

```
# built-in plugins from wtyczki/ in this repository, by name
TURBO_WTYCZKI=cytowania

# plus every plugin dropped into a directory (each subdirectory with __init__.py)
TURBO_WTYCZKI=cytowania,/etc/turbo/wtyczki

# or a single plugin directory
TURBO_WTYCZKI=cytowania,/srv/moja-wtyczka
```

- An entry without `/` is a built-in plugin from `wtyczki/`.
- An entry with `/` is a path: either a plugin directory, or a directory of
  plugins (all of them are switched on, in alphabetical order). Relative paths
  start at the repository root, like `TURBO_MOTYW`.
- The order of the entries is the order in which plugins fill a slot.
- Restart Turbo after a change (`systemctl restart turbo`,
  `docker compose up -d`).

A plugin that cannot be loaded stops Turbo at start with an
`ImproperlyConfigured` error that names the plugin and the reason: a missing
directory, an import error, an unknown slot, a missing template, a bad
setting. It never disappears silently.

Built-in plugins:

| Name | What it does |
|---|---|
| `cytowania` | "Cite" button on the item page: APA, MLA, Chicago, Harvard, Vancouver, IEEE, BibTeX and RIS downloads |
| `przyklad` | Minimal example: a footer link and a page at `/__turbo__/przyklad/` |

## Writing a plugin

A plugin is a directory that is a Python package and a Django app. Copy
`wtyczki/przyklad/` and change it:

```
moja_wtyczka/              name: [a-z][a-z0-9_]*, imported as wtyczki.moja_wtyczka
  __init__.py              declarations only (read before Django starts)
  urls.py                  optional: served under /__turbo__/moja_wtyczka/
  views.py                 optional
  apps.py                  optional: AppConfig.ready() for start-up checks
  templates/moja_wtyczka/  templates; namespace them with the plugin name
  static/moja_wtyczka/     images, CSS, JS: {% static 'moja_wtyczka/x.css' %}
  locale/pl/LC_MESSAGES/   translations (django.po and the compiled django.mo)
```

`__init__.py`:

```python
"""One-line description (shown in error messages)."""

# slot name -> template from this plugin's templates/
SLOTY = {"rekord_akcje": "moja_wtyczka/_przycisk.html"}

# environment variable -> default; the type of the default (str, int, bool)
# is the type of the value. Read it in code as settings.TURBO_MOJA_OPCJA.
USTAWIENIA = {"TURBO_MOJA_OPCJA": "domyślna"}
```

`__init__.py` must not import Django models, views or `settings` values: Turbo
reads it while it builds its settings. Put code in other modules.

Setting names must start with `TURBO_` and must not repeat a Turbo setting.

### Slots

A slot is a named place in Turbo's templates. A plugin fills it with its own
template, rendered with the same context as the page (`request`, `rekord` on
item pages, `nazwa_repozytorium`, ...).

| Slot | Where |
|---|---|
| `glowa` | end of `<head>` on every page (CSS, meta tags, scripts) |
| `rekord_akcje` | item page (simple and full): under the metadata, in the main column |
| `rekord_boczny` | item page: end of the left column, under "See also" |
| `glowna` | home page: after the sections from the appearance settings |
| `stopka` | every page: right after the footer |

The list lives in `turbo/wtyczki.py` (`SLOTY`). A new slot is one line there
plus `{% slot "name" %}` in a core template, appended to an existing line so
that the HTML without plugins does not change. A theme that replaces a
template containing a slot (for example `turbo/_boczny.html`) should keep the
`{% slot %}` tag, or plugins lose that place.

Plugins add; they do not replace Turbo's templates. A plugin's `templates/`
comes after Turbo's in the search order. To change existing pages, use a
theme.

### URLs

`urls.py` with `urlpatterns` is mounted under `/__turbo__/<plugin name>/`, in
front of Turbo's own routes. That prefix never collides with dspace-angular
routes.

### Data, visibility and security

A plugin reads data only through Turbo's functions, which already apply the
visibility rules (`turbo/widocznosc.py`: embargo, restricted, withdrawn and
non-discoverable items, hidden metadata fields):

- `turbo.wtyczki.rekord_publiczny(identyfikator, request)`: the item as an
  anonymous visitor sees it (`turbo.rekord.Rekord`), or `Http404`. It accepts a
  UUID or a custom URL.
- `turbo.cache.cache_strony(turbo.wtyczki.odcisk_rekordu, ttl=3600)`: a view
  decorator that caches the response like the item page. The key changes when
  the item, its policies, files or relations change.
- `rekord.wartosci("dc.title", ...)`, `rekord.pierwsza(...)`, `rekord.pliki`
  (each with `publiczny`), `rekord.powiazania`, `rekord.kolekcje`.

Do not query DSpace tables yourself. Visibility has one source,
`turbo/widocznosc.py`, and a separate query would bypass it. A plugin cannot
write to the database: Turbo connects with a read-only role and forces the
session read-only (`sql/rola_turbo.sql`).

Values from metadata are untrusted text (anyone who can submit an item writes
them). Django templates escape them; when you build HTML in Python, escape it
(`django.utils.html.escape`, `format_html`) and allow only the tags you need.

### Cache

Turbo caches whole pages. The cache key contains a hash of the files of every
switched-on plugin and the list of plugins, so switching a plugin on or off, or
changing its templates or code, gives new keys after a restart. Old pages
are not served.

### Translations

Interface texts are English `{% translate %}` / `gettext` strings. A plugin
keeps its translations in its own `locale/`. `make messages` updates the
plugins in `wtyczki/` too; for an external plugin, in its directory:

```
django-admin makemessages -l pl --no-obsolete --add-location=file
django-admin compilemessages
```

Commit both `django.po` and `django.mo`. `tests/test_wtyczki.py` checks that the
built-in plugins have complete, compiled translations.

### Tests

`tests/test_wtyczki.py` has `wlaczone("name")`, a context manager that switches
plugins on for a block (settings, apps and URLs), and examples for start-up
errors (a subprocess per configuration).

## `cytowania`: citation export

A "Cite" button under the metadata of the item page. It opens (HTMX, on the
first click) a list of citations in every configured style, each with a "Copy"
button, and links to BibTeX and RIS files. Without JavaScript the button leads
to `/__turbo__/cytowania/<uuid>`, a normal page with the same content.

![The citation window on an item page, Polish interface](images/plugin-cytowania.webp)

```
TURBO_WTYCZKI=cytowania
# optional; the default:
TURBO_CYTOWANIA_STYLE=apa,mla,chicago,harvard,vancouver,ieee
```

`TURBO_CYTOWANIA_STYLE` lists built-in styles (`apa`, `mla`, `chicago`,
`harvard`, `vancouver`, `ieee`) and/or paths to `.csl` files from the
[CSL style repository](https://github.com/citation-style-language/styles), for
example `/etc/turbo/iso690-author-date-en.csl`. The label comes from the
style's `<title>`. The terms ("ed.", "In", "Available at") follow the page
language.

The same formats as the citation export in the dspace-angular fork of
WSB-NLU (`src/app/item-page/citation/`, citation-js): APA 7, MLA 9, Chicago
(notes and bibliography, 17th ed.), Harvard (Cite Them Right), Vancouver, IEEE,
BibTeX, RIS. Differences:

- rendered on the server with [citeproc-py](https://github.com/citeproc-py/citeproc-py)
  and the official CSL styles (CC BY-SA 3.0, `wtyczki/cytowania/style/`),
  not in the browser; responses are cached like the item page;
- terms in the page language (the fork always used English);
- the item type also from COAR resource types (URI or label in `dc.type`);
- `oaire.citation.*` (volume, issue, pages, journal), `dc.relation.ispartof` as
  the book or journal of a chapter or article, ISBN, publisher place;
- authors linked as Person entities when `dc.contributor.author` is empty;
- no format picker: all styles at once, so nothing to remember in
  `localStorage`.

Metadata mapping (`wtyczki/cytowania/csl.py`):

| CSL | DSpace |
|---|---|
| type | `dc.type` (label or COAR URI), else Publication entity → journal article |
| author | `dc.contributor.author`, `dc.creator`, else Person entities |
| editor | `dc.contributor.editor` (in the author position when there are no authors) |
| issued | `dc.date.issued` |
| title, publisher, publisher-place | `dc.title`, `dc.publisher`, `dc.publisher.place` |
| container-title | `journal.title`, `oaire.citation.title`, `dc.relation.ispartof` |
| collection-title | `dc.relation.ispartofseries` |
| volume, issue | `oaire.citation.volume` / `journalvolume.identifier.name`, `oaire.citation.issue` |
| page | `dc.identifier.pagerange`, `dc.format.extent` (a range), `oaire.citation.startPage`–`endPage` |
| ISSN, ISBN, DOI, URL | `dc.identifier.issn` (and entity fields), `dc.identifier.isbn`, `dc.identifier.doi`, `dc.identifier.uri` |
| language | `dc.language.iso` (decides title case: English titles only) |

Known limits:

- citeproc-py 0.13 needs two fixes (`wtyczki/cytowania/poprawki.py`, tested):
  full given names in MLA and Chicago, and editors substituted for authors
  were printed twice. Its group handling would add "(Publication)" to APA
  theses with a `genre`, so the thesis type (master's, doctoral) is not sent
  to the styles; BibTeX uses it (`@phdthesis`).
- No ISO 690 by default: the CSL repository has no Polish ISO 690 style and the
  English one mixes English words into Polish citations. Add it with a path
  in `TURBO_CYTOWANIA_STYLE` if you want it.
