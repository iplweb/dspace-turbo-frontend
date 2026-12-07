# dspace-turbo-frontend — a lightweight, server-rendered frontend for DSpace 10 (read-only)

Status: draft specification, 2026-12-05. Facts about the schema, Solr and the
routes were checked on the local `dspace-iplweb` stack (DSpace 10.1, demo data:
518 items, 741 entity relationships) and in `dspace-angular`. Places marked
**[to verify]** are things I have not verified yet.

## 1. Goal and scope

The public part of the repository, rendered entirely on the server: HTML
from the server plus HTMX as an extra (the site works without JS). Goal: an
item page in a few dozen milliseconds, a few dozen KB per page, zero Angular
for the reader.

**In scope:** home page, community list, communities and collections, item
page (simple, full and entities), search with facets, browsing
(author, title, date, subject), file downloads, thumbnails, old addresses
(handle, legacy bitstream), info pages, meta tags for Google
Scholar, Signposting.

**Out of scope:** login, submission, workflow, administration, editing,
ORCID, request-a-copy, subscriptions, MyDSpace. All of that stays in Angular
(hereafter "the panel"). The DSpace backend, OAI-PMH, sitemaps and the handle
server stay unchanged.

## 2. Technology

- **Django 5.2 LTS**, Python 3.14, gunicorn (sync, a few workers).
  No ORM migrations: `managed = False` models, or raw SQL where the metadata
  EAV requires it.
- **PostgreSQL over a Unix socket**: the `db` and `turbo` containers share a
  volume with `/var/run/postgresql` (`deploy/compose.turbo.yml`). **Requires
  hardening `pg_hba`**: the postgres image has `local all all trust`, so anyone
  who can see the socket gets in as the database owner.
  `deploy/postgres/pg_hba.conf`: `dspace_turbo` over the socket only with a
  password, everything else only `peer` with a map to the database container's
  users (root on `docker exec`, postgres). The Turbo process (UID 10001) is
  unknown in the database container, so peer rejects it. Checked on a throwaway
  container: `dspace_turbo` with a password gets in, without one it does not,
  `dspace` and `postgres` from outside are rejected. A separate `dspace_turbo`
  role: only `SELECT` on the tables it needs, `ALTER ROLE dspace_turbo SET
  default_transaction_read_only = on`. Even a bug in the code cannot write
  anything to the DSpace database.
- **Solr: HTTP on the docker network to start with**
  (`http://solr:8983/solr/search`), `httpx` with a pool of keep-alive
  connections. **A Unix socket is feasible**: Solr 9.8.1 in our image runs on
  Jetty 10.0.22 and Java 17, and Jetty 10 has `UnixDomainServerConnector`.
  Only the `jetty-unixdomain-server-10.0.22.jar` jar and a connector XML file
  are missing; we add them to our `ghcr.io/iplweb/dspace-solr` image. The socket
  goes on a shared volume, as with PG; `httpx` connects via
  `transport(uds=...)`. The DSpace backend stays on TCP (SolrJ does not support
  UDS), so Solr listens on both. We do this after measuring (`TODO.md`): the
  gain is tens of microseconds per query, against a Solr query that takes
  milliseconds.
- **DSpace REST** only for two things: the redirect to file content and
  registering views (`viewevents`). Never for rendering a page. Signposting
  used REST until 2026-12-06; it is now built from the database (below),
  with REST kept as a fallback (`TURBO_SIGNPOSTING=rest`). Under
  `/signposting/*` Turbo also acts as a proxy to REST for what it does not
  build itself (`describedby`, bitstreams, non-public items; below).
- **HTMX** (~14 KB gz) and one CSS file. No bundler, no Node at runtime.
- Cache: Redis, or `LocMemCache` to start with (see chapter 9).

## 3. Traffic split: turbo and panel

Turbo takes over **the whole public address space** of the main domain.
Angular moves to the `panel.<domain>` subdomain.

- `dspace.ui.url` = the main domain, i.e. turbo. This way the handle server,
  OAI-PMH (links to items), sitemaps and Google all reach turbo.
