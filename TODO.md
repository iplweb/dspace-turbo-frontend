# TODO

## Phase 1: virtual entity metadata — rules from DSpace REST

- [ ] A virtual value (entity relationship, `authority = virtual::<id>`) with the
      same `(field, place)` as a database value **displaces it** in REST:
      `ItemServiceImpl` puts virtual values at the start of the list, the sort
      is stable, and `MetadataConverter` keeps values in a `TreeSet` by `place`
      (the first one wins). Example in the demo: item `2d48f798-…`,
      "Anderson, L" (place 0) disappears, replaced by "Ciccarelli, Chiara" from
      the entity. Turbo must reproduce this. The parity test skips such keys
      for now (`tests/test_parytet_rest.py`).

## Performance: measurements and PostgreSQL indexes (after phase 1)

Profile done 2026-12-05 on a ×100 demo copy: `docs/postgresql-profile.md`;
indexes to be created by the database owner: `sql/turbo_indeksy.sql`.
Fixes 1 (fingerprint) and 2 (related items) from the report are deployed,
3 partially (`server_side_binding`).

- [x] Prepared statements were never on: `server_side_binding` alone does not
      prepare, Django sets `prepare_threshold=None`. Done 2026-12-07:
      `prepare_threshold=5` (`TURBO_DB_PREPARE_THRESHOLD`), and the item page
      loads with one SQL query returning JSON (`TURBO_REKORD_SQL=json`,
      identical `Rekord` on all demo items, `tests/test_rekord_json.py`).
      `wczytaj_rekord` 5.4 → 0.94 ms, uncached item request (4 workers, c=8)
      425 → 1118 req/s; crawler pattern (487 different items, cache
      misses, 32 workers, c=8) 447 → 769 req/s, almost all of it from prepared
      statements; numbers in `docs/postgresql-profile.md`.
- [ ] The same JSON approach for lists (`skroty_rekordow`: states, metadata
      and thumbnails in one query) and for the fingerprint + custom URL lookup
      done on every request, including cache hits.
- [ ] Metadata field numbers and the UUID of the Anonymous group as constants
      in the SQL (report, fix 3): shorter plans, a prerequisite for the custom
      URL index.
- [ ] Create the indexes from `sql/turbo_indeksy.sql` on the target stack
      (NOT created on the local demo: the database is shared with another
      session).
- [x] Signposting from REST (~10 ms) is now the biggest cost of an uncached
      page. Done 2026-12-06: built from the database (`turbo/signposting.py`,
      one SQL query ~0.85 ms incl. planning), identical to REST on all 518
      items of the demo (`tests/test_signposting.py`). Uncached item page
      (Django test client, one process, 600 requests each, load ~3.6/32):
      median **14.8 ms → 7.7 ms** (p90 16.9 → 8.5 ms).
      `TURBO_SIGNPOSTING=rest` brings back the REST path.
- [x] `{dspace.ui.url}/signposting/*` (linksets, describedby): Angular's SSR
      proxies it to REST, Turbo answered 404, so the `linkset`/`describedby`
      links in the header would be dead on the main domain. Done 2026-12-07
      (`turbo/views_signposting.py`): `links`, `linksets` and `linksets/json`
      of public items built from the database, byte for byte the same as REST
      on all 487 public items of the demo (~3 ms vs ~14 ms through REST);
      everything else (describedby, bitstreams, non-public items, errors)
      forwarded to REST. No Caddy route needed.

We do this once there is an item page and search, i.e. once there is
something to measure.

### Baseline measurement (2026-12-05, local dspace-iplweb stack, DSpace 10.1, demo)

Item page `/items/0157eef4-…` (the item with the most metadata):

- Angular: the server returns an empty shell (1.1 KB, no SSR for the item, even
  for the Googlebot UA, **[to verify]** why). Headless Chromium until the title
  appears: **1.8 s cold cache, 0.5 s warm**; 57 requests,
  26 of them to REST; ~1.3 MB (`main.js` alone is 605 KB compressed).
