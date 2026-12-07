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
(the default; without `TURBO_CACHE_URL` each worker keeps its own copy in
memory), with the cache in memcached shared by all workers
(`TURBO_CACHE_URL=memcached://…`, the production setting), with
`TURBO_CACHE=0`, and with 4 and 32 gunicorn workers. dspace-angular renders
search and browse pages in the browser only (the server sends an empty 1 KB
shell), so those are compared in the browser test only.

**Like a crawler** (`robot.py`): every public item once, in random order,
with an empty page cache (memcached flushed before the run), Googlebot
User-Agent, `Accept-Encoding: br, gzip`. Crawlers (search engines, AI
bots, aggregators) visit thousands of different items once each, so almost
every request misses the cache. The item list comes from the bench database
(48,700 canonical item URLs); dspace-angular was given a random sample of
2,000 of them, because the full list would take about three hours.

## Results (7 December 2026, commit 08307d2)

Measured on the same stack and data as on 6 December (the numbers from then
are in brackets). Since then dspace-turbo-frontend gained Jinja2 templates, a
page cache that stores ready compressed bytes, prepared statements, the item
page in one SQL query returning JSON, Signposting from the database, and
appearance themes, layouts and plugins. Load (1-minute average, 32 threads)
at the start of the runs: 1.2–6.4 (`results/loads.txt`).

### Time to content in a browser (median of 5, cold browser cache)

| Page | turbo | angular | turbo requests / KB | angular requests / KB |
|---|---:|---:|---:|---:|
| Home page | **43 ms** (27) | 396 ms (443) | 13 / 74 | 56 / 1,348 |
| Item page | **47 ms** (23) | 399 ms (436) | 4 / 73 | 58 / 1,169 |
| Person (190 publications) | **43 ms** (24) | 476 ms (392) | 2 / 68 | 86 / 1,349 |
| Search "dengue" (11,300 hits) | **52 ms** (26) | 1042 ms (1144) | 2 / 70 | 85 / 1,392 |
| Search, all items, page 40 | **52 ms** (24) | 924 ms (992) | 8 / 73 | 86 / 1,214 |
| Search, subject facet (800 hits) | **56 ms** (27) | 955 ms (1001) | 22 / 76 | 84 / 1,408 |
| Browse by title, page 50 | **47 ms** (22) | 914 ms (938) | 2 / 67 | 55 / 1,124 |
| Browse by author, page 20 | **43 ms** (23) | 941 ms (919) | 2 / 67 | 54 / 1,291 |

Second run on warm servers (each gunicorn worker had served the pages once).
Raw data: `results/browser.json`.

**Turbo is slower in the browser than on 6 December (43–56 ms instead of
22–27 ms).** The server is not the cause: the HTML arrives 2–3 ms after
navigation starts (cache hit). Most of the difference is the test
environment: commit 6f33197, the code measured on 6 December, started on the
same database and loaded by the same Playwright Chromium (159) today, shows
the content after 35–36 ms (person and item page, median of 6). The rest,
about 7 ms, is the heavier page: the appearance theme's CSS is inlined
(47 KB) and the HTML of the person page grew from 17 KB to 70 KB
uncompressed (18 KB compressed), so the browser spends longer on parsing and
style before the first paint (DOMContentLoaded ~34 ms instead of ~30 ms).

### Server throughput (ApacheBench, requests/s, median latency)

dspace-turbo-frontend: 5,000 requests per run after a warm-up of 2,000
requests at 32 clients per URL (so every worker has the page), two runs,
the mean is shown (both runs are in the TSV files; they differ by up to 10 %).
dspace-angular: 400 requests per run, as on 6 December (at 4–8 requests/s a
5,000-request run would take 20 minutes per URL).

