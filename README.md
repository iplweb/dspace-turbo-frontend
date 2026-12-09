# dspace-turbo-frontend

> **Archived (9 December 2026).** This was a comparative speed experiment, not
> a product, and it is no longer developed. The maintained fast frontend for
> DSpace is [dspace-plain-frontend](https://github.com/iplweb/dspace-plain-frontend),
> the default web interface of [dspace-iplweb](https://github.com/iplweb/dspace-iplweb)
> since 0.3.0. It talks to DSpace only through the REST API.

A fast, simple, read-only frontend for **DSpace 10**, rendered entirely on the
server (Django plus a little HTMX). It reads DSpace's PostgreSQL database and
Solr directly. It serves the public part of a repository: item and entity
pages, search, browse, file downloads, handles and legacy URLs.

Everything else stays in the standard Angular frontend (dspace-angular), which
Turbo calls the **panel**.

> **Status: experimental.** Built and tested against DSpace 10.1 with the
> official demo data. It does not run in production anywhere yet.

## Screenshots

The same Turbo instance with three of the 16 appearance presets, on the DSpace
demo data scaled to 48,700 items. Colours, fonts, header and home page layout
come from the same appearance settings as the Angular frontend.

| | |
|---|---|
| ![Home page, the original DSpace look](docs/images/home-dspace.webp) | ![Home page, the "avantgarde" preset with side navigation and a split banner](docs/images/home-avantgarde.webp) |
| Home page, the original DSpace look (`dspace`) | Home page, `avantgarde`: side navigation, split banner, cards |
| ![Search results with facets, "university" preset](docs/images/search-university.webp) | ![Item page, the original DSpace look](docs/images/item-dspace.webp) |
| Search with facets, `university` | Item page, `dspace` |

On a phone, with the system-wide alert from the admin panel and the menu open:

<p>
<img src="docs/images/phone-home-university.webp" width="260" alt="Home page on a phone, university preset, with a system-wide alert">
<img src="docs/images/phone-menu-university.webp" width="260" alt="The same page with the mobile menu open">
</p>

The banner photo is the default one shipped with dspace-angular. Turbo serves
it in sizes from 640 to 2560 px (WebP and JPEG), so a phone downloads about
230 KB instead of the 6 MB original.

## Why

When a visitor opens an item page in dspace-angular, the browser downloads
about 1–1.6 MB in 55–90 requests. The content appears after about a second.
Search and browse pages come from the server as an empty shell, so search
engines see nothing until JavaScript has run. Turbo sends one HTML page of a
few KB per view. There is no framework to boot, and the content is in that
HTML.

| Page (DSpace 10.1 demo data, 518 items) | Turbo: content visible | dspace-angular: content visible |
|---|---|---|
| Home | 47 ms · 42 requests · 73 KB | 1404 ms · 57 requests · 7642 KB |
| Item | 34 ms · 4 requests · 62 KB | 915 ms · 58 requests · 1087 KB |
| Person with 190 publications | 35 ms · 2 requests · 56 KB | 897 ms · 87 requests · 1579 KB |
| Search "dengue" | 37 ms · 2 requests · 57 KB | 957 ms · 85 requests · 1644 KB |
| Browse by author | 31 ms · 2 requests · 55 KB | 444 ms · 54 requests · 1601 KB |

Method:

- Chromium with a fresh profile for every load; each figure is the median of
  5 loads.
- The clock stops when the item title, the first result or the first author
  is visible.
- Turbo's home page makes 42 requests because it shows thumbnails of recent
  items.

For a larger data set, see [Benchmark](#benchmark).

## Simple on purpose

Turbo does one thing: it shows quickly what an anonymous visitor may see. It
has no accounts, no forms that write data and no admin screens.

**For now, anything that changes data goes to Angular:**

- logging in;
- submitting and editing items;
- workflow and administration;
- request-a-copy and the feedback form.

Turbo answers these URLs with a redirect to the same path on the panel
(`panel.<your-domain>/...`). Editors keep working in Angular as they do today.
Visitors only notice that public pages load faster.

This split is how Turbo works today; it can change later. It keeps Turbo small
enough to audit:

- about 3,700 lines of Python;
- no JavaScript build: the only script is HTMX;
- one module, `turbo/widocznosc.py`, decides what anonymous visitors may see.

## Compatibility with dspace-angular

- **URLs.** Turbo serves the public dspace-angular routes itself:
  - `/items/<uuid>` and `/entities/<type>/<uuid>`;
  - `/search` and `/browse/<index>`;
  - `/handle/...` and `/id/...`;
  - `/bitstreams/<uuid>/download`;
  - legacy `/bitstream/handle/...` file links.

  On a test set of 59 URLs taken from dspace-angular's routes, 56 end the same
  way as in Angular: Turbo either serves the page or redirects it to the
  panel. The other 3 differ on purpose. For example, Turbo returns a real 404
  where Angular returns 200 with an error message. Every deliberate
  difference, with the reason: [`docs/differences.md`](docs/differences.md).
- **Content.** Tests compare Turbo with the DSpace REST API. They cover:
  - metadata of every public item, its files, communities and collections;
  - search results, their order and facets;
  - browse indexes;
  - visibility: embargo, restricted, withdrawn and non-discoverable items.
- **Handles.** `manage.py serwer_handle` can replace the CNRI handle server
  together with DSpace's handle plugin. Its responses match CNRI's byte for
  byte.
- **Statistics.** Turbo reports page views to DSpace's statistics as Angular
  does. Views served from Turbo's page cache are reported too.
- **CSS: partial.** Turbo has its own small stylesheet (no Bootstrap), driven
  by the same appearance settings as Angular (below). Custom CSS written for
  Angular's markup (the panel's `customCss`, `site/css/`) is not applied.
  A Turbo theme (`TURBO_MOTYW`, `docs/themes.md`) can override any template
  and add its own CSS, logo and fonts.
- **Appearance.** Colours, dark mode and fonts from the same settings as the
  Angular frontend (the panel's appearance editor, `dspace.cms.theme`), one of
  its 16 presets, or a file made in `make web-configure`. Fonts are
  self-hosted. Layouts (header, home page sections and banner, result
  cards, footer) and the logo, favicon and banner from the dspace-iplweb
  site directory. `docs/appearance.md`.
- **News.** The home page block, `/news` and `/news/<address>` from the news
  written in the Angular admin. `docs/news.md`.
- **Language.** English (default) and Polish, chosen like in dspace-angular
  (the `dsLanguage` cookie, then the browser's languages); facet, sort and
  browse labels match Angular's wording. More languages: `docs/i18n.md`.

Public pages Turbo serves itself also include community and collection pages,
usage statistics, version history, hierarchical (vocabulary) browse and the
privacy and end-user agreement pages, all five item page layouts (classic,
wide, reversed, reading, hero), the menu with its mega menu variant and the
system-wide alert banner.

## Plugins

Extra features are plugins, switched on with one line in `.env`; without
them Turbo stays as described here. A plugin is a directory (a Django app):
built-in ones live in `wtyczki/`, others can be dropped into any directory.

```
TURBO_WTYCZKI=cytowania                    # built-in "Cite" button
TURBO_WTYCZKI=cytowania,/etc/turbo/wtyczki # plus everything in that directory
```

Plugins fill named slots in the pages (item page actions, `<head>`, home page,
search results, header, footer), add URLs under `/__turbo__/<name>/`, and read items
only through Turbo's visibility rules. A theme changes the look; a plugin adds
a function. All built-in plugins are off by default:

| Plugin | What |
|---|---|
| `cytowania` | "Cite": APA, MLA, Chicago, Harvard, Vancouver, IEEE, BibTeX, RIS |
| `dane_strukturalne` | schema.org JSON-LD on item pages |
| `podglad_pdf` | PDF preview, pdf.js loaded on click |
| `kanaly` | Atom/RSS feeds, export of search results (BibTeX, RIS, CSV) |
| `dla_ai` | `/llms.txt`, items in Markdown |
| `orcid` | ORCID iD next to authors |
| `logowanie` | "Log in" dropdown in the header; the password goes straight to DSpace's REST and the panel takes over the session |
| `zgoda_cookies` | cookie consent; needed by the plugins below |
| `analityka` | Matomo, GA4 or Plausible after consent |
| `metryki` | Dimensions, Altmetric, PlumX badges after consent |
| `dostepnosc` | an external accessibility widget after consent |

`docs/plugins.md`.

## Where Turbo differs, and what it does its own way

Two lists to keep up to date. Add to them in the same commit as the change.

**1. Deliberate differences.** What an anonymous visitor gets differently from
dspace-angular in behaviour, on purpose (not implementation choices such as
the stylesheet or the cookie banner, which can be swapped). The full list with reasons is
[`docs/differences.md`](docs/differences.md); a difference that is not there
is a bug. The main ones:

- withdrawn items answer HTTP 410, unknown addresses a real 404;
- a file is listed and served only when the anonymous user may read both the
  bitstream and its bundle (REST checks only the bitstream on download);
- no accounts: forms (feedback, accessibility settings, the end-user
  agreement checkbox), login and everything that writes stay in the panel;
- Speculation Rules: pages rendered ahead of time count as a view only when
  the reader opens them.

**2. DSpace logic Turbo reimplements.** Turbo reads DSpace's database and Solr
directly, so in these places it repeats decisions that DSpace (or
dspace-angular, or the dspace-iplweb frontend) makes in its own code. **When
upgrading DSpace, check what changed in the right-hand column and update the
Turbo module.** The test in the last column compares Turbo with the running
DSpace and should catch most changes, but only on the demo data.

| What | Turbo | Mirrors in DSpace / Angular | Safety net |
|---|---|---|---|
| Who may see an item, a file, a community | `turbo/widocznosc.py` | `AuthorizeServiceImpl`, resource policies, withdrawn and discoverable flags, embargo dates | `test_widocznosc_sql.py`, `test_parytet_rest.py` |
| Metadata an anonymous user gets, and its order | `turbo/metadane.py` | `ItemConverter` → `MetadataSecurityServiceImpl` → `MetadataConverter`, language filter | `test_parytet_rest.py` |
| Item page data, files, relations | `turbo/rekord.py` | REST item, bundles, bitstreams, relationships | `test_parytet_rest.py`, `test_widoki.py` |
| Fields shown per entity type | `turbo/uklad.py` | Angular item type templates (publication, person, org-unit, project, journal…) | `test_uklady.py` |
| Search, facets, sort, browse indexes | `turbo/solr.py`, `views_szukaj.py` | `SolrServiceImpl`, discovery configuration, `bi_*` browse fields | `test_szukaj.py` |
| Community and collection tree | `turbo/kontenery.py` | `CommunityCollectionLinkRepository`, `findAllTop` | `test_kontenery.py` |
| Usage statistics reports | `turbo/statystyki.py` | `UsageReportUtils`, `StatisticsDataVisits`, `SolrLoggerServiceImpl` | `test_statystyki.py` |
| Controlled vocabulary browse | `turbo/slowniki.py` | vocabulary REST, Angular's filter format (`::`) | `test_slowniki_info.py` |
| Handle server | `turbo/management/commands/serwer_handle.py` | CNRI handle server + DSpace handle plugin | `test_handle_parytet.py`, `test_handle_protokol.py` |
| Google Scholar meta tags | `turbo/scholar.py` | Angular `HeadTagService` | `test_widoki.py` |
| Interface language choice | `turbo/jezyk.py` | Angular `LocaleService`, `dsLanguage` cookie | `test_jezyk.py` |
| Labels (facets, sort, browse, menus) | `turbo/angular_labels.py` (generated) | Angular `en.json5` / `<lang>.json5` | `test_tlumaczenia.py`, `test_i18n.py` |
| Header menu | `turbo/menu.py` | Angular public menu (DSpace 10) | `test_uklady.py` |
| Appearance: colours, presets, layouts | `turbo/wyglad/` | dspace-iplweb `engine/` (`render.ts`, `color.ts`, `palette.ts`, `theme.model.ts`, `validate.ts`) | `test_wyglad.py` (vectors exported from the engine) |
| News | `turbo/aktualnosci.py` | dspace-iplweb `news.model.ts`, `dspace.cms.news` | `test_aktualnosci.py` |
| Logo, favicon, banner | `turbo/branding.py` | dspace-iplweb site directory rules (`docs/site.md`) | `test_uklady.py` |
| Signposting `Link` header of item pages | `turbo/signposting.py` | DSpace's item signposting processors and `signposting.cfg` (`TURBO_SIGNPOSTING=rest` falls back to REST) | `test_signposting.py` (every item vs REST) |
| Signposting linksets: `/signposting/links/<uuid>`, `/signposting/linksets/<uuid>`, `/signposting/linksets/<uuid>/json` | `turbo/signposting.py`, `turbo/views_signposting.py` | `LinksetRestController`, `LinksetServiceImpl`, item/bitstream/metadata processors, `LinksetRestMessageConverter`, `BitstreamMetadataReadPermissionEvaluatorPlugin`, `FrontendUrlService` | `test_signposting_trasy.py` (every item, all three endpoints vs REST) |
| Page cache invalidation | `turbo/cache.py` | which DSpace columns change on edit (`last_modified` etc.) | `test_widoki.py` (`test_cache_strony`) |
| Database schema as a whole | all SQL | DSpace's Flyway migrations: table and column names Turbo queries | the whole suite |

Turbo still asks DSpace REST for file downloads, view events and the
system-wide alert; those follow DSpace automatically. The rest of
`/signposting/*` is forwarded to REST unchanged, as Angular's SSR proxy
does: `describedby` (DataCite crosswalk), links of bitstreams, and every
item Turbo does not build links for (non-public, withdrawn,
non-discoverable), so the status is always DSpace's.

## How it works

- **Stack:** Django 5.2 with Jinja2 templates, gunicorn and psycopg 3. Turbo has no ORM migrations
  and never writes to DSpace's database.
- **Database access:** Turbo connects as a read-only PostgreSQL role
  (`sql/rola_turbo.sql`), and the session is forced read-only as well. With
  the compose overlay it connects over a Unix socket only.
- **Search and browse:** Turbo queries DSpace's Solr `search` core with the
  same discovery configuration as DSpace. It uses the REST API only for file
  downloads and view statistics. Signposting `Link` headers are built from
  the database, identical to DSpace's (`TURBO_SIGNPOSTING=rest` asks REST
  instead).
- **Cache:** Turbo caches whole pages. Each cache key goes stale by itself
  when an item changes or an embargo ends. A page is compressed once, when it
  is rendered (Brotli and gzip), and stored as plain bytes with its headers;
  a cache hit only picks the encoding the browser accepts, without
  re-compressing or unpickling anything. In production, use Redis or
  memcached (`TURBO_CACHE_URL=redis://…` or `memcached://…`), so that all
  workers share one cache.
- **Instant navigation:** pages carry Speculation Rules, so Chrome and Edge
  render the next page in the background as soon as the reader hovers over a
  link (or presses on it). Links to files, the panel and htmx-swapped areas are
  left out. A page rendered ahead of time does not count as a view until the
  reader actually opens it: the server skips requests marked
  `Sec-Purpose: prefetch`, and the page reports the view itself on opening.
  `TURBO_SPEKULACJE` sets when to start (`moderate` by default,
  `conservative`, `eager`, or `0` to turn it off).

## Getting started

Requirements:

- Python 3.14 and [uv](https://docs.astral.sh/uv/);
- a running DSpace 10 whose database, Solr and REST API can be reached from
  where Turbo runs.

```bash
uv sync
make web-configure   # settings in the browser: writes .env, checks the
                     # database, Solr, REST and the panel
# or: make configure   (the same questions in the terminal)
make rola            # create/refresh the read-only role (needs the DSpace DB owner)
make serwer          # gunicorn, 4 workers
```

`make web-configure` listens on 127.0.0.1 only and puts a one-time token in
the URL. On a server, open it through the SSH tunnel command it prints. Both
configurators keep the previous `.env` as `.env.bak-<date>`.

**Docker.** `deploy/compose.turbo.yml` is an overlay for the
[dspace-iplweb](https://github.com/iplweb/dspace-iplweb) stack. It adds the
`turbo` service, shares PostgreSQL's socket with it and tightens
`pg_hba.conf`. For routing the main domain and `panel.<domain>`, see
`docs/specification.md`, chapter 3.

**Tests.** The tests run against a live DSpace and compare Turbo with its REST
API:

```bash
make test
```

By default `make test` expects the [dspace-iplweb](https://github.com/iplweb/dspace-iplweb)
stack in `../dspace-iplweb` (`STOS=` and `KONTENER_DB=` point elsewhere). It
reads that stack's database owner password at run time, so that the visibility
tests can change data inside a transaction that is rolled back at the end.

## Benchmark

DSpace 10.1 demo data multiplied ×100: **48,700 items**, 712,000 metadata
values, 74,100 relationships, both frontends on the same backend, Solr and
PostgreSQL, on one machine. Measured on 7 December 2026 (commit 08307d2;
the Rust engine rows: commit 626e420). Full method, caveats and raw data:
[`bench/`](bench/README.md); the stack, the scaling SQL and the scripts are
there to reproduce it.

**Time until the content is visible in a browser** (Chromium, empty browser
cache, median of 5):

| Page | Turbo | dspace-angular |
|---|---:|---:|
| Home | **43 ms** · 13 req · 74 KB | 396 ms · 56 req · 1,348 KB |
| Item | **47 ms** · 4 req · 73 KB | 399 ms · 58 req · 1,169 KB |
| Person with 190 publications | **43 ms** · 2 req · 68 KB | 476 ms · 86 req · 1,349 KB |
| Search "dengue" (11,300 hits) | **52 ms** · 2 req · 70 KB | 1,042 ms · 85 req · 1,392 KB |
| Search, page 40 | **52 ms** · 8 req · 73 KB | 924 ms · 86 req · 1,214 KB |
| Search with a subject filter | **56 ms** · 22 req · 76 KB | 955 ms · 84 req · 1,408 KB |
| Browse by title, page 50 | **47 ms** · 2 req · 67 KB | 914 ms · 55 req · 1,124 KB |
| Browse by author, page 20 | **43 ms** · 2 req · 67 KB | 941 ms · 54 req · 1,291 KB |

Turbo shows the content later than in the 6 December run (22–27 ms). The
server is not the cause (the HTML arrives 2–3 ms after navigation starts):
the 6 December code, measured again today in the same browser, takes
35–36 ms, so most of the difference is the test environment; the rest is
the heavier page (the appearance theme's CSS inlined in the page).

**Server throughput**, item page (ApacheBench, gzip, 8 concurrent clients
unless stated otherwise, Turbo under gunicorn with 4 workers unless stated
otherwise, one machine, no network):

| | requests/s | median |
|---|---:|---:|
| Turbo, page cache per worker | 8,450 | 1 ms |
| Turbo, page cache in memcached (shared by workers) | 6,074 | 1 ms |
| Turbo, page cache per worker, 32 workers, 32 clients | 17,300 | 2 ms |
| Turbo, no cache | 1,209 | 7 ms |
| Turbo, no cache, 32 workers, 32 clients | 4,328 | 7 ms |
| Turbo + Rust engine, memcached | **39,760** | < 1 ms |
| Turbo + Rust engine, memcached, 32 clients | **40,068** | 1 ms |
| dspace-angular SSR, regular visitor (its default: no SSR cache) | 7 | 1,052 ms |
| dspace-angular SSR, Googlebot (bot cache) | 769 | 10 ms |

**Like a crawler** (every item once, random order, empty cache, Googlebot
User-Agent):

| | requests/s | median | 95th pct. |
|---|---:|---:|---:|
| Turbo, memcached, all 48,700 items, 8 clients | 721 | 11 ms | 12 ms |
| Turbo, memcached, 32 workers, 32 clients | 1,159 | 27 ms | 33 ms |
| Turbo + Rust engine, memcached, 8 clients | 794 / 783 | 10 ms | 11–12 ms |
| Turbo + Rust engine, memcached, 32 workers, 32 clients | 861 / 730 | 11–14 ms | **153–162 ms** |
| dspace-angular SSR, 2,000 random items, 8 clients | 4.5 | 1,807 ms | 2,960 ms |

dspace-angular renders search and browse pages in the browser only (the
server sends an empty 1 KB shell), so they are not in the throughput tables.

The Rust engine (`silnik-rust/`, optional) sits in front of gunicorn,
serves item pages from the shared page cache (Redis or memcached) and
Signposting from the database itself, and passes everything else and every
cache miss to Python. Measured against Python alone in the same session
(item page from the cache 39,760 vs 6,701 requests/s), it also costs:
pages it does not serve (home, search) are 6–26 % slower through it, a miss
adds about 0.2 ms, and a crawler at 32 clients gets 29–38 % fewer
requests/s with a much longer tail (cause not known yet). Details:
[`bench/README.md`](bench/README.md#rust-engine-in-front-of-turbo-7-december-2026-commit-626e420).

## Documentation

- `docs/specification.md`: the specification (URL map, visibility rules,
  cache, deployment, phases).
- `docs/differences.md`: every deliberate difference from dspace-angular and
  the REST API, with the reason.
- `docs/themes.md`: themes.
- `docs/plugins.md`: plugins, slots, and each built-in plugin.
- `deploy/README.md`: installing with systemd or Docker Compose.
- `docs/handle-server.md`: the handle server.
- `docs/postgresql-profile.md`: the PostgreSQL profile and the indexes in
  `sql/turbo_indeksy.sql`.

## License

BSD 3-Clause, the same licence as DSpace. See `LICENSE`.
