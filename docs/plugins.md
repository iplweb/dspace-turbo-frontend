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
| `zgoda_cookies` | Cookie consent banner; other plugins load third-party scripts only after consent |
| `analityka` | Matomo, Google Analytics 4 or Plausible, loaded after consent |
| `dane_strukturalne` | schema.org JSON-LD on item pages (Google, Google Scholar, Bing) |
| `podglad_pdf` | PDF preview in the item page, pdf.js loaded on click |
| `metryki` | Dimensions, Altmetric and PlumX badges by DOI, after consent |
| `kanaly` | Atom/RSS feeds of recent items, export of search results to BibTeX, RIS, CSV |
| `dla_ai` | `/llms.txt` and every item in Markdown, public data only |
| `orcid` | ORCID iD icon with a link next to authors who have an ORCID |
| `logowanie` | "Log in" dropdown in the header, like dspace-angular's; logs in to DSpace and opens the panel already logged in |
| `dostepnosc` | An external accessibility widget from its provider's script (off by default) |
| `przyklad` | Minimal example: a footer link and a page at `/__turbo__/przyklad/` |

Plugin names are Python identifiers, so they use `_` (`zgoda_cookies`), not `-`.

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
  static/moja_wtyczka/     images, CSS, JS: {{ static('moja_wtyczka/x.css') }}
  szablony.py              optional: functions and filters for its templates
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
In a template, `{{ ustawienie("TURBO_MOJA_OPCJA") }}` prints
a plugin setting (only settings declared in some plugin's `USTAWIENIA`, so
a template cannot reach `SECRET_KEY` or the database password). Check
settings in `apps.py`, `AppConfig.ready()`, and raise `ImproperlyConfigured`:
a wrong value then stops Turbo at start with your message.

### Slots

A slot is a named place in Turbo's templates. A plugin fills it with its own
template, rendered with the same context as the page (`request`, `rekord` on
item pages, `nazwa_repozytorium`, ...).

| Slot | Where |
|---|---|
| `glowa` | end of `<head>` on every page (CSS, meta tags, scripts) |
| `naglowek` | every page: header tools, right before the "Log in" link |
| `rekord_akcje` | item page (simple and full): under the metadata, in the main column |
| `rekord_boczny` | item page: end of the left column, under "See also" |
| `glowna` | home page: after the sections from the appearance settings |
| `wyniki` | search results (also inside a community or collection): the bar above the list, next to "Sort"; the context has `scope`, `zapytanie`, `paginacja` |
| `stopka` | every page: right after the footer (wrapped in `<div class="wtyczki-stopka">` when not empty, so that the side-navigation layout puts it in the content column) |

The list lives in `turbo/wtyczki.py` (`SLOTY`). A new slot is one line there
plus `{% slot "name" %}` in a core template, appended to an existing line so
that the HTML without plugins does not change. A theme that replaces a
template containing a slot (for example `turbo/_boczny.html`) should keep the
`{% slot %}` tag, or plugins lose that place.

### Templates

Plugin templates are Jinja2 templates, like Turbo's and the themes'
(`docs/themes.md`, "Template language", lists the differences from Django
templates). They get the page context and Turbo's functions and filters
(`_`, `pgettext`, `static`, `url`, `ustawienie`, `tekst_angulara`, ...).
Functions and filters of your own go into `szablony.py`:

```python
"""Template functions of the plugin."""

from jinja2 import pass_context


def doi(rekord):
    return rekord.pierwsza("dc.identifier.doi") if rekord else None


@pass_context  # gets the template context, e.g. context.get("request")
def adres_strony(context):
    return context.get("request").path


FUNKCJE = {"doi": doi, "adres_strony": adres_strony}  # {{ doi(rekord) }}
FILTRY = {}  # {{ x|nazwa }}
```

The names are shared by all templates, so prefix them with something of the
plugin's; a name that Turbo or another plugin already uses stops Turbo at
start. Return `markupsafe.Markup` (or `format_html`) for HTML.