| Frontend | Home c=1 | Home c=8 | Item c=1 | Item c=8 | Person c=1 | Person c=8 | Search c=1 | Search c=8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| turbo, page cache per worker (4 workers) | 2,384/s · 0 ms | 10,310/s · 1 ms | 1,830/s · 1 ms | 8,450/s · 1 ms | 1,823/s · 1 ms | 8,148/s · 1 ms | 4,036/s · 0 ms | 17,455/s · 0 ms |
| *6 December* | *2,449/s* | *9,575/s* | *688/s* | *2,444/s* | *662/s* | *2,051/s* | *2,537/s* | *11,197/s* |
| turbo, page cache in memcached (4 workers) | 1,707/s · 1 ms | 6,663/s · 1 ms | 1,438/s · 1 ms | 6,074/s · 1 ms | 1,467/s · 1 ms | 6,176/s · 1 ms | 2,282/s · 0 ms | 8,822/s · 1 ms |
| turbo, page cache per worker, 32 workers | 1,458/s · 1 ms | 9,789/s · 1 ms | 1,163/s · 1 ms | 8,536/s · 1 ms | 1,137/s · 1 ms | 8,525/s · 1 ms | 2,226/s · 0 ms | 16,473/s · 0 ms |
| turbo, memcached, 32 workers | 1,019/s · 1 ms | 7,052/s · 1 ms | 887/s · 1 ms | 6,386/s · 1 ms | 888/s · 1 ms | 6,498/s · 1 ms | 1,381/s · 1 ms | 9,481/s · 1 ms |
| turbo, TURBO_CACHE=0 (4 workers) | 165/s · 6 ms | 607/s · 13 ms | 325/s · 3 ms | 1,209/s · 7 ms | 259/s · 4 ms | 964/s · 8 ms | 139/s · 7 ms | 504/s · 16 ms |
| *6 December* | *228/s* | *860/s* | *85/s* | *294/s* | *45/s* | *164/s* | *204/s* | *760/s* |
| angular SSR (browser UA) | 4/s · 221 ms | 9/s · 904 ms | 4/s · 245 ms | 7/s · 1052 ms | 4/s · 238 ms | 7/s · 1073 ms | n/a (rendered in browser) | n/a (rendered in browser) |
| angular SSR bot cache (Googlebot UA) | 139/s · 7 ms | 771/s · 10 ms | 142/s · 7 ms | 769/s · 10 ms | 138/s · 7 ms | 720/s · 11 ms | n/a (rendered in browser) | n/a (rendered in browser) |

No errors (non-2xx or connection failures) in any run. Raw data:
`results/throughput-*.tsv`.

- Item and person pages without the cache are 4–6 times faster than on
  6 December (one prepared SQL query returning JSON instead of several
  queries). A cache hit is 3–4 times faster (ready compressed bytes, no
  gzip on every hit).
- **The home page and search without the cache got slower** (home 860 → 607/s,
  search 760 → 504/s at c=8): these pages now carry the theme layout,
  sections and plugin slots. With the cache (the default) they are faster
  than before.
- 8 clients cannot keep 32 workers busy; at c=1 32 workers are even slower
  than 4 (not investigated).
  With 32 clients, item page, 5,000 requests (`results/throughput-c32.tsv`):

| Item page, 32 clients | 4 workers | 32 workers |
|---|---:|---:|
| page cache per worker | 8,471/s · 4 ms | 17,300/s · 2 ms |
| page cache in memcached | 5,956/s · 5 ms | 14,656/s · 2 ms |
| TURBO_CACHE=0 | 1,203/s · 26 ms | 4,328/s · 7 ms |

### Like a crawler: every item once, empty cache

| | items | clients | requests/s | median | 95th pct. | errors |
|---|---:|---:|---:|---:|---:|---:|
| turbo, memcached, 4 workers | all 48,700 | 8 | **721** | 11 ms | 12 ms | 0 |
| turbo, memcached, 32 workers | all 48,700 | 32 | **1,159** | 27 ms | 33 ms | 0 |
| turbo, memcached, 4 workers | sample of 2,000, 3 runs | 8 | 704 | 11 ms | 12 ms | 0 |
| angular SSR, Googlebot UA | sample of 2,000 | 8 | 4.5 | 1,807 ms | 2,960 ms | 4 |

Every Turbo response was a cache miss (`X-Turbo-Cache: miss`). For
dspace-angular the bot cache does not help a crawler that asks for each page
once; 4 of 2,000 connections were closed before the end of the response
(`incomplete chunked read`). Turbo reads all 48,700 items in 68 s (4 workers);
dspace-angular would need about 3 hours. Raw data: `results/robot.tsv`.