- Links in DSpace emails (workflow, registration, request-a-copy,
  subscriptions) are also built from `dspace.ui.url`. Turbo sends such paths
  on with a **302 to `panel.<domain>` with the same path and query string**.
  List in chapter 4.
- Backend: `rest.cors.allowed-origins` must include `panel.<domain>`.
  Angular gets `ui.url` pointing at the panel subdomain, but `rest.baseUrl`
  stays at the main domain (`https://<domain>/server`): the backend builds its
  HAL links from `dspace.server.url`, so the REST API cannot move with the
  panel. CORS is all the panel needs (checked on a test server: a wrong
  password at the panel's login gives 401, not a CSRF 403).
  **[to verify]**: whether anything else in the backend uses `dspace.ui.url`
  to send a logged-in user back (e.g. a Shibboleth/ORCID redirect after
  login). If so, we send those paths to the panel too.
- On turbo pages: a "Log in" link → `panel.<domain>/login`. On the item page,
  an "Open in panel" link (for editors).

The alternative (Angular under a path via `ui.nameSpace`) is ruled out, because
`dspace.ui.url` can point at only one of the two.

## 4. Addresses: the full set of Angular routes

Source: `dspace-angular` `app-routes.ts` and the modules' `*-routes.ts`.

### Handled by turbo

| Address | What it does |
|---|---|
| `/` | 301 → `/home` (like Angular) |
| `/home` | home page: news from `cms.home-news`, header from `cms.home-header` (metadata of the Site object, a dspace-iplweb extension), list of top-level communities, recent items |
| `/community-list` | tree of communities and collections; expanded via HTMX |
| `/communities/:id` | community (description, sub-communities, collections, recent items) |
| `/communities/:id/search`, `/subcoms-cols`, `/browse/:browseId` | community tabs |
| `/collections/:id` | collection |
| `/collections/:id/search`, `/browse/:browseId` | collection tabs |
| `/items/:id` | item; if it has `dspace.entity.type` → 301 to `/entities/...`, like Angular |
| `/items/:id/full` | full item (all metadata) |
| `/entities/:type/:id` and `/entities/:type/:id/full` | entity item (Publication, Person, Project, OrgUnit, Journal, JournalVolume, JournalIssue); `:type` in lowercase |
| `/entities/:type/:customurl` | `dspace.customurl` (DSpace 9+): resolved by the metadata value; canonical address = the custom URL, if there is one and it matches `CUSTOM_URL_VALID_PATTERN` |
| `/items/version/:id` | item version → 302 to the item of that version |
| `/handle/:prefix/:suffix` | lookup in the `handle` table → 301 to the object's canonical address |
| `/id/...` | lookup-by-id, as above; **[to verify]** the exact format |
| `/bitstreams/:id/download` | public file → 302 to `/server/api/core/bitstreams/:id/content`; non-public → 302 to the panel (login, request-a-copy) |
| `/bitstream/handle/:prefix/:suffix/:filename?sequence=N` | legacy: handle + `sequence_id` → as above |
| `/bitstream/:prefix/:suffix/:sequence_id/:filename` | legacy, as above |
| `/search`, `/search/:configuration` | search (parameters in chapter 6) |
| `/browse/:id` | indexes: `dateissued`, `author`, `title`, `subject` (from `webui.browse.index.*`) |
| `/info/end-user-agreement`, `/info/privacy`, `/info/<name>` | the theme's page, otherwise `dc.rights` / `dspace.cms.privacy-statement` of the Site; which info pages go to the panel: [`docs/differences.md`](differences.md#info-pages-info) |
| `/robots.txt` | our own; `nofollow` on search links (like Angular #6607) |
| `/sitemap*` | unchanged, proxied to the backend (as today) |

### Sent with a 302 to the panel (same path)

`/login`, `/logout`, `/register`, `/forgot`, `/mydspace`, `/submit`,
`/import-external`, `/workspaceitems/*`, `/workflowitems/*`, `/admin/*`,
`/access-control/*`, `/processes/*`, `/profile`, `/notifications/*`,
`/suggestions/*`, `/subscriptions`, `/auditlogs`, `/health`,
`/edit-items/*`, `/external-login/*`, `/review-account/*`,
`/email-confirmation`, `/request-a-copy/*`, `/info/feedback`,
`/info/accessibility`, `/info/coar-notify-support`,
`/statistics/*` (in phase 1), and every object sub-path other than those
listed above: `/items/:id/edit`, `/items/:id/bitstreams/new`,
`/items/:id/orcid`, `/items/:id/request-a-copy`, `/items/:id/access-by-token`,
`/items/:id/auditlogs`, `/communities/new`, `/communities/:id/edit`,
`/collections/:id/edit`, `/bitstreams/:id/edit`, etc.

General rule: an unknown path under `/items`, `/entities`, `/communities`,
`/collections`, `/bitstreams` → panel. A completely unknown path → turbo 404.

Test: a script extracts the list of routes from `dspace-angular` and compares it
with turbo's routing table. Every Angular route must be handled or redirected.
Run on every DSpace upgrade.

## 5. Visibility: the most important part

We read the database bypassing DSpace's authorization layer, so we
reproduce its decisions for the anonymous user ourselves. All of it lives in
one module (`turbo/widocznosc.py` plus SQL views); nothing outside it decides
on access.

**An item is visible at its address** when:
- `item.in_archive = true`,
- `item.withdrawn = false`. A withdrawn item gets a tombstone page with
  **HTTP 410** (Angular: 200), without metadata except the handle; why:
  [`docs/differences.md`](differences.md#withdrawn-items-http-410).
- there is a `resourcepolicy` with `dspace_object = item.uuid`, `action_id = 0`
  (READ), `epersongroup_id = <uuid of the Anonymous group>`,
  `start_date IS NULL OR start_date <= current_date`,
  `end_date IS NULL OR end_date >= current_date`.

`discoverable = false` **does not hide the page** (a private item is
reachable from a link); it only hides it in search and browsing. Solr
takes care of that.

**Metadata** (`turbo/metadane.py`, checked in the DSpace 10 sources and with a
parity test). REST returns an item's metadata to an anonymous user after four
steps, and Turbo does the same, in this order:

1. **Language filter, per field** (items only;
   `DSpaceObjectServiceImpl.getFilteredMetadataValuesByLanguage`). For the
   reader's language L (supported per `webui.supported.locales`, otherwise
   `default.locale`): values in language L; if there are none, values in the
   first supported language that yields anything; if nothing does, all values.
   **Values without a language disappear if the field has at least one value
   in a matching language** (in the demo: subjects `z1`, `z3` without a
   language disappear, because `z2` has `en`).
2. **Hidden fields** `metadata.hide.*` (by default `dc.description.provenance`,
   `person.email`) disappear entirely.
3. **`security_level`** (items only): `NULL` and 0 are public; 1 (the Trusted
   group) and 2 (administrator and owner) are invisible to an anonymous user.
4. **One value per (field, place)**: `MetadataConverter` keeps values
   in a `TreeSet` by `place`, so a duplicated `place` (present in the demo)
   gives one value. REST picks it arbitrarily, Turbo deterministically (the
   lowest `metadata_value_id`). A virtual entity value with the same `place`
   **displaces** the value from the database (phase 1, `TODO.md`).

**Files:** a separate READ policy for Anonymous on the bitstream, with the same
date conditions, **and** READ for Anonymous on its bundle. REST lists to an
anonymous user only the bundles it may read (a common setup: `ORIGINAL`
without READ, `THUMBNAIL` with READ), so a file in an unreadable bundle does
not exist for Turbo: not listed, not downloadable (REST itself checks only the
bitstream's policy on download; Turbo is stricter on purpose and never serves
a file the visitor cannot see on the list, see
[`docs/differences.md`](differences.md#files-in-bundles-an-anonymous-user-cannot-read)). A future `start_date` = embargo: we show the file with an
"available from DATE" note and a link to request-a-copy in the panel. We show
the `ORIGINAL` bundle. The thumbnail from `THUMBNAIL` only when the thumbnail
itself has READ for Anonymous. `LICENSE`, `TEXT` and the rest are hidden. We
skip `bitstream.deleted = true`.

**Communities and collections:** READ for Anonymous on the object, likewise.

**Parity test (blocks every release):** for every item, every file,
every collection and every community in the database, we ask DSpace REST as an
anonymous user and compare with turbo's decision. Every difference is a red
test. On the demo data, and optionally on a copy of a client's database before
deployment.

## 6. Search and browsing: Solr

The `search` core. Fixed filters, always appended (as in `SolrServiceImpl`):

```
fq=search.resourcetype:Item
fq=read:g<uuid Anonymous>
fq=-withdrawn:true
fq=-discoverable:false
fq=latestVersion:true          # [to verify] whether DSpace 10 filters the same way
```

The `read` field is checked: values `g<group uuid>` and `e<person uuid>`.

- **Facets and sort options** as in the installation's `discovery.xml`.
  We fetch the configuration (list of filters, order, facet size, sort
  options) **once at startup** from REST (`/server/api/discover/search` and
  `/facets`) and keep it in the cache. It is configuration, not per-request
  data, so REST does not slow anything down here.
- **URL parameters compatible with Angular**, so old links and bookmarks work:
  `query`, `scope` (community/collection uuid), `configuration`,
  `f.<filter>=<value>,<operator>` (`equals`, `contains`, `authority`, `query`;
  repeatable), `spc.page`, `spc.rpp`, `spc.sf`, `spc.sd`. Browsing:
  `bbm.page`, `bbm.rpp`, `bbm.sd`, `value`, `authority`, `startsWith`.
  **[to verify]** the full list of prefixes (`spc` and `bbm` are pagination
  ids from the components).
- **Browsing** (`webui.browse.index.*`: `dateissued`, `author`, `title`,
  `subject`) also goes through the `search` core, `bi_*` fields.
  **[to verify]** the exact field names (`bi_<n>_dis_value_filter`,
  `bi_sort_<n>_sort`, etc.) on a live index.
- HTMX: changing a facet/page swaps only the results (`hx-get` +
  `hx-push-url`), and the same URL without HTMX returns the whole page.
- `searchevents` for search statistics: in phase 2, asynchronously.

## 7. Item page

- Metadata: one query by `dspace_object_id` with a join on
  `metadatafieldregistry` and `metadataschemaregistry`, ordered by
  `place`. The result is a dictionary `schema.element.qualifier → [values]`.
- **Entities:** the `relationship` table plus `relationship_type` (labels
  `leftward`/`rightward`, `left_place`/`right_place`). We build virtual
  metadata (e.g. a publication's authors from Person entities) ourselves,
  following `virtual-metadata.xml`. **[to verify]** the scope of what Angular
  shows on a Publication/Person page.
- A template per entity type, a shared template for items without entities;
  the `/full` view.
- **Google Scholar:** `citation_title`, `citation_author`,
  `citation_publication_date`, `citation_pdf_url`, `citation_doi`, etc.,
  mapped as in Angular (`HeadTagService`).
- **Signposting:** the `Link` header of item pages, cached together with
  the page. `turbo/signposting.py` builds it from the database with one SQL
  query, the same way DSpace 10 builds `/server/signposting/links/<uuid>`
  (`LinksetServiceImpl`, the item processors from
  `config/spring/rest/signposting.xml`):
  - processors run in the order of their class names, so the order is fixed:
    `author`, `item`, `describedby`, `cite-as`, `license`, `linkset`, `type`;
  - `author`: ORCID (`person.identifier.orcid`, `http://orcid.org/{0}`) of
    the *first* `relation.isAuthorOfPublication` only; DSpace does not check
    whether that Person is public, and neither does Turbo;
  - `item`: every bitstream in the ORIGINAL bundles with its MIME type,
    **including embargoed and restricted ones** (DSpace does not check access
    here; the download itself is still checked);
  - `cite-as`: first `dc.identifier.uri` (a DOI only if it is in that field);
  - `license`: first `dc.rights.uri` (`cc.license.uri`); the `license_url`
    bitstream of the CC-LICENSE bundle is read by DSpace only when
    `cc.license.uri` is empty, which Turbo does not support;
  - `type`: `schema.org/AboutPage` plus `dc.type` mapped by
    `mapConverter-dspace-to-schema-org-uri.properties` (built in;
    `DSPACE_SIGNPOSTING_TYPE_MAP` for a custom file), unknown =
    `CreativeWork`;
  - with `signposting.item.bitstreams.limit` (10) or more ORIGINAL bitstreams
    only the two `linkset` links are sent;
  - metadata are read like `ItemService` does (all languages, no
    `metadata.hide`, no `security_level`), not from the reader's filtered
    metadata;
  - a non-discoverable item gets no header (DSpace answers 401 to an
    anonymous reader, 403 to a logged-in one); withdrawn and restricted
    items never reach this code.

  Settings: `TURBO_SIGNPOSTING` = `baza` (default), `rest` (ask DSpace, for
  comparison or a customised `signposting.xml`) or `0` (DSpace has
  `signposting.enabled = false`); `DSPACE_SIGNPOSTING_PATH`,
  `DSPACE_SIGNPOSTING_ITEM_BITSTREAMS_LIMIT`,
  `DSPACE_SIGNPOSTING_DESCRIBEDBY_MIME_TYPE`,
  `DSPACE_SIGNPOSTING_DESCRIBEDBY_PROFILE` mirror `signposting.cfg`. Parity
  with REST: `tests/test_signposting.py` (every item in the database).

  The `linkset` and `describedby` links point to
  `{dspace.ui.url}/signposting/...`. Angular's SSR server proxies every
  `/signposting**` path unchanged to `/server/signposting/...` (`server.ts`,
  `createProxyMiddleware`), so headers and status come from REST. Turbo
  serves the same paths itself (`turbo/views_signposting.py`):
  - **built from the database** (one SQL query, `signposting.SQL_ZESTAWU`),
    only for an item that is public (`StanRekordu.PUBLICZNY`) and
    discoverable, and only when `Accept` allows the type Turbo produces:
    - `links/<uuid>` — `application/json`, the list of `TypedLinkRest`
      (the same links as the header, plus `uniqueType`; empty values left
      out as Jackson's `NON_EMPTY` does);
    - `linksets/<uuid>` — `application/linkset` (`LinksetRestMessageConverter`);
    - `linksets/<uuid>/json` — `application/linkset+json` (`LinksetRest`).
    The linksets follow `createLinksetNodesForMultipleLinksets`: the item
    set (all item processors, **without** the bitstream limit), one set per
    ORIGINAL bitstream whose metadata the anonymous reader may see
    (`metadataReadPermissionOnBitstream`: deleted, READ on the bitstream, or
    READ on its bundle — embargoed files in a public bundle count; an item
    with a bitstream in several bundles goes to REST, because DSpace checks
    the "first" bundle in an order the database does not fix) with `linkset`,
    `collection` (the item page, `text/html`) and `type` (bitstream
    `dc.type`), and the metadata set (`describes`, anchored at the
    describedby address). The anchor of the item is
    `FrontendUrlService.generateUrl`: `/entities/<type>/<uuid>` from the
    first `dspace.entity.type` (DSpace reads it from Solr), otherwise
    `/items/<uuid>`; never a custom URL. Bodies, `Content-Type`
    (`...;charset=UTF-8`) and `Cache-Control`/`Pragma`/`Expires` are the
    same as REST's, byte for byte on the demo;
  - **forwarded to REST** (anonymous `GET`/`HEAD`, the reader's `Accept`
    and query string, no cookies; status, `Content-Type`, caching headers,
    `Content-Language`, `Content-Disposition`, `ETag`, `Last-Modified` and
    `Allow` streamed back, `Set-Cookie` dropped; REST unreachable = 502):
    `describedby/<uuid>` (the DataCite crosswalk would have to be copied),
    `links/<uuid of a bitstream>` (bitstream processors; rare), every item
    Turbo does not build (non-public, withdrawn, non-discoverable, in
    submission — DSpace decides the status, 401 for anonymous readers),
    unknown UUIDs (404), malformed paths, `/signposting` itself (405) and
    other `Accept` values (406, or `application/hal+json` for `links`).
  `TURBO_SIGNPOSTING=rest` or `0` forwards everything. Other methods than
  `GET`/`HEAD` are forwarded too, so DSpace answers them as before (403 for
  `POST`, missing XSRF token). Requests with an `Origin` header (a browser on
  another domain) go to REST as well, so CORS headers follow DSpace's
  `rest.cors.allowed-origins`. Parity with REST: `tests/test_signposting_trasy.py` (every
  item in the database, all three built endpoints; forwarding tests for
  describedby, bitstreams and errors).
- Thumbnails: a file from the assetstore mounted read-only in the turbo
  container (path from `internal_id`; **[to verify]** the assetstore directory
  layout in DSpace 10). With S3 (`assetstore.s3.enabled`), fall back to REST.
  Thumbnails do not count toward statistics, so serving them from disk is fine.
- CMS content from `dspace-iplweb` (`cms.footer`, `cms.theme`,
  `cms.home-news`) is read from the metadata of the Site object. Turbo then
  looks like the client's site without separate configuration.

## 8. Statistics

- **Views:** after the response is sent (a background thread, an in-memory
  queue, does not block the request), `POST /server/api/statistics/viewevents`
  with `targetId` and `targetType` (item, community, collection). We pass
  `X-Forwarded-For` with the reader's real IP, `User-Agent` and `Referer`.
  Otherwise DSpace will not filter out bots and will record everything under
  turbo's IP. The backend has `useProxies = true`; turbo's address must be in
  `proxies.trusted.ipranges`. On the dspace-iplweb stack that is
  `172.31.250.0/24`.
- **Downloads:** go through REST `content`; DSpace counts them itself.
- Test: a page view in turbo → a document in the `statistics` core with the
  client's IP, not the container's.

## 9. Performance

Targets (server, without the network): item page p95 < 50 ms, search p95
< 100 ms, HTML < 40 KB, all JS < 20 KB gz.

Performance is the main reason turbo exists, so the cache is part of the
architecture from day one, not an optimization at the end.

### Full-page cache

Turbo has no logged-in users, so **every page is the same for every reader**
(it differs only by language). That is the ideal case for caching the whole
HTTP response, as `cache_page` /
`UpdateCacheMiddleware` + `FetchFromCacheMiddleware` do in Django. There is one
problem: Django's built-in cache is invalidated only by TTL. So we build a thin
layer of our own on the same mechanism (`django.utils.cache`), with a key that
goes stale by itself:

| Page | Cache key | Cost of the check | Fallback TTL |
|---|---|---|---|
| Item, `/full`, entity | path + language + `item.last_modified` + `current_date` | 1 query by PK (~0.1 ms) | 24 h |
| Community, collection | path + language + the object's `last_modified` + generation | 1 query by PK | 1 h |
| Search, browse, home page, community list | path + **full query string** + language + generation | 0 queries (generation in the cache) | 5 min |
| Info pages, CMS | path + language + `last_modified` of the Site object | 1 query | 24 h |

- **`current_date` in the item key**: an embargo ends at midnight, and a policy
  change does not always change `item.last_modified`.
  **[to verify]** whether a `resourcepolicy` change bumps
  `last_modified` in DSpace 10. If not, the key also gets
  `max(policy_id)` of the policies of the item and its files (also cheap).
- **Generation** = `max(item.last_modified)` across the whole database,
  recomputed in the background every 30–60 s and kept in the cache. Any change
  in the repository makes the lists stale within a minute, with no hooks in
  DSpace. Requires an index on `item.last_modified` (see `TODO.md`).
- HTMX responses (fragments) are cached separately: the `HX-Request` header
  in the key and `Vary: HX-Request`, so the browser and the cache do not
  mistake a fragment for a whole page.
- Cache backend: **Redis** or **memcached** (shared by the gunicorn
  workers), spoken to directly (`turbo/magazyn.py`), not through Django's
  cache, which would pickle every page. Without `TURBO_CACHE_URL` a bounded
  dict in each process, only in dev, because each worker would have its own
  copy.
- Stored form: one byte string per page (`turbo/cache.py`): status, headers
  (including the view-statistics target), the body compressed with Brotli and
  with gzip, both done once on a miss. A hit serves `br`, `gzip` or (rare)
  the gunzipped body according to `Accept-Encoding`. Apart from `br`, hits
  and misses are byte-for-byte what Django's `GZipMiddleware` made of the
  uncached page: strong `ETag` uncompressed, weak when compressed, `Vary:
  Accept-Encoding` from 200 bytes, `304` with the strong `ETag`, bodies under
  200 bytes or that gzip does not shrink left uncompressed. Responses that
  set a cookie are not cached. Byte layout and key: `docs/page-cache-format.md`.
- Diagnostic header `X-Turbo-Cache: hit|miss`.
- Not cached: redirects to the panel, 404s, responses with a Solr error.
- Viewevents (chapter 8) are sent **on a cache hit too**: the view's
  statistics target is stored with the page, and the item and container
  views register the view after the cache layer; otherwise statistics would
  drop. A `304` from the cache layer registers a view too: the browser shows
  the page from its own cache, and Angular counts every display.

### HTTP-side cache

- `ETag` (from the cache key) and `Last-Modified`, so returning to a page is a
  `304` without a body.
- `Cache-Control: public, max-age=60, stale-while-revalidate=300` for an item,
  shorter for search.
- Optionally a microcache in Caddy (1–5 s) as a buffer against traffic spikes.

### Measurements

`oha` against turbo and against Angular SSR, the same addresses, cold and warm
cache, results in the README. Plan for measurements and PostgreSQL indexes:
`TODO.md`.

## 10. Deployment

A new `turbo` service in the `docker-compose.yml` of the `dspace-iplweb` stack:
the PG socket volume, the assetstore read-only, a network shared with `solr`
and `backend`. Caddy: main domain → `turbo`, `/server/*` → `backend` (as
today), `panel.<domain>` → `frontend` (Angular). The `dspace_turbo` role is
created by a script in `postgres/initdb`, plus once on existing databases.

## 11. Phases

0. ✅ (2026-12-05) Skeleton: repo, Django, Dockerfile, compose with the socket
   and hardened `pg_hba`, read-only role, visibility and metadata module,
   **parity test against REST** (all items, files, communities, collections
   and the metadata of public items).
1. ✅ (2026-12-05) Item: `/items`, `/entities`, `/full`, handle, custom URL,
   files (new and legacy), thumbnails, viewevents, Scholar, Signposting,
   full-page cache. Measurement against Angular in `TODO.md`. Open: virtual
   entity metadata (the displacement rule from `TODO.md`), the "withdrawn" page
   not compared with Angular, translating the interface into English.
2. ✅ (2026-12-05) Search (`/search`, parameters `spc.*`, `f.*`,
   `f.dateIssued.min/.max`, `scope`) and browsing (`/browse/<index>`,
   `bbm.*`, `value`, `startsWith`) from Solr; facets and sort options from the
   discovery configuration; HTMX (`hx-boost`) without requiring JS; themes
   (`docs/themes.md`). Results and order match REST (`tests/test_szukaj.py`).
2a. ✅ (2026-12-05) Handle server (`manage.py serwer_handle`): a replacement
    for the CNRI server with the DSpace plugin, responses byte-for-byte as CNRI
    (`docs/handle-server.md`).
3. Home page, community list, communities, collections, info pages, CMS.
4. Turbo/panel split: subdomain, Caddy, `dspace.ui.url`, CORS, test of the
   full route set, deployment to staging.
5. Look from the dspace-iplweb appearance engine (palettes, dark mode, AA
   contrast) and public statistics.

## 12. Open questions

- What an anonymous user sees for a withdrawn item: settled, see
  [`docs/differences.md`](differences.md#withdrawn-items-http-410).
- The `bi_*` field names in Solr and the exact set of URL parameters
  (chapter 6).
- Whether `latestVersion` filters search in DSpace 10.
- Whether any login path (Shibboleth, ORCID) returns to `dspace.ui.url`
  and must go to the panel (chapter 3).
- The assetstore directory layout (chapter 7).