- SQL needed for the same page (visibility, metadata, files
  with policies, relationships, handle): **~3.3 ms in total** (psql via
  `docker exec`, no cache).
- To add after phase 1: Django template render time, cache hit,
  search (Solr), and the same on a large database.

### Phase 1 measurement (2026-12-05, same stack, gunicorn 4 workers, LocMemCache)

Server (`ab`, no TLS, 127.0.0.1):

| Page | Cache hit | No cache, 8 at a time | No cache, 1 at a time |
|---|---|---|---|
| Publication `0157eef4-…` | p50 1 ms, ~6200 req/s | p50 28 ms, 278 req/s | p50 11 ms |
| Person with 190 publications `b1b2c768-…` | p50 1 ms, ~6300 req/s | p50 45 ms, 171 req/s | p50 19 ms |

No cache: 8 SQL queries (~4.4 ms), Signposting from REST ~10 ms, the rest is
the template. Browser (headless Chromium, time to the header with content):

| | Angular | Turbo |
|---|---|---|
| Publication, 1st visit | 855 ms, 56 requests | 36 ms, 1 request |
| Publication, subsequent | 530–1120 ms | 30–33 ms |
| Person, 1st visit | 2010 ms, 86 requests | 30 ms, 1 request |
| Person, subsequent | ~500 ms | ~30 ms |

Caveat: Angular via Caddy + TLS + Tailscale, Turbo locally without TLS —
part of the difference is the network, but not an order of magnitude.

- [x] Signposting (~10 ms from REST on every miss): a separate cache
      keyed by the fingerprint, or building the links ourselves from the
      database. Built from the database (see above).
- [x] Redis instead of LocMemCache (now each worker has its own cache, so
      the first visit hits a cold cache up to 4 times). Done: Redis or
      memcached (`TURBO_CACHE_URL`), pages stored pre-compressed (Brotli +
      gzip) as raw bytes, no pickle; a hit 1.7 → 0.7 ms, 2,100 → 4,200 req/s
      at 8 concurrent (bench/README.md, 2026-12-07).
- [ ] Page-cache hit: the fingerprint SQL (`odcisk_rekordu`, ~0.4 ms) is now
      ~55 % of a hit. Options, each changes how fast an edit shows up, so
      decide first: an in-process memo of the fingerprint for 1–2 s (an edit
      in DSpace visible up to 2 s later; ~0.4 ms saved on popular pages);
      or one SQL for fingerprint + theme JSON.
- [ ] Page-cache hit: theme (`turbo:wyglad:panel`) and system alert
      (`turbo:komunikat`) are two Django-cache round trips per hit
      (~0.10–0.13 ms with Redis/memcached). They are already allowed to be
      30 s stale; an in-process memo for a few seconds would remove both
      (staleness 30 s → 30 s + memo).
- [x] A 304 from the page cache counts a view, like Angular counting every
      display (decided 7.12.2026).

### Phase 2 measurement (2026-12-05): search and browsing

Server, no cache (Solr + 3 SQL queries per list): search p50 4 ms
(1 at a time) / 8–9 ms (8 at a time, ~900 req/s); an author's items 4 ms;
author list 1 ms. With cache: 0–1 ms, 7–17k req/s. DSpace REST for the same
query: 24–30 ms (the `search/objects` endpoint alone, no facets).

Browser (time to the first result in the list):

| | Angular | Turbo |
|---|---|---|
| Search "dengue" | 1150 ms, 85 requests | 33–44 ms, 2 requests |
| An author's items (190) | 610 ms, 75 requests | 31–39 ms, 2 requests |
| Author list | 520 ms, 56 requests | 31 ms, 2 requests |

Turbo's second request is htmx (browser cache for a day).

