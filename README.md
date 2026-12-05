# dspace-turbo-frontend

A fast, simple, read-only frontend for **DSpace 10**, rendered entirely on the
server (Django plus a little HTMX). It reads DSpace's PostgreSQL database and
Solr directly. It serves the public part of a repository: item and entity
pages, search, browse, file downloads, handles and legacy URLs.

Everything else stays in the standard Angular frontend (dspace-angular), which
Turbo calls the **panel**.

> **Status: experimental.** Built and tested against DSpace 10.1 with the
> official demo data. It does not run in production anywhere yet.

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
  where Angular returns 200 with an error message.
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
- **CSS: partial, in progress.** Turbo has its own small stylesheet and a
  theme mechanism (`TURBO_MOTYW`; see `docs/motywy.md`). A theme can override
  any template and add CSS, a logo and fonts. The next step is an "angular"
  theme that emits the markup and Bootstrap 5 classes the DSpace theme CSS
  expects, so that an existing dspace-angular theme can be partly reused.
  That theme does not exist yet.
- **Language.** The interface is in Polish only. English is planned.

These pages are not in Turbo yet, so they still go to the panel:

- community and collection pages;
- usage statistics pages;
- version history;
- hierarchical (vocabulary) browse;
- the static info pages.

## How it works

- **Stack:** Django 5.2, gunicorn and psycopg 3. Turbo has no ORM migrations
  and never writes to DSpace's database.
- **Database access:** Turbo connects as a read-only PostgreSQL role
  (`sql/rola_turbo.sql`), and the session is forced read-only as well. With
  the compose overlay it connects over a Unix socket only.
- **Search and browse:** Turbo queries DSpace's Solr `search` core with the
  same discovery configuration as DSpace. It uses the REST API only for file
  downloads, view statistics and Signposting headers.
- **Cache:** Turbo caches whole pages. Each cache key goes stale by itself
  when an item changes or an embargo ends. In production, use Redis
  (`TURBO_CACHE_URL`), so that all workers share one cache.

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
`docs/specyfikacja.md`, chapter 3.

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

The benchmark runs on a copy of the demo data scaled up 100 times. Its
results will appear here when the run finishes.

## Documentation

These documents are in Polish:

- `docs/specyfikacja.md`: the specification (URL map, visibility rules,
  cache, deployment, phases).
- `docs/motywy.md`: themes.
- `docs/serwer-handle.md`: the handle server.
- `docs/profil-postgresql.md`: the PostgreSQL profile and the indexes in
  `sql/turbo_indeksy.sql`.

## License

BSD 3-Clause, the same licence as DSpace. See `LICENSE`.