Plugins add; they do not replace Turbo's templates. A plugin's `templates/`
comes after Turbo's in the search order. To change existing pages, use a
theme.

### URLs

`urls.py` with `urlpatterns` is mounted under `/__turbo__/<plugin name>/`, in
front of Turbo's own routes. That prefix never collides with dspace-angular
routes.

Two declarations in `__init__.py` reach outside that prefix, both checked at
start (no clash with Turbo or with another plugin):

```python
# a file at the site root; the view is relative to the plugin package
PLIKI_GLOWNE = {"llms.txt": "views.llms_txt"}
# an item in another format: /items/<id>.md, /entities/<type>/<id>.md, and the
# item page itself when the request's Accept header prefers text/markdown
FORMATY_REKORDU = {"md": ("text/markdown", "views.rekord_md")}
```

### Additions next to values

A plugin can add HTML right after a metadata value or a related item on the
item page, without replacing templates:

```python
# after each value of these fields (simple and full item page)
DOPISKI_POL = {"dc.contributor.author": "dopiski.autor"}
# after each related item (authors as Person entities, ...)
DOPISEK_POWIAZANEGO = "dopiski.powiazany"
```

`autor(rekord, pole, wartosc, request)` gets the `Wartosc` (text, language,
authority, confidence); `powiazany(rekord, powiazany, request)` gets a
`turbo.rekord.Powiazany`. They return HTML, so escape with `format_html`.
Without plugins the tags print nothing.

A format view gets `(request, identyfikator)` and loads the item with
`rekord_publiczny`. With any format declared, item pages send
`Vary: Accept`. Page cache keys include the view, so the HTML page and a
format at the same address never mix.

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
- `turbo.wtyczki.rekordy_publiczne(uuidy, request)`: many items at once (for
  example from `turbo.solr.szukaj`, which applies the same visibility filter
  as the search page), public only, with their visible metadata but without
  files and relations; two queries whatever the number.
- `rekord.wartosci("dc.title", ...)`, `rekord.pierwsza(...)`, `rekord.pliki`
  (each with `publiczny`), `rekord.powiazania`, `rekord.kolekcje`.

Do not query DSpace tables yourself. Visibility has one source,
`turbo/widocznosc.py`, and a separate query would bypass it. A plugin cannot
write to the database: Turbo connects with a read-only role and forces the
session read-only (`sql/rola_turbo.sql`).

Values from metadata are untrusted text (anyone who can submit an item writes
them). Templates escape them; when you build HTML in Python, escape it
(`django.utils.html.escape`, `format_html`) and allow only the tags you need.

### Cache

Turbo caches whole pages. The cache key contains a hash of the files of every
switched-on plugin and the list of plugins, so switching a plugin on or off, or
changing its templates or code, gives new keys after a restart. Old pages
are not served.

### Translations

Interface texts are English `{{ _("Text") }}` / `{% trans %}` (templates) and
`gettext` (Python) strings. A plugin keeps its translations in its own
`locale/`. `make messages` updates the plugins in `wtyczki/` too; for an
external plugin, in its directory, with Turbo's Python environment (Turbo's
`makemessages` reads Jinja2 templates; plain `django-admin makemessages`
misses `{% trans %}` blocks and `pgettext`):

```
<turbo>/.venv/bin/python <turbo>/manage.py makemessages -l pl --no-obsolete --add-location=file
django-admin compilemessages
```

Commit both `django.po` and `django.mo`. `tests/test_wtyczki.py` checks that the
built-in plugins have complete, compiled translations.

### Tests

`tests/test_wtyczki.py` has `wlaczone("name")`, a context manager that switches
plugins on for a block (settings, apps and URLs), and examples for start-up
errors (a subprocess per configuration).

## `logowanie`: log in from Turbo's header

```
TURBO_WTYCZKI=logowanie
# optional; the defaults:
TURBO_LOGOWANIE_REST=/server            # DSpace REST as the browser sees it, a path on Turbo's domain
TURBO_LOGOWANIE_REJESTRACJA=1           # "New user? Click here to register." (panel /register)
TURBO_LOGOWANIE_PRZYPOMNIENIE=1         # "Have you forgotten your password?" (panel /forgot)
```