- [ ] htmx (52 KB) is sent uncompressed: WhiteNoise compresses only on
      `collectstatic`. In the image: `collectstatic` +
      `CompressedStaticFilesStorage` (17 KB gzip), or compression in Caddy.
- [ ] Authors in result lists from virtual metadata (entity relationships):
      publications with entity authors show only the date today.
- [ ] `/browse/srsc` (hierarchical vocabulary) goes to the panel.

### Measurements

- [ ] Benchmark (`oha`) turbo vs Angular SSR on the same addresses: simple
      item page and `/full`, a Person with many publications, search
      with facets, browse by author, home page, collection.
      Separately: cold cache and cache hit.
- [ ] Per-request query logging (`django-debug-toolbar` locally, or
      middleware counting the number and time of queries). Goal: a fixed
      number of queries per page, no N+1.
- [ ] `pg_stat_statements` on the `db` container and `EXPLAIN (ANALYZE, BUFFERS)`
      for every turbo query.
- [ ] **The demo data is too small** (518 items, 8.4k metadata values): at this
      scale every plan is a seq scan and nothing shows. Measuring indexes
      needs a larger database: a client copy or a synthetic multiplication of
      the demo (e.g. ×200, ~100k items, ~2M `metadatavalue`).

### Index candidates (from a review of `pg_indexes`, 2026-12-05; nothing measured)

- [ ] `relationship`: there is only the unique `(left_id, type_id, right_id)`.
      No index from the `right_id` side, and the Person/OrgUnit/Journal page
      looks up exactly by `right_id` (e.g. a given person's publications).
      Candidate: `(right_id, type_id)`, possibly with `right_place`.
- [ ] `resourcepolicy`: there are separate indexes on `dspace_object`,
      `action_id`, `epersongroup_id`. The visibility check is always the triple
      `dspace_object + action_id = 0 + Anonymous group` → candidate: compound
      `(dspace_object, action_id, epersongroup_id)` or partial
      `WHERE action_id = 0`.
- [ ] `metadatavalue`: there is `(dspace_object_id)` and
      `(metadata_field_id, dspace_object_id)`. For reading a whole item
      in order, check `(dspace_object_id, metadata_field_id, place)`
      (covering, no sort). For the `dspace.customurl` lookup by value:
      a partial index on `text_value` for that one field.
- [ ] `item.last_modified`: no index. Needed if "recently added"
      or the cache generation counter (`max(last_modified)`) come from the
      database rather than from Solr.
- [ ] `handle`: two identical indexes on `handle` (`handle_handle_key`
      and `handle_handle_idx`). Not our business, but worth reporting upstream.

### Rules for our own indexes in the DSpace database

- [ ] Name prefix `turbo_`, so as not to collide with future DSpace Flyway
      migrations. Flyway checks the checksums of its own migrations, not
      foreign indexes, but a name could collide.
      **[to verify]** whether `dspace database migrate` breaks anything.
- [ ] `CREATE INDEX CONCURRENTLY`, an idempotent script (`IF NOT EXISTS`),
      run when deploying turbo. The `dspace_turbo` role is read-only, so
      the indexes are created by the database owner (`dspace`).
- [ ] Every index with a before/after measurement in this file or in the README.

### Solr over a Unix socket

- [ ] Measure the TCP overhead (docker network, keep-alive) vs the Solr query
      time. If worth it: `jetty-unixdomain-server-10.0.22.jar` + connector XML
      in the `dspace-solr` image, socket on a volume, `httpx` with `uds=`.
      The DSpace backend stays on TCP. Details in the spec, chapter 2.

## Full-page cache

Details in `docs/specification.md`, chapter 9.

- [ ] Full-page cache middleware/decorator for anonymous users (described in
      the spec).
- [ ] Measure cache hits (header `X-Turbo-Cache: hit|miss`).
- [ ] Possibly a microcache in Caddy in front of turbo (1–5 s) in case of a
      traffic spike (a bot, a link from social media).
