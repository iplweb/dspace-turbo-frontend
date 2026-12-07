# PostgreSQL profile for Turbo (2026-12-05)

What the database does when Turbo serves pages, which indexes are missing, and
whether denormalization pays off. Result: **4 indexes** (`sql/turbo_indeksy.sql`)
and **3 query fixes in Turbo** (described below, not yet deployed). Matview
rejected.

> **Correction (2026-12-06).** The demo database comes from the demo7 dump, which
> ran the DSpace entity migration in May 2018, before the
> `relationship_by_left_id_idx` and `relationship_by_right_id_idx` indexes were
> added to it (March 2019). The "before" measurements for relationship queries
> (`SQL_RELACJE`, fingerprint, related items) were therefore taken on a schema
> **without indexes that a normal DSpace installation has**. Index 1 is not an
> extra Turbo index, but a re-creation of the missing DSpace indexes (under
> their names, `IF NOT EXISTS`). The Turbo query fixes (fingerprint without
> `or`, the related-items limit in SQL) remain valid, but their gain on a normal
> installation is smaller than in the table. The other indexes (2–4) concern
> tables where the demo database does not differ from the DSpace schema. The
> report to DSpace (an index on `right_id`) was rejected after review: DSpace
> has it.

## Method

- A copy of the demo database (`pg_dump` from `dspace-iplweb-db-1`,
  PostgreSQL 17) in a throwaway `postgres:17` container with
  `pg_stat_statements` (`track_planning = on`). The shared demo database was
  not changed.
- Turbo (gunicorn, `dspace_turbo` role, statistics disabled) pointed at the
  copy. Run: all 487 public items (`/items/…` and `/full`), searches with
  filters, `/browse/*`, `/home`, `/handle/…`.
- **A ×100 scaled variant**, because the demo (518 items) fits in a few pages
  of memory and every plan is good. Every item with its bundles, files,
  metadata, policies, relationships and handle was copied 99 times;
  relationships link copies within the same "repository copy". In addition, a
  "star" person (Simmons, Cameron) got relationships from all copies of their
  publications: **19,000 publications**. Finally, `dspace.customurl` for every
  item (the demo has none).

  | | demo | ×100 |
  |---|---|---|
  | item | 518 | 51,800 |
  | metadatavalue | 8,389 | 741,088 (+51,800 custom URL) |
  | resourcepolicy | 1,335 | 122,808 |
  | relationship | 741 | 92,910 |
  | bitstream | 516 | 24,474 |
  | handle | 1,141 | 49,354 |

  This is still a small installation (large repositories have millions of
  metadata values), but it is enough to show full table scans.
- Numbers: client-side median (psycopg, `dspace_turbo` role), 60
  random items, 3 repetitions after warm-up. Script:
  `scratchpad/profil/bench.py` (outside the repo).

## On the demo: everything is fast

A run over all demo items: on average 0.05–0.23 ms per query, the whole item
page ~1.5 ms of database time (8 queries). On data of this size there is
nothing to optimize — hence the scaling.

## On ×100: results before and after

"Before" = the DSpace schema unchanged. "After" = the indexes from
`sql/turbo_indeksy.sql`.

| Query (Turbo function) | Before | After | Notes |
|---|---|---|---|
| `SQL_ODCISK`, ordinary item | 10.3 ms | 7.2 ms | **on every request, including cache hits** |
| `SQL_ODCISK` rewritten (proposal 1) | 2.7 ms | **0.19 ms** | |
| `SQL_ODCISK` rewritten, person with 19k relationships | 3.0 ms | 1.2 ms | |
| `SQL_RELACJE`, ordinary item | 2.6 ms | **0.07 ms** | index 1 |
| `wczytaj_rekord` (8 queries), ordinary item | 6.0 ms | 3.3 ms | the rest is planning, see proposal 3 |
| `ostatnie_rekordy(60)` (`/home`) | **141 ms** | **2.2 ms** | indexes 2 and 3 |
| custom URL with a constant field number | 1.9 ms | **0.06 ms** | index 4 + proposal 3 |
| custom URL current (field number from a subquery) | 2.0 ms | 2.1 ms | the partial index does not work |
| `wczytaj_rekord`, person with 19k relationships | 476 ms | 472 ms | **proposal 2** |
| related items in one SQL (proposal 2), same person | 25 ms | 23 ms | |
| `stan_rekordu`, `skroty_rekordow(20)`, `SQL_PLIKI` | 0.2 / 1.9 / 1.5 ms | unchanged | `SQL_PLIKI`: 1.15 ms planning, 0.04 ms execution |

Item page from the cache (gunicorn, ×100, indexes created, fingerprint still
the old one): **8 ms** instead of 1 ms on the demo — almost all of that time is
the fingerprint.

## Item page loader: prepared statements and one JSON query (2026-12-07)

