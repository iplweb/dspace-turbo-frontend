# Page cache: entry format and key (cross-language contract)

`turbo/cache.py` (`cache_strony`) stores whole pages in Redis or memcached
(`turbo/magazyn.py`) as plain byte strings. Other processes (e.g. a front
engine in another language) may read these entries and serve hits. This page
is the contract; the format version is **1**. Any change to the layout or to
its meaning bumps the version byte; a reader must treat an entry whose first
byte is not a version it knows as a miss.

## Where entries live

- `TURBO_CACHE_URL=redis://host:port/db` (also `rediss://`, `unix://`): the
  Redis key, in that database, is exactly `turbo:strona:<hex>` (no Django
  key prefix or version). Value: the entry bytes. TTL: set per view
  (`SET key value EX ttl`).
- `TURBO_CACHE_URL=memcached://host:port[,host:port…]`: the same key, the
  value is the raw entry bytes (pymemcache without serde, flags 0), `expire`
  = TTL. With several servers the key is placed by pymemcache's
  `HashClient` (rendezvous hashing over `host:port` strings).
- Entries larger than 1,000,000 bytes are never written.
- Without `TURBO_CACHE_URL`: an in-process dict, not shared.

## Entry layout (version 1)

All integers big-endian (`struct` format `>BBHIII`, 13 bytes):

| Offset | Size | Field |
|---:|---:|---|
| 0 | 1 | version = `0x01` |
| 1 | 1 | flags: bit 0 = `SUROWA` (body stored uncompressed, see below); other bits 0 |
| 2 | 2 | HTTP status (currently always 200) |
| 4 | 4 | `H` = length of the header block |
| 8 | 4 | `B` = length of the Brotli body |
| 12 | 4 | `G` = length of the gzip body |
| 13 | `H` | header block |
| 13+H | `B` | Brotli body (`brotli.compress`, mode TEXT, quality `TURBO_CACHE_BROTLI`, default 8) |
| 13+H+B | `G` | gzip body (gzip level 6, mtime 0, no file name) |