## Rust engine in front of Turbo (7 December 2026, commit 626e420)

`silnik-rust/` is an optional HTTP server in Rust that sits in front of
gunicorn. It serves item and entity pages straight from the page cache
(Redis or memcached; it cannot read the per-process cache, so it needs a
shared one) and Signposting from the database; everything else, and every
cache miss, it passes to Python unchanged. Same stack, data and pages as the
runs above; the cache is memcached 1.6 in Docker, `TURBO_STATYSTYKI=0`.
Each variant was measured with the current code both without the engine
("Python alone", gunicorn answers directly) and with it ("engine + Python",
the same gunicorn behind the engine, `TURBO_SILNIK_POLACZENIA=4`), two runs
each, the mean is shown; ApacheBench as above (5,000 requests after a
warm-up of 2,000 at 32 clients, Chrome User-Agent, `Accept-Encoding: gzip`,
no keep-alive). The engine serves the same 20,515 gzip bytes as Python.
Load (1-minute average, 32 threads) at the start of the runs: 1.3–7.6
(`results/loads.txt`).

**Throughput, requests/s** (median latency: under 1 ms for every engine hit,
ab rounds to whole ms):

| | Home c=1 | Home c=8 | Item c=1 | Item c=8 | Person c=1 | Person c=8 | Search c=1 | Search c=8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Python alone, memcached, 4 workers | 1,926 | 7,234 | 1,835 | 6,701 | 1,818 | 6,583 | 2,509 | 9,731 |
| engine + Python, memcached, 4 workers | 1,774 | 6,757 | **8,430** | **39,760** | **7,590** | **38,939** | 2,192 | 8,826 |
| Python alone, memcached, 32 workers | 1,386 | 7,828 | 1,380 | 7,412 | 1,354 | 7,314 | 1,692 | 9,474 |
| engine + Python, memcached, 32 workers | 1,024 | 6,694 | **8,472** | **39,820** | **7,993** | **39,018** | 1,316 | 8,434 |

Item page, 32 clients (`results/throughput-engine-c32.tsv`):

| | 4 workers | 32 workers |
|---|---:|---:|
| Python alone, memcached | 6,556/s · 5 ms | 15,189/s · 2 ms |
| engine + Python, memcached | **40,068/s · 1 ms** | **39,756/s · 1 ms** |

- An item page from the cache: about 6 times the requests per second of
  Python with 4 workers at 8 clients (39,760 vs 6,701/s), and with 4
  workers the engine does more than Python with 32. The engine's own
  limit, about 40,000/s here, is reached already at 8 clients.
- **Pages the engine does not serve itself are slower through it**: home
  and search go engine → gunicorn: 6–9 % fewer requests/s at 8 clients
  and 8–13 % at 1 client with 4 workers; with 32 workers 11–15 % at 8
  clients and 22–26 % at 1 client (home 1,386 → 1,024/s).
- **A cache miss in the engine costs about 0.2 ms**: with the engine reading
  an empty memcached and Python hitting its own entry (the engine computes
  the key, asks memcached, then proxies), the item page takes 0.80 ms per
  request at 1 client instead of 0.59 ms (1,250 vs 1,693/s), 5,484 vs
  6,132/s at 8 clients and 5,363 vs 6,205/s at 32
  (`results/throughput-engine-miss.tsv`).
- Turbo alone with memcached is faster than in the 7 December runs above
  (item page 6,701 vs 6,074/s at c=8): newer code (626e420 vs 08307d2)
  and run-to-run noise; the comparison in this section is between rows
  measured together.

**Like a crawler** (`robot.py`, every one of the 48,700 items once, empty
cache, two runs each; `results/robot.tsv`):

| | workers | clients | requests/s | median | 95th pct. |
|---|---:|---:|---:|---:|---:|
| Python alone, memcached | 4 | 8 | 735 / 724 | 10.8 / 10.9 ms | 12.2 / 12.6 ms |
| engine + Python, memcached | 4 | 8 | 794 / 783 | 10.0 / 10.1 ms | 11.4 / 11.6 ms |
| Python alone, memcached | 32 | 32 | 1,212 / 1,175 | 25.9 / 26.6 ms | 31.7 / 33.1 ms |
| engine + Python, memcached | 32 | 32 | **861 / 730** | 10.8 / 13.9 ms | **153 / 162 ms** |