**Correction to proposal 3 below.** `server_side_binding: True` alone does
**not** prepare anything: Django passes `prepare_threshold=None` to psycopg
unless `OPTIONS` sets it, so every query was still planned on every
execution. Now `OPTIONS["prepare_threshold"]` is 5 (`TURBO_DB_PREPARE_THRESHOLD`,
`off` disables it, e.g. behind PgBouncer in transaction mode).

**One query.** `wczytaj_rekord` ran 9 queries (basics, metadata, files,
relations, related items' states and metadata, collections, community path,
versions). With `TURBO_REKORD_SQL=json` (default) it runs one: the basics as
columns, the rest as one JSON document of row arrays in the same order
(`ORDER BY` inside `json_agg`), parsed with `orjson` and turned into the
`Rekord` by the same Python code as before (metadata filter, related item
summaries, groups). Visibility uses the same `widocznosc.py` fragments.
`TURBO_REKORD_SQL=wiersze` keeps the separate queries.
`tests/test_rekord_json.py` checks that both give equal `Rekord` objects
(`==` and `repr`) for all 518 demo items × 5 languages × 3 DSpace locale
configurations, plus edge cases the demo lacks (embargo, restricted files,
security levels, versions …) in a rolled-back transaction.

Measured on the demo stack (bequiet, one process, cache and statistics off,
`bench/rekord_rozklad.py`, n=1000 after 50 warm-up runs, load 1.9–2.8 of 32).
Publication `0157eef4-…` / person with 190 publications `b1b2c768-…` /
item with a file `88f120ef-…`, median (p90) in ms:

| Variant | `wczytaj_rekord` | whole request (Django test client) |
|---|---|---|
| 9 queries, not prepared (before) | 5.39 (5.86) / 5.51 (6.04) / 5.30 (5.39) | 8.13 / 8.11 / 7.33 |
| 9 queries, prepared | 1.64 (1.93) / 2.01 (2.27) / 1.31 (1.56) | 3.75 / 3.67 / 3.02 |
| 1 JSON query, not prepared | 3.93 (4.32) / 4.31 (4.47) / 3.62 (3.70) | 6.62 / 6.36 / 5.67 |
| **1 JSON query, prepared (now)** | **0.94 (1.08) / 1.56 (1.57) / 0.80 (0.83)** | **3.04 / 2.95 / 2.18** |

Where the time went (publication, medians):

- Before: `cursor.execute` 4.83 ms of 5.39 — of that, server planning
  ~2.2 ms (`EXPLAIN` of the same 9 queries) and execution ~0.96 ms, the rest is
  9 round trips through Django's cursor and libpq. Converting rows
  (`fetchall`) 0.04 ms, building the record in Python 0.30 ms. Python was
  never the bottleneck; planning and round trips were.
- Now: one round trip, `execute` 0.75 ms ≈ the server's execution time
  (0.79 ms), `fetchall` 0.01 ms, parsing the JSON (`orjson`, 14 KB, 12 µs;
  `json.loads` 25 µs) and building the record 0.17 ms. For the person, the
  related items' visibility and window functions dominate (1.24 ms of server
  execution).
- The rest of an uncached request (~2.1 ms) is outside `wczytaj_rekord`:
  middleware, the custom-URL/fingerprint queries, Signposting from the
  database, meta tags and the template.

gunicorn, 4 sync workers, `TURBO_CACHE=0`, `TURBO_STATYSTYKI=0`,
`ab -n 2000`, requests/s (median ms):

| Variant | publication c=1 | publication c=8 | person c=1 | person c=8 |
|---|---|---|---|---|
| 9 queries, not prepared (before) | 122 (8) | 425 (18) | 125 (8) | 446 (18) |
| 9 queries, prepared | 253 (4) | 917 (9) | 278 (3) | 1028 (8) |
| 1 JSON query, not prepared | 145 (7) | 513 (15) | 147 (7) | 527 (15) |
| **1 JSON query, prepared (now)** | **309 (3)** | **1118 (7)** | **315 (3)** | **1162 (7)** |

Of the ×2.5 gain, prepared statements give most (×2.1, also for every other
query of the page); the single JSON query adds ~20 % on top.

**Crawler load** ("jak robot": all 487 public items once each in random
order, 5 passes, Googlebot UA; gunicorn with 32 sync workers, page cache in
Redis flushed before every pass, so all requests are misses;
`TURBO_STATYSTYKI=0`). Totals over 5 passes, median ms / requests/s:

| Variant | c=1 | c=8 | c=32 |
|---|---|---|---|
| main (9 queries, not prepared) | 10.40 / 85 | 16.78 / 447 | 37.83 / 810 |
| 1 JSON query, not prepared | 10.70 / 84 | 16.75 / 467 | 39.85 / 775 |
| 9 queries, prepared | 6.02 / 131 | 11.01 / 713 | 28.36 / 1070 |
| **1 JSON query, prepared (now)** | **5.28 / 142** | **10.14 / 769** | **26.73 / 1128** |