With `SUROWA` set: `B` = 0 and the `G` bytes are the **uncompressed** body.
This happens when the body is under 200 bytes or gzip does not make it
shorter (what Django's `GZipMiddleware` would have left uncompressed).

**Header block**: UTF-8 text, zero or more lines `Name: value\r\n` (one
space after the colon), in the order the response had them. Names as Django
writes them (`Content-Type`, `Link`, `ETag`, `Cache-Control`, `Vary`, …).
Not stored: `Content-Length`, `Content-Encoding`, `X-Turbo-Cache`.
Header names and values never contain CR or LF.

One pseudo-header is **not** sent to clients:

- `X-Turbo-Odslona: <uuid>` (an item page) or `X-Turbo-Odslona: <uuid>
  <type>` (a community/collection page, one space, `type` = `community` or
  `collection`): the target of the DSpace view event. On every `GET` that is
  served a 200 from this entry, unless the request has
  `Sec-Purpose: prefetch…` (Speculation Rules), the server reports a view
  (`turbo/rest.py`, `zarejestruj_odslone`: POST to REST
  `/api/statistics/viewevents` with the client IP, User-Agent and Referer).
  Not on HEAD, not on 304.

The stored headers always include `ETag: "<hex>"` (strong, `<hex>` = the
key's hex), `Cache-Control: public, max-age=N, stale-while-revalidate=300`
and `Vary` ending with `Cookie, Accept-Language, HX-Request` (plus anything
the view added before, e.g. `Accept`). They do **not** include
`Accept-Encoding` in `Vary`.

## Serving an entry (what Python does, byte-for-byte)

1. Conditional request: Django's `get_conditional_response` with the
   strong `ETag` from the key, on the stored headers. `If-None-Match` uses
   weak comparison (`W/"x"` matches `"x"`); `*` matches. A match on GET/HEAD
   gives **304** with only `Cache-Control`, `ETag` (strong), `Vary` (as
   stored, without `Accept-Encoding`) copied from the stored headers, no
   `X-Turbo-Cache`, no view event. (`If-Match` failing → 412, as Django.)
2. Encoding from `Accept-Encoding` (`turbo.cache.akceptowane`): parse
   comma-separated tokens, lower-cased, `;q=` value (missing = 1, unparsable
   = 0), `*` = default for unlisted. `br` if its q > 0, else `gzip` (or
   `x-gzip`) if q > 0, else identity. With `SUROWA` always identity.
3. br / gzip: body = that slice; add `Content-Encoding: br|gzip`, append
   `Accept-Encoding` to `Vary`, make the ETag weak (`W/"<hex>"`).
4. identity: body = gunzip of the gzip slice (or the raw slice with
   `SUROWA`); ETag stays strong. Then Django's `GZipMiddleware` runs: if the
   body is ≥ 200 bytes it appends `Accept-Encoding` to `Vary`, and if the
   request header matches the regex `\bgzip\b` (e.g. `gzip;q=0`, which step 2
   treats as not accepted) it gzips the body itself and makes the ETag weak.
5. `X-Turbo-Cache: hit` (`miss` when just rendered).
6. Then the rest of the middleware adds, on every response:
   `Content-Length`, `Content-Language` (the request's language),
   `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`,
   `Cross-Origin-Opener-Policy: same-origin` (Django `SecurityMiddleware`
   defaults; see `MIDDLEWARE` in `turbo_site/settings.py`). HEAD: same
   headers, no body. The item view also appends `Accept` to `Vary` after the
   cache layer when a plugin offers other record formats
   (`turbo/views.py`, `strona_rekordu`).

## Key

`<hex>` = `blake2b(digest_size=16)` of the UTF-8 string made by joining
these 10 fields with `|`, as lower-case hex (32 characters):

| # | Field | Value |
|---:|---|---|
| 1 | view | `<module>.<qualname>` of the decorated view, e.g. `turbo.views._strona_rekordu` |
| 2 | path | `request.get_full_path()`: the path as received, plus `?` and the raw query string if there is one |
| 3 | language | `request.LANGUAGE_CODE` after `turbo.jezyk.JezykMiddleware` (cookie, then `Accept-Language`, then default) |
| 4 | htmx | the `HX-Request` header value, or empty |
| 5 | appearance version | `settings.TURBO_WERSJA_WYGLADU` (hash of theme and template files of this deployment) |
| 6 | fonts | `str(settings.TURBO_APPEARANCE_FONTS)`: `True` or `False` |
| 7 | theme | `turbo.wyglad.klucz_cache(request)`: `<blake2b-6 hex of the effective theme JSON>:<light\|dark\|>` (mode from the `dsColorScheme` cookie, only if the theme allows switching) |
| 8 | system alert | `turbo.alert.klucz_cache()`: empty, or the alert's version (+ `:YYYYMMDDHHMM` in UTC while a countdown runs) |
| 9 | date | today in `TURBO_TIME_ZONE` (default `Europe/Warsaw`), `YYYY-MM-DD` |
| 10 | state | the view's fingerprint, e.g. for an item: `"\|".join(str(col) for col in SQL_ODCISK row)` (`turbo/rekord.py`); Python `str()` of a `datetime` with time zone, e.g. `2026-12-06 10:11:12.123000+00:00` |

The list in `turbo/cache.py` (`cache_strony`) is the reference.

Fields 5, 7, 8 and 10 depend on Turbo's Python code and data it caches
(theme JSON from the panel, the alert from REST). A reader in another
language that does not reproduce them exactly gets a different key, i.e. a
miss — never a wrong page. Reproducing them is the hard part; the safe
fallback for such a reader is to pass the request to Turbo.

Only `GET` and `HEAD` use the cache, only with `TURBO_CACHE=1`; only status
200, non-streaming responses without cookies and without their own
`Content-Encoding` are stored.