Every response was a miss, no errors. At 8 clients the run through the
engine was about 8 % faster in both runs (not investigated; the crawler
keeps its connections to the engine open, while gunicorn's sync workers
close every connection). **At 32 clients and 32 workers the engine is
worse: 29–38 % fewer requests/s and a 95th percentile of 150–160 ms
instead of ~32 ms.** The median is lower, so most requests are fast and a
part waits a long time. The same effect is in `silnik-rust/README.md`
(robot at c=32); the cause is not known yet. Until it is, the engine helps
pages that are in the cache and costs a little on everything else.

**Memory (RSS)**: engine 20–21 MB after the ab runs, 14–15 MB after the
crawler runs; gunicorn 0.3 GB with 4 workers, 2.2 GB with 32
(`results/rss-engine.txt`).

Reproduce: Turbo as in step 3 below with
`TURBO_CACHE_URL=memcached://127.0.0.1:11211 TURBO_UFAJ_X_FORWARDED_FOR=1`
on port 8371, then the engine (`silnik-rust/README.md`) with the same
`.env`, `TURBO_SILNIK_PYTHON=http://127.0.0.1:8371`,
`TURBO_SILNIK_ADRES=127.0.0.1:8370`, and `bench/throughput.sh` /
`bench/robot.py` against port 8370.

## Page cache hit: compressed bytes instead of a pickled response (7 December 2026)

Before, a cached page was a pickled `HttpResponse` in Django's cache, and
`GZipMiddleware` compressed it again on **every** hit. Now the page is
compressed once on a miss (Brotli quality 8 and gzip -6) and stored as one
byte string (`turbo/cache.py`, `turbo/magazyn.py`) in Redis or memcached,
spoken to directly, without pickle; a hit only slices out the encoding the
client accepts. Item page `/entities/publication/2f4ec582-…` of the local
DSpace 10.1 demo (not the ×100 bench database), 64.6 KB of HTML,
Redis 7 and memcached 1.6 in Docker on the same machine, load 2–7 on 32
threads, two runs each (both shown where they differ).

**Where a hit's time went** (one process, WSGI app called directly,
`bench/trafienie.py --rozbicie`, ms per request):

| Step | old, Redis | new, Redis | new, memcached |
|---|---:|---:|---:|
| GZipMiddleware (gzip of 64 KB on every hit) | 0.81 | 0.00 | 0.00 |
| Fingerprint SQL (`odcisk_rekordu`) | 0.45 | 0.41 | 0.39 |
| Page from the cache (old: unpickle of all cache values 0.02) | 0.08 | 0.05 | 0.06 |
| Django cache: theme + system alert (2 round trips) | 0.16 | 0.13 | 0.10 |
| **Whole hit, median** | **1.64–1.70** | **0.72–0.80** | **0.66–0.78** |

Without a shared cache (each process its own copy): old LocMemCache
1.40–1.48 ms, new in-process store 0.46–0.62 ms. The fingerprint SQL is
now about 55 % of a hit.

**Throughput**, gunicorn 4 sync workers, `ab -n 5000`, `Accept-Encoding:
br, gzip` (old code answers gzip, new br):

| | c=1 req/s | c=8 req/s | c=8 median | bytes on the wire |
|---|---:|---:|---:|---:|
| old, Redis | 530–535 | 2,043–2,124 | 4 ms | 17,300 (gzip) |
| new, Redis | 1,105–1,125 | 4,112–4,339 | 2 ms | **15,995 (br)** |
| new, memcached | 1,039–1,153 | 3,975–4,381 | 2 ms | **15,995 (br)** |

With `Accept-Encoding: gzip` only, the new code serves 17,249 bytes at the
same speed (Redis 4,243–4,323/s, memcached 4,313–4,371/s at c=8). Redis
and memcached are equal within the noise; memcached was ahead in 5 of 6
single-process medians by ~0.05 ms. A first memcached run lost half its
throughput within a minute: Django's memcached backend disconnects after
every request (thousands of new connections per second, sockets in
TIME_WAIT); `turbo.magazyn.PyMemcacheTrwaly` keeps them open.