Over many different items the JSON query alone gains nothing: unprepared, it
is planned whole every time, while the separate queries skip the related
items' queries when an item has no relations. Prepared, it is 5–8 % faster
than the separate queries. p99 at c=1 (~80 ms in every variant) is the first
requests of each of the 32 workers.

## Indexes (recommended, `sql/turbo_indeksy.sql`)

Sizes at ×100; the write cost applies to DSpace, because it is what writes to
the database.

1. **The missing DSpace indexes `relationship_by_left_id_idx` and
   `relationship_by_right_id_idx`** (see the correction at the top). Originally
   proposed: `turbo_relationship_right` on `relationship (right_id, type_id)`,
   1.9 MB. DSpace has only `u_constraint (left_id, type_id, right_id)`, so
   every `right_id = X` (a person's publications, an org unit's people) scans
   the whole table. With the index, `left_id = X or right_id = X` goes through
   a BitmapOr on two indexes. `type_id` in second place, because DSpace looks
   up relationships by (right item, type) — the backend benefits too. Cost: one
   entry per relationship; relationships change rarely.
2. **`turbo_resourcepolicy_read` on `resourcepolicy (dspace_object,
   epersongroup_id) include (start_date, end_date) where action_id = 0`**,
   5.5 MB (the existing `resourcepolicy_object`: 8.4 MB). It covers Turbo's
   whole visibility test (`exists … action_id = 0 and anonymous group and
   dates`): index-only scan, `Heap Fetches: 0`. Without it, with many objects
   at once (the recent list), the planner hashes **all** READ policies (97k
   rows) on every query. Cost: only when READ policies change.
3. **`turbo_item_last_modified` on `item (last_modified)`**, 0.4 MB. Without
   it, `/home` sorts all items. Together with 2: 141 ms → 2.2 ms.
   Cost: an update on every item change, but `item` has one row per item.
4. **`turbo_metadatavalue_customurl`** — partial on `metadatavalue
   (text_value) where metadata_field_id = <dspace.customurl>`, 0.4 MB for
   51.8k addresses. The field number depends on the installation; the file
   builds the statement via `\gexec`. Create it only when the installation
   uses custom URLs. **Works only with proposal 3** (a constant in the SQL
   instead of a subquery).

The file is idempotent (`IF NOT EXISTS`), `CONCURRENTLY` (does not block DSpace
writes), and is run by the database owner. Checked by running it twice on the
copy; all indexes are `indisvalid`.

## Fixes in Turbo queries (to do in the code)

**1. `SQL_ODCISK` (`turbo/rekord.py`): `or` kills the indexes.**
The planner executes `r.dspace_object = i.uuid or r.dspace_object in (subquery)`
as a filter on a scan of **all** policies (in primary key order, 123k rows,
~1950 blocks), despite the `resourcepolicy_object` index. The same with
`r.left_id = i.uuid or r.right_id = i.uuid` without index 1. The fingerprint
is computed on every request, including cache hits, so this is the most
important fix. Replacement (same semantics, measured):

```sql
select i.last_modified,
 (select md5(coalesce(string_agg(concat_ws(':', r.policy_id, r.action_id,
         r.epersongroup_id, r.start_date, r.end_date), ',' order by r.policy_id), ''))
    from resourcepolicy r
   where r.dspace_object = any (array(
           select i.uuid
           union all
           select bb.bitstream_id from item2bundle ib
             join bundle2bitstream bb on bb.bundle_id = ib.bundle_id
            where ib.item_id = i.uuid))),
 (select count(*) || ':' || coalesce(max(id), 0) from (
     select r.id from relationship r where r.left_id = i.uuid
     union all
     select r.id from relationship r
      where r.right_id = i.uuid and r.left_id <> i.uuid) x)
from item i where i.uuid = %(uuid)s
```

10.3 ms → 0.19 ms (with index 1). It helps without index 1 too (2.7 ms).

**2. `_powiazania` fetches summaries of all related items, shows 25.**
`skroty_rekordow` gets every related item (19k for the star person): the
states of 19k items (50 ms), the metadata of 19k items (156 ms), assembly in
Python — in total ~470 ms per person page, growing linearly with the number of
publications. Proposal: one query computes visibility, the count and the first
25 per group on the database side, and `skroty_rekordow` gets only those ≤25 ×
number of groups:

```sql
with anonim as (… GRUPY_ANONIMA …),
rel as (
  select rt.leftward_type etykieta, r.right_id inny, r.left_place miejsce
    from relationship r join relationship_type rt on rt.id = r.type_id
   where r.left_id = %(uuid)s
  union all
  select rt.rightward_type, r.left_id, r.right_place
    from relationship r join relationship_type rt on rt.id = r.type_id
   where r.right_id = %(uuid)s and r.left_id <> %(uuid)s),
widoczne as (
  select rel.*, row_number() over (partition by etykieta order by miejsce) nr,
         count(*) over (partition by etykieta) razem
    from rel join item i on i.uuid = rel.inny
   where <stan_rekordu_sql('i') = 'publiczny'>)
select etykieta, inny, razem from widoczne where nr <= 25
```

23 ms + summaries of 25–50 items (~2 ms) instead of ~470 ms. Note for
deployment: `union all` over both sides assumes an item is not in a
relationship with itself (hence `left_id <> uuid`), like the current `or`. The
"place" order takes `left_place`/`right_place`, like the current code.

**3. Planning: as much as execution.** Django with psycopg3 binds parameters
client-side by default, so every query is planned from scratch, and Turbo's
queries are long: `id_pola(…)` inlines a subquery for the field number,
`GRUPY_ANONIMA` inlines a union several times. From `pg_stat_statements` (150
item pages, ×100): **1364 ms of planning against 4957 ms of execution**, of
which ~3800 ms is the old fingerprint — after fix 1, planning would exceed
execution. Example `SQL_PLIKI`: plan 1.15 ms, execution 0.04 ms. Two
independent fixes:
- resolve metadata field numbers (and the UUID of the Anonymous group) once per
  process and put them into the SQL as constants (the field registry changes
  only when the metadata schema changes) — shorter plans, and a prerequisite
  for index 4;
- in `DATABASES["default"]["OPTIONS"]` enable `"server_side_binding": True`
  (Django ≥ 4.2 with psycopg3): psycopg prepares the query after 5 executions
  on a connection and stops planning it. Requires persistent connections
  (`CONN_MAX_AGE`), no PgBouncer in transaction mode. **Not enough on its
  own:** Django also needs `"prepare_threshold": 5`, otherwise it passes
  `None` and nothing is prepared (fixed 2026-12-07, see "Item page loader"
  above).

## Rejected

- **Matview / visibility table** (`turbo_rekord_publiczny`: UUIDs of public
  items). Measured: the star person's related items 35 → 21 ms, ordinary pages
  no gain (the visibility test with index 2 is an index-only scan, fractions of
  a ms). Cost: a refresh takes 34–190 ms at 52k items and grows with the
  database; Turbo has a read-only role, so the refresh would have to be a cron
  job with the owner role, or triggers on `resourcepolicy`/`item` (DSpace
  writes policies in bulk; a trigger slows its writes). An embargo ends at
  midnight without any write to the database, so the matview would need a daily
  refresh anyway. A stale matview = restricted content publicly visible. The
  gain does not justify the risk.
- **`resourcepolicy (dspace_object, action_id, epersongroup_id)`** (candidate
  from TODO). It works (`/home` 13.9 ms), but index 2 does the same better
  (0.47 ms, index-only) and is smaller.
- **`metadatavalue (dspace_object_id, metadata_field_id, place)`** (candidate
  from TODO). Item metadata goes through the existing `metadatavalue_object` in
  a fraction of a ms (a few to a few dozen rows per object). `metadatavalue` is
  DSpace's most frequently written table — another index is a cost on every
  edit, with no gain.
- **An index `(metadata_field_id, md5(text_value))` for custom URL.** Works
  without changes in Turbo, but covers all of `metadatavalue` (5.8 MB here,
  hundreds of MB on a large database) and is updated on every metadata value.
  The partial one (index 4) takes 0.4 MB.

## Side note: duplicate indexes in the DSpace schema

Same columns, separate indexes (every write updates all of them):
`item`, `bitstream`, `bundle`, `collection`, `community`, `eperson`,
`epersongroup` have **three** identical indexes on `uuid`
(`*_pkey`, `*_id_unique`, `*_uuid_key`); two each: `handle.handle`,
`doi.doi`, `eperson.email`, `entity_type.label`, `cwf_workflowitem.item_id`,
`cwf_in_progress_user (workflowitem_id, user_id)`, `relationship_type`.
This is the DSpace schema (Flyway migrations), so Turbo does not touch them;
to report upstream, or for a deliberate decision in our own deployment.

## What was not measured

- Search and browse queries on the database side at ×100: the UUIDs come
  from the shared stack's Solr, and the copied items are not in the Solr index.
  On the database side the lists do the same as `skroty_rekordow` (1.9 ms for
  20 items at ×100) — a fixed number of queries that does not grow with the
  size of the database.
- A real, large production database — the distribution (how many
  relationships, how many files per item, how many policies) may differ from
  the demo copies. Repeat before deployment: the same script on a production
  copy.
