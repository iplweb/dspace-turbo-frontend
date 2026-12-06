# Benchmark: dspace-turbo-frontend vs dspace-angular on ~49,000 items

The data is the DSpace 10 demo data (DSpace-Labs AIP files: 487 archived
items, entities, relationships, files) multiplied ×100 with `scale.sql`:
48,700 archived items, 712,000 metadata values, 74,100 relationships,
22,000 bitstreams, 280 MB database. Both frontends read the same DSpace 10.1
backend (REST, Solr, PostgreSQL 17) on one machine.

## What is measured

**Time to content in a browser** (`browser.py`, Playwright Chromium, headless).
For each page: a fresh browser context (empty browser cache) per load, the time
from the start of navigation until a known text of the page content (the item
title, the first search hit, the first browse entry) is *visible*, then the
number of requests and bytes transferred until the network is idle. One
warm-up load, then the median of 5. Pages and texts: `pages.json`.

**Server throughput** (`throughput.sh`, ApacheBench, gzip): requests per
second and median / 95th percentile latency for single URLs, 1 and 8
concurrent clients. dspace-angular is measured with a browser User-Agent (its
default server-side render cache, `cache.serverSide.botCache`, serves only
bots; `anonymousCache` is off by default) and separately with a Googlebot
User-Agent (bot cache). dspace-turbo-frontend is measured with its page cache
(the default) and with `TURBO_CACHE=0`. dspace-angular renders search and
browse pages in the browser only (the server sends an empty 1 KB shell), so
those are compared in the browser test only.

## Results (6 December 2026)

### Time to content in a browser (median of 5, cold browser cache)

| Page | turbo | angular | turbo requests / KB | angular requests / KB |
|---|---:|---:|---:|---:|
| Home page | **27 ms** | 443 ms | 42 / 94 | 56 / 1,426 |
| Item page | **23 ms** | 436 ms | 4 / 62 | 57 / 1,278 |
| Person (190 publications) | **24 ms** | 392 ms | 2 / 57 | 86 / 1,204 |
| Search "dengue" (11,300 hits) | **26 ms** | 1144 ms | 2 / 56 | 85 / 1,227 |
| Search, all items, page 40 | **24 ms** | 992 ms | 8 / 59 | 86 / 1,420 |
| Search, subject facet (800 hits) | **27 ms** | 1001 ms | 22 / 64 | 84 / 1,359 |
| Browse by title, page 50 | **22 ms** | 938 ms | 2 / 56 | 55 / 1,167 |
| Browse by author, page 20 | **23 ms** | 919 ms | 2 / 55 | 54 / 1,267 |

Second run on warm servers (each gunicorn worker had served the pages once).
Raw data: `results/browser.json`.

### Server throughput (ApacheBench, requests/s, median latency)

| Frontend | Home c=1 | Home c=8 | Item c=1 | Item c=8 | Person c=1 | Person c=8 | Search c=1 | Search c=8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| turbo (page cache) | 2,449/s · 0 ms | 9,575/s · 1 ms | 688/s · 1 ms | 2,444/s · 3 ms | 662/s · 1 ms | 2,051/s · 4 ms | 2,537/s · 0 ms | 11,197/s · 1 ms |
| turbo, TURBO_CACHE=0 | 228/s · 4 ms | 860/s · 9 ms | 85/s · 11 ms | 294/s · 27 ms | 45/s · 21 ms | 164/s · 47 ms | 204/s · 5 ms | 760/s · 10 ms |
| angular SSR (browser UA) | 4/s · 235 ms | 8/s · 799 ms | 4/s · 261 ms | 7/s · 1217 ms | 4/s · 253 ms | 7/s · 1194 ms | n/a (rendered in browser) | n/a (rendered in browser) |
| angular SSR bot cache (Googlebot UA) | 133/s · 7 ms | 675/s · 11 ms | 133/s · 7 ms | 739/s · 10 ms | 130/s · 7 ms | 687/s · 11 ms | n/a (rendered in browser) | n/a (rendered in browser) |

No errors (non-2xx or connection failures) in any run.

## Caveats

- One machine (32 threads, 60 GB RAM) for everything, no network latency:
  real users add round trips, which hurts the frontend with more requests.
- Data copies share titles (with a " · #k" suffix), authors and files; Solr
  and PostgreSQL see 100 times the rows, but not 100 times the variety.
- dspace-angular 10.1 production build (2 SSR instances) and dspace-turbo-frontend
  under gunicorn (4 sync workers), both with default settings.
- The browser test measures *content visible*, not every image loaded.
- The first run found two problems in dspace-turbo-frontend, fixed before the
  numbers above (commit "Szybsza strona główna…"): the home page sorted all
  items by `item.last_modified` in SQL (~135 ms at 49,000 items; now Solr,
  like Angular's "recent submissions", and page-cached), and HTTP connections
  to Solr/REST were dropped after 5 s idle while a new connection to Jetty
  costs 25–50 ms (keep-alive is now 60 s).
- dspace-turbo-frontend's page cache here is per gunicorn worker (local
  memory); use Redis (`TURBO_CACHE_URL`) in production so workers share it.
- Throughput runs were made while other work ran on the machine (load 7–8 on
  32 threads); absolute numbers vary by ±10–20 % between runs.
- dspace-angular's rate limiter (`ui.rateLimiter`, 500 requests/minute per IP)
  is raised in `compose.yml`; with the default it answers 429 to a benchmark
  run from one address.

## Reproduce

```bash
# 1. stack (same images as dspace-iplweb, own volumes/ports)
cat > /tmp/bench.env <<ENV
BENCH_PASSWORD=$(openssl rand -hex 16)
BENCH_PUBLIC_URL=http://<host>:8098
BENCH_BIND=<host ip>
ENV
docker compose -p turbo-bench -f bench/compose.yml --env-file /tmp/bench.env up -d db
# 2. data: restore a pg_dump of a DSpace 10 database with demo content, scale it
docker exec -i turbo-bench-db-1 pg_restore -U dspace -d dspace --no-owner < demo.dump
docker exec -i turbo-bench-db-1 psql -U dspace -d dspace -v copies=100 < bench/scale.sql
#    (copy the source assetstore into the turbo-bench_assetstore volume for files)
docker compose -p turbo-bench -f bench/compose.yml --env-file /tmp/bench.env up -d
docker exec turbo-bench-backend-1 /dspace/bin/dspace index-discovery -b
# 3. dspace-turbo-frontend on the bench database (read-only role)
docker exec -i turbo-bench-db-1 psql -v haslo=<password> -U dspace -d dspace < sql/rola_turbo.sql
#    .env: DSPACE_DB_PORT=54398, DSPACE_SOLR_URL=http://127.0.0.1:8984/solr,
#          DSPACE_REST_URL=http://127.0.0.1:8085/server, TURBO_PANEL_URL=http://<host>:8098
uv run --env-file <env> gunicorn turbo_site.wsgi -w 4 -b <host ip>:8097
# 4. measure
uv run --with playwright python bench/browser.py --turbo http://<host>:8097 \
    --angular http://<host>:8098 --pages bench/pages.json --out bench/results/browser.json
bench/throughput.sh http://<host>:8097 turbo /items/<uuid> > bench/results/throughput-turbo.tsv
```

The Angular UI must be opened under the address in `BENCH_PUBLIC_URL`
(REST CORS is bound to it); `localhost` does not work.

Raw results: `results/`.