**Brotli quality** (one compression, the item page; search/home/browse
pages scale the same way):

| | gzip -6 | br 4 | br 5 | br 6 | br 8 | br 9 | br 10 | br 11 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bytes | 17,244 | 17,602 | 16,281 | 16,137 | 15,988 | 15,971 | 15,086 | 14,840 |
| ms | 0.76 | 0.42 | 0.61 | 0.66 | 0.76 | 4.2 | 16.6 | 36.4 |

Quality 8 costs what gzip costs and is 7 % smaller; 11 saves another 7 % but
adds ~36 ms (49 ms for an 84 KB search page) to every miss, and search pages
miss often (`TURBO_CACHE_BROTLI` sets it). Responses outside the page cache
stay on `GZipMiddleware`: Brotli would be a little cheaper (q5 0.6 ms vs
gzip 0.8 ms), but those pages may carry per-visitor data, and only
`GZipMiddleware` pads the output against BREACH.

Reproduce (Redis/memcached URLs to your servers; `TURBO_STATYSTYKI=0` so the
benchmark does not send view events):

```bash
TURBO_CACHE_URL=redis://127.0.0.1:6379/0 TURBO_STATYSTYKI=0 \
    uv run --env-file .env python bench/trafienie.py /entities/publication/<uuid> -n 3000 --rozbicie
TURBO_CACHE_URL=memcached://127.0.0.1:11211 TURBO_STATYSTYKI=0 \
    uv run --env-file .env gunicorn turbo_site.wsgi -w 4 -b 127.0.0.1:8097
ab -n 5000 -c 8 -H 'Accept-Encoding: br, gzip' http://127.0.0.1:8097/entities/publication/<uuid>
```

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
- dspace-turbo-frontend's page cache in the main rows is per gunicorn worker
  (local memory, as on 6 December); in production use Redis or memcached
  (`TURBO_CACHE_URL`) so workers share it — the memcached rows show what that
  costs (memcached 1.6 in Docker on the same machine, 25–50 % fewer requests/s
  than local memory at 4 workers and 8 clients).
- The machine is shared with other work. Each run waited for a 1-minute load
  below 8 (a quarter of 32 threads) and no other ApacheBench or pytest run;
  load at the start of the runs was 1.2–6.4 (`results/loads.txt`; 7–8 on
  6 December). Absolute numbers vary by ±10 % between runs.
- The 7 December runs used `TURBO_STATYSTYKI=0` (no view events sent to
  DSpace's statistics).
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
TURBO_STATYSTYKI=0 uv run --env-file <env> gunicorn turbo_site.wsgi -w 4 -b <host ip>:8097
#    variants: -w 32; TURBO_CACHE=0; TURBO_CACHE_URL=memcached://127.0.0.1:11211
# 4. measure
uv run --with playwright python bench/browser.py --turbo http://<host>:8097 \
    --angular http://<host>:8098 --pages bench/pages.json --out bench/results/browser.json
N=5000 bench/throughput.sh http://<host>:8097 turbo /items/<uuid> > bench/results/throughput-turbo.tsv
UA=Googlebot/2.1 bench/throughput.sh http://<host>:8098 angular-ssr-botcache /items/<uuid> > bench/results/throughput-angular-botcache.tsv
# 5. like a crawler: items.txt = one canonical item path per line (for every
#    uuid in turbo.widocznosc.stany_rekordow() that is PUBLICZNY:
#    turbo.rekord.wczytaj_rekord(uuid).sciezka), then every item once with an
#    empty cache (--oproznij flushes memcached)
uv run --with httpx python bench/robot.py http://<host>:8097 --adresy items.txt \
    --wspolbieznosc 8 --przebiegi 1 --oproznij "<flush command>" \
    --etykieta turbo --wyniki bench/results/robot.tsv
```

The Angular UI must be opened under the address in `BENCH_PUBLIC_URL`
(REST CORS is bound to it); `localhost` does not work.

Raw results: `results/`.