"Log in" in the header opens a dropdown like dspace-angular's: email, password,
"Log in", and the two links. After a successful login the browser goes to the
same page in the panel (`TURBO_PANEL_URL`), where the user is already logged
in. A wrong password is shown in the dropdown. Turbo itself still has no
accounts and no session, and never receives the password: the form has no
address, a script sends the data straight to DSpace's REST API.

Requirements:

- the REST API on Turbo's domain (`dspace.server.url` =
  `https://<turbo domain>/server`, as in `deploy/nginx/turbo.conf`); Turbo
  refuses to start when `TURBO_LOGOWANIE_REST` is not a path;
- the panel in `rest.cors.allowed-origins` (it is anyway: it calls the REST
  API on another domain);
- password authentication in DSpace's `plugin.sequence.org.dspace.authenticate.AuthenticationMethod`.

No change to DSpace or dspace-angular. How it works (DSpace 10.1):

1. `GET /server/api/security/csrf` gives the CSRF token (`DSPACE-XSRF-TOKEN`
   header; Turbo's page is on the REST domain, so the script can read it).
2. `POST /server/api/authn/login` with `user`, `password` and `X-XSRF-TOKEN`:
   200 and a JWT in the `Authorization` header, or 401 for wrong data.
3. `GET /server/api/authn/oidc` with that JWT in the `Authorization` header.
   The request is already authenticated, so DSpace only refreshes the token
   (`EPersonRestAuthenticationProvider`) and, like after a Shibboleth, ORCID
   or OIDC login, returns it in the temporary cookie `Authorization-cookie`
   (`HttpOnly; Secure; SameSite=None; Path=/server/api/authn`, set by
   `JWTTokenRestAuthenticationServiceImpl.addTokenToResponse`). OIDC does not
   have to be configured: unlike the Shibboleth, ORCID and SAML endpoints, this
   one does not check whether its method is enabled.
4. `GET /server/api/authn/status` without the JWT checks that the cookie works.
5. The browser opens the same page in the panel. dspace-angular, on start
   without its own token, asks `/server/api/authn/status` with credentials
   (`checkAuthenticationCookie`), sees `authenticated: true`, exchanges the
   cookie for its token (`POST /server/api/authn/login`), and DSpace deletes
   the cookie. This is the path dspace-angular takes after a Shibboleth login.

Turbo and the panel are subdomains of one site, so the cookie is first-party
for the panel's requests to REST, and browsers that block third-party cookies
still send it.

Step 3 relies on DSpace 10.1's `OidcLoginFilter` not checking whether OIDC is
enabled. Check it again after a DSpace upgrade: if a later version adds that
check, step 3 fails, the dropdown says "The login could not be completed" with
a link to the panel's login page, and nothing else breaks.

Without JavaScript the dropdown stays hidden and "Log in" is the usual link to
the panel's login page. On narrow screens the "Log in" entry of the ☰ menu
leads there too.

## `zgoda_cookies`: cookie consent

```
TURBO_WTYCZKI=zgoda_cookies
# optional:
TURBO_ZGODA_POLITYKA_URL=/info/privacy   # link in the banner
TURBO_ZGODA_DNI=365                      # how long the choice is kept
```

A banner with "Accept" and "Only necessary". The footer
(`turbo/_stopka.html`) gets a "Cookie settings" link that opens the banner
again to change the choice; without the plugin the link is not there. A theme
with its own footer adds it the same way, as an element with the
`data-zgoda-pokaz` attribute:

```jinja
{% if "zgoda_cookies" in wtyczki_wlaczone %}<a href="#zgoda" data-zgoda-pokaz>…</a>{% endif %}
```

`wtyczki_wlaczone` (every template has it) is the set of enabled plugin names.
The choice is a first-party cookie, `turbo_zgoda=tak|nie`.

The page cache is not affected: the HTML is the same for everybody (the
banner is in it, hidden), and a few lines of inline JavaScript read the cookie
and show the banner only when there is no choice yet. Without JavaScript nothing
sets cookies anyway, so the banner stays hidden.

For other plugins, in `<head>`: `turboZgoda(fn)` runs `fn` once there is
consent (at once if already given, or after "Accept"); `turboZgodaStan()`
returns `"tak"`, `"nie"` or `null`; the event `turbo:zgoda` fires on every
choice. A plugin whose script may run before this one pushes to a queue
instead, which works in any order:

```js
(window.turboZgodaKolejka = window.turboZgodaKolejka || []).push(function () {
  /* load the third-party script here */
});
```

"Only necessary" also removes the usual analytics cookies (`_ga*`, `_pk_*`,
`mtm_*`) of this domain. Turbo's own cookies (`dsLanguage`, `dsColorScheme`)
store the visitor's choices and need no consent.

## `analityka`: Matomo, GA4, Plausible

```
TURBO_WTYCZKI=zgoda_cookies,analityka
# one or more of:
TURBO_ANALITYKA_MATOMO_URL=https://matomo.example.edu/   # with the trailing /
TURBO_ANALITYKA_MATOMO_SITE_ID=3
TURBO_ANALITYKA_GA4_ID=G-XXXXXXXXXX
TURBO_ANALITYKA_PLAUSIBLE_DOMENA=repozytorium.example.edu
TURBO_ANALITYKA_PLAUSIBLE_SKRYPT=https://plausible.io/js/script.js  # own instance: its URL
```

Before consent the page loads nothing from another domain and sets no cookie
(checked in a browser: no third-party request until "Accept"). After "Accept"
the scripts are added. Turbo refuses to start when `analityka` is on without
`zgoda_cookies`, when no service is set, or when a value has the wrong form.

`TURBO_ANALITYKA_BEZ_ZGODY=1` loads the scripts without asking. Use it only
for a cookieless setup (Plausible, Matomo with cookies disabled) and only when
your data protection officer agrees; then `zgoda_cookies` is not required.

DSpace's own view statistics (Solr) work as before, without consent: Turbo
reports page views to DSpace on the server.

## `dane_strukturalne`: schema.org JSON-LD

```
TURBO_WTYCZKI=dane_strukturalne
```

Adds `<script type="application/ld+json">` to the `<head>` of an item page,
as the structured data in the dspace-angular fork of WSB-NLU
(`structured-data.service.ts`). Not on the `/full` view, the withdrawn page or
other pages. No settings.

| dc.type (as in `cytowania`, also DRIVER, COAR, Polish) | schema.org type |
|---|---|
| article, conference paper, preprint, review | `ScholarlyArticle` (with `headline`, journal as `Periodical` with ISSN, pages) |
| magazine contribution | `Article` |
| thesis (any kind) | `Thesis` (publisher as `EducationalOrganization`, `inSupportOf` from `thesis.degree.name`) |
| book / chapter | `Book` (ISBN) / `Chapter` (the book as `isPartOf`, pages) |
| dataset | `Dataset` (`creator`, files as `distribution`) |
| report | `Report` |
| video (or a public `video/*` file) | `VideoObject` (`uploadDate` = `dc.date.accessioned`, `contentUrl` = the video file) |
| anything else | `CreativeWork` |
| Person / OrgUnit entity | `Person` (ORCID as `sameAs`) / `Organization`; other entities: nothing |

Google's required fields decide the type: a video without a public thumbnail
and a dataset without a description of at least 50 characters are given as
`CreativeWork` (a valid description instead of an error in Search Console).
Always present when known: name, authors (`Person` with given and family
name), `datePublished` (a timestamp becomes the year, as in `cytowania`),
`dateModified`, publisher, description and abstract, keywords, `inLanguage`
(BCP 47), licence URL, thumbnail, DOI (`identifier` and `sameAs`), handle,
ISBN, and public files (only files an anonymous visitor can download).

The type mapping and bibliographic fields come from `cytowania/csl.py`; the
`cytowania` plugin itself does not have to be switched on. Checked with the
[Schema Markup Validator](https://validator.schema.org/) (no errors or
warnings for an article, a thesis, a dataset and a video). After going live,
check a few items in Google's [Rich Results Test](https://search.google.com/test/rich-results).

## `podglad_pdf`: PDF preview

![PDF preview over an item page](images/plugin-podglad-pdf.webp)

```
TURBO_WTYCZKI=podglad_pdf
# optional; the default (MB, 0 = no limit):
TURBO_PODGLAD_PDF_MAKS_MB=100
```

pdf.js is not in the repository. `make pdfjs` (`wtyczki/podglad_pdf/pobierz.py`)
downloads a pinned `pdfjs-dist` from npm, checks its sha512 and keeps what the
preview needs (5.6 MB, Apache-2.0) in the plugin's `static/`. `deploy/wdroz.sh`
and the Docker image do this themselves. Without it Turbo does not start and
says so.

A "Preview" block in the item page sidebar has one button per PDF that an
anonymous visitor can download (embargoed and restricted files never get one)
and that is not over the size limit. The page loads only a few lines of
JavaScript. pdf.js (about 1.7 MB) is loaded on the first click, from Turbo,
never from a CDN. The PDF opens in a dialog; pages are drawn when they come
near the view, so long documents open fast. Without JavaScript the buttons
stay hidden and the file links work as before.

The preview reads the file through the usual download address, so DSpace
counts it as a download. The address redirects to DSpace's REST API: this
works when the REST API is on the same domain (`/server`, as in
`deploy/nginx/turbo.conf`); on another domain it has to allow the Turbo domain
in `rest.cors.allowed-origins`.

## `metryki`: Dimensions, Altmetric, PlumX

![Dimensions and PlumX badges in the item page sidebar](images/plugin-metryki.webp)

```
TURBO_WTYCZKI=zgoda_cookies,metryki
# each provider separately, all off by default:
TURBO_METRYKI_DIMENSIONS=1
TURBO_METRYKI_ALTMETRIC=1
TURBO_METRYKI_PLUMX=1
```

A "Metrics" block in the item page sidebar, for items with a DOI in
`dc.identifier.doi`. The badge scripts come from the providers' servers, so
they are loaded only after the visitor accepts cookies (`zgoda_cookies`) and
only when the block comes near the view; until then the block is hidden and
the page makes no request to any provider. Badges without data hide
themselves. Turbo refuses to start without a provider, or without
`zgoda_cookies` unless `TURBO_METRYKI_BEZ_ZGODY=1` (load without asking: only
if your data protection officer agrees).

Terms of the providers (check them before switching a provider on):

| Provider | Terms | Data |
|---|---|---|
| **Dimensions** (recommended) | Free for non-commercial use, no registration ([badges](https://badge.dimensions.ai/)). | Citations by DOI. |
| Altmetric | Free for institutional repositories after you register the repository domain with Altmetric ([badges](https://www.altmetric.com/solutions/free-tools/)); without it the details page behind the badge is limited. Its script also loads jQuery from `ajax.googleapis.com`. | Attention (news, policy, social media), mostly by DOI. |
| PlumX (Elsevier) | Free for repositories and open access journals only after Plum Analytics accepts an application (support@plumanalytics.com). | Usage, captures, mentions, citations by DOI. |

Checked in a browser: before consent no request to any provider; after it
the badges load (Altmetric hides its badge when there are no mentions).

## `kanaly`: feeds and export of search results

```
TURBO_WTYCZKI=kanaly
# optional; the defaults:
TURBO_KANALY_LICZBA=20           # items in a feed (1–100)
TURBO_KANALY_EKSPORT_MAKS=500    # most items in one export (1–5000)
```

Feeds of the most recently added items (by `dc.date.accessioned`, as "Recent
submissions"):

| Address | What |
|---|---|
| `/__turbo__/kanaly/atom`, `/__turbo__/kanaly/rss` | the whole repository |
| `…/atom?scope=<uuid>`, `…/rss?scope=<uuid>` | one community (with its sub-communities) or collection |

Every page links the repository feed in `<head>` (feed readers find it
themselves); community and collection pages also link their own.

On the search page, and in a community's or collection's search, an "Export"
menu next to "Sort" downloads the current results (same query, filters, scope
and sort) as BibTeX, RIS or CSV, up to `TURBO_KANALY_EKSPORT_MAKS` items. The
header `X-Turbo-Eksport: 500/1234` says when the limit cut the list. BibTeX and
RIS are the same as the `cytowania` plugin's (that plugin does not have to be
on); BibTeX keys are made unique (`Nowak2020`, `Nowak2020a`). The CSV has a
BOM for Excel; cells starting with `=`, `+`, `-` or `@` get a leading `'` so a
spreadsheet does not run them as formulas. Feeds and exports are cached
until the repository changes.

## `dla_ai`: llms.txt and items in Markdown

```
TURBO_WTYCZKI=dla_ai
# optional:
TURBO_DLA_AI_OPIS=Repozytorium Akademii WSB-NLU: prace dyplomowe i publikacje
TURBO_DLA_AI_NAJNOWSZE=20
```

- `/llms.txt` ([llmstxt.org](https://llmstxt.org/)): repository name and
  description, how to get items in Markdown, the search address, the Atom
  feed (with `kanaly`), top-level communities with item counts, and the most
  recent items as links to their Markdown versions.
- Every item in Markdown: its address plus `.md`
  (`/items/<uuid>.md`, `/entities/publication/<uuid>.md`), or the item address
  with `Accept: text/markdown` (browsers keep getting HTML). The same fields
  as the simple item page, abstract as text, collections, and the files an
  anonymous visitor can download, with links. Item pages link it with
  `<link rel="alternate" type="text/markdown">`.

Only what the item page shows: `rekord_publiczny` drops hidden metadata
fields and returns 404 for withdrawn, restricted or private items; embargoed
and restricted files are left out. Metadata is escaped, so text in it cannot
add links or HTML to the Markdown. Responses have `X-Robots-Tag: noindex`
(the HTML page is the one for search engines) and are cached like the pages.

## `orcid`: ORCID iD next to authors

```
TURBO_WTYCZKI=orcid
# optional: only ORCID iDs confirmed by the person (dspace.orcid.authenticated),
# as dspace-angular does; default: every valid ORCID
TURBO_ORCID_TYLKO_UWIERZYTELNIONE=1
```

A green iD icon linking to `https://orcid.org/<iD>` after an author (also
creator, editor, advisor) whose ORCID is known. DSpace 10 keeps it in the
person's record, `person.identifier.orcid`; the plugin finds that record:

- the author value's authority is the UUID of a Person item (authority
  control linked to entities, as in dspace-angular's metadata link view);
- the authority itself contains an ORCID (some ORCID authority setups);
- authors linked as Person entities (relation `isAuthorOfPublication`).

ORCID iDs are checked with their checksum. A person whose record is not
public shows no iD. People's records are read once per item page. On a Person
page, the ORCID field gets the icon too. Authority keys of DSpace's Solr
authority index (a random key, ORCID stored only in Solr) are not supported.

## `dostepnosc`: accessibility widget

```
TURBO_WTYCZKI=zgoda_cookies,dostepnosc
TURBO_DOSTEPNOSC_SKRYPT=https://cdn.provider.example/widget.js
# optional: attributes of the <script> tag, as JSON
TURBO_DOSTEPNOSC_ATRYBUTY={"data-account": "abc123", "data-position": "left"}
```

Adds the script of an external accessibility widget (contrast, text size,
reading aids) from the provider's server; the provider's embed snippet gives
the address and the `data-*` attributes. Allowed attributes: `data-*`, `id`,
`integrity`, `crossorigin`, `referrerpolicy` (no event handlers). The address
must be `https://`; a wrong setting stops Turbo at start.

The script comes from another domain, so it loads after cookie consent, like
analytics. To load it for everybody at once (better for the people who need
it, if the widget sets no cookies and your data protection officer agrees):
`TURBO_DOSTEPNOSC_BEZ_ZGODY=1`; then `zgoda_cookies` is not required.

UserWay, configured as in the WSB-NLU Angular fork (`userway.service.ts`):

```
TURBO_DOSTEPNOSC_SKRYPT=https://cdn.userway.org/widget.js
TURBO_DOSTEPNOSC_ATRYBUTY={"data-widget_layout": "full", "data-account": "<account id>", "data-color": "#2C3D68"}
```

A widget does not make pages accessible by itself; it only adds tools for
the visitor.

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
# optional: the university as publisher of theses without dc.publisher
TURBO_CYTOWANIA_UCZELNIA=Akademia WSB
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
- the item type also from COAR resource types (URI or label in `dc.type`),
  from the DRIVER/OpenAIRE vocabulary in any letter case (`masterThesis`,
  `bachelorThesis`, `bookPart`, `conferenceObject`, `contributionToPeriodical`...),
  from Polish labels, and theses recognised by name ("praca licencjacka",
  "Bachelor's thesis", "rozprawa doktorska"...), with that name as the thesis
  kind (`genre`, translated for the codes: "Master's thesis" is "Praca
  magisterska" on a Polish page) and the university as publisher (like
  `citation_dissertation_institution` in the fork);
- an unknown type is a generic document, not an article (Chicago printed
  "Preprint" for it);
- a `dc.date.issued` with a time of day ("2009-12-04 17:46:14") is usually the
  moment of deposit, so only its year is cited;
- `oaire.citation.*` (volume, issue, pages, journal), `dc.relation.ispartof` as
  the book or journal of a chapter or article, ISBN, publisher place;
- authors linked as Person entities when `dc.contributor.author` is empty;
- no format picker: all styles at once, so nothing to remember in
  `localStorage`.

Metadata mapping (`wtyczki/cytowania/csl.py`):

| CSL | DSpace |
|---|---|
| type | `dc.type` (label or COAR URI, English or Polish; thesis/chapter/article/... by name), else Publication entity → journal article, else document |
| genre (theses) | `dc.type` label ("Praca licencjacka") |
| author | `dc.contributor.author`, `dc.creator`, else Person entities |
| editor | `dc.contributor.editor` (in the author position when there are no authors) |
| issued | `dc.date.issued` (year only when it has a time of day) |
| title, publisher, publisher-place | `dc.title`, `dc.publisher` (theses: else `TURBO_CYTOWANIA_UCZELNIA`), `dc.publisher.place` |
| container-title | `journal.title`, `oaire.citation.title`, `dc.relation.ispartof` |
| collection-title | `dc.relation.ispartofseries` |
| volume, issue | `oaire.citation.volume` / `journalvolume.identifier.name`, `oaire.citation.issue` |
| page | `dc.identifier.pagerange`, `dc.format.extent` (a range), `oaire.citation.startPage`–`endPage` |
| ISSN, ISBN, DOI, URL | `dc.identifier.issn` (and entity fields), `dc.identifier.isbn`, `dc.identifier.doi`, `dc.identifier.uri` |
| language | `dc.language.iso` (decides title case: English titles only) |

Known limits:

- citeproc-py 0.13 needs three fixes (`wtyczki/cytowania/poprawki.py`, tested):
  full given names in MLA and Chicago, editors substituted for authors were
  printed twice, and a group with a choice counted variables of all branches
  (APA printed "(Publication)" next to a thesis kind). When citeproc-py
  returns nothing (Chicago, a generic document without a date), the item is
  cited as a report.
- Vancouver is the NLM style (Citing Medicine), with "[Internet]" and the
  address, as the National Library of Medicine prescribes for online items.
- No ISO 690 by default: the CSL repository has no Polish ISO 690 style and the
  English one mixes English words into Polish citations. Add it with a path
  in `TURBO_CYTOWANIA_STYLE` if you want it.
