# Deploying Turbo

Three ways, all next to an existing DSpace 10:

| | When |
|---|---|
| [systemd](#systemd-on-a-host-with-a-classic-dspace-10) | DSpace installed the classic way (Tomcat, PostgreSQL and Solr on the host) |
| [Docker Compose, standalone](#docker-compose-standalone-stack) | the same host, but Turbo in a container |
| `compose.turbo.yml` | an overlay for the [dspace-iplweb](https://github.com/iplweb/dspace-iplweb) Docker stack (see the file) |

In every case the main domain goes to Turbo and the Angular frontend moves to
`panel.<domain>` (`docs/specification.md`, chapter 3). Appearance and extra
functions are configuration only: `TURBO_MOTYW` (`docs/themes.md`) and
`TURBO_WTYCZKI` (`docs/plugins.md`).

## systemd on a host with a classic DSpace 10

Files: `systemd/turbo.service`, `systemd/turbo.env.example`,
`nginx/turbo.conf`, `wdroz.sh`. Paths below: code in `/opt/turbo/app`,
settings in `/etc/turbo/turbo.env`, the only writable directory
`/opt/turbo/media-cache`, gunicorn on `127.0.0.1:8100`.

1. **User and directories** (as root):

   ```bash
   useradd --system --home-dir /opt/turbo --shell /usr/sbin/nologin turbo
   install -d -o root  -g turbo -m 755 /opt/turbo /opt/turbo/app
   install -d -o turbo -g turbo -m 750 /opt/turbo/media-cache /opt/turbo/.cache
   install -d -o root  -g turbo -m 750 /etc/turbo
   # uv for everyone (https://docs.astral.sh/uv/), e.g.:
   curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
   ```

   Python 3.14 is fetched by `uv sync` if the system does not have it.

2. **Read-only database role.** `sql/rola_turbo.sql` runs as the owner of the
   DSpace database. The `postgres` user cannot read files in `/opt/turbo`, so
   feed the script on stdin:

   ```bash
   sudo -u postgres psql -d dspace -v haslo='<password>' \
        -c 'set role dspace' -f - < /opt/turbo/app/sql/rola_turbo.sql
   ```

   In `pg_hba.conf`, **before** `local all all peer`:

   ```
   local   dspace   dspace_turbo   scram-sha-256
   ```

   then `systemctl reload postgresql`. Turbo connects over the Unix socket
   with a password; the role cannot write and sees only the tables Turbo needs.

3. **Settings**: copy `systemd/turbo.env.example` to `/etc/turbo/turbo.env`
   (`chown root:turbo`, `chmod 640`) and fill it in. Solr and REST are on
   localhost; `DSPACE_*` values must match DSpace's `local.cfg` (hidden
   fields, locales, handle prefix). Set `TURBO_PUBLIC_URL` to the public
   address: canonical links, the sitemap and plugins' JSON-LD then use it
   whatever `Host` the request came with. Switch plugins on here, e.g.
   `TURBO_WTYCZKI=cytowania`.

4. **Code**: from a checkout on your machine, `deploy/wdroz.sh <host>` copies the
   code (rsync), runs `uv sync --frozen --no-dev` and `collectstatic` as
   `turbo`, restarts the service and checks `/__turbo__/zdrowie`. The same
   command deploys every later version.

5. **Service**:

   ```bash
   cp /opt/turbo/app/deploy/systemd/turbo.service /etc/systemd/system/
   systemctl daemon-reload && systemctl enable --now turbo
   curl -s http://127.0.0.1:8100/__turbo__/zdrowie   # {"baza": "ok", "tylko_odczyt": true}
   ```

   The unit is hardened (`ProtectSystem=strict`, `ProtectHome`,
   `NoNewPrivileges`, `PrivateTmp`, no capabilities, `MemoryMax=2G`).
   gunicorn 27 needs `--no-control-socket` there: without it it tries to
   create `~/.gunicorn` and does not start.

6. **nginx**: `nginx/turbo.conf` (Turbo on the main domain, Angular SSR on
   `panel.<domain>`, `/server` and DSpace's sitemaps to Tomcat on the main
   domain). In DSpace's `local.cfg`: `dspace.ui.url` = the main domain,
   `rest.cors.allowed-origins` includes the panel. Angular's `ui` settings
   point at the panel domain, its `rest` settings stay at the main domain
   (the backend builds REST links from `dspace.server.url`). With a wildcard
   certificate for the parent domain, name the panel `<name>-panel.<parent>`
   instead (see the comments in the file).

Optional: Redis or memcached for a page cache shared by all workers
(`TURBO_CACHE_URL=redis://127.0.0.1:6379/0` or
`TURBO_CACHE_URL=memcached://127.0.0.1:11211`; several memcached servers:
`memcached://a:11211,b:11211`). Pages are stored compressed (an item page
takes ~33 KB), so a few hundred MB holds tens of thousands of pages; give
the server an LRU limit (Redis: `maxmemory` + `allkeys-lru`, memcached:
`-m`). A page over 1 MB compressed is not cached (memcached's item limit).
Also optional: the
assetstore mounted read-only for thumbnails (`DSPACE_ASSETSTORE_DIR`, add it
to the unit as `ReadOnlyPaths=`), the handle server (`docs/handle-server.md`).

Theme and plugins live outside the code, e.g. `/opt/turbo/motyw` and
`/opt/turbo/wtyczki` (readable by `turbo`), so `wdroz.sh` does not touch them:

```
TURBO_MOTYW=/opt/turbo/motyw
TURBO_WTYCZKI=cytowania,/opt/turbo/wtyczki
```


### Rust engine in front of gunicorn (optional)

`silnik-rust/` (see its README) is a small HTTP server that answers page-cache
hits of item pages and database-backed Signposting itself and passes
everything else — every miss included — to gunicorn unchanged. It needs a
shared page cache (`TURBO_CACHE_URL` with Redis or a single memcached; with
the in-process cache it serves only Signposting itself). Files: `systemd/turbo-silnik.service`,
`wdroz-silnik.sh`.

1. **Binary.** `deploy/wdroz-silnik.sh <host>` builds it locally
   (`cargo build --release`), checks that the host's glibc is new enough
   (the binary needs glibc ≥ 2.34; otherwise build for
   `x86_64-unknown-linux-musl`), installs it as
   `/opt/turbo/silnik/turbo-silnik` (the previous one stays as
   `turbo-silnik.prev`), restarts `turbo-silnik` and checks
   `/__turbo__/zdrowie` through it. No Rust toolchain on the server.

2. **Service** (first time, as root):

   ```bash
   cp /opt/turbo/app/deploy/systemd/turbo-silnik.service /etc/systemd/system/
   systemctl daemon-reload && systemctl enable --now turbo-silnik
   curl -s http://127.0.0.1:8350/__turbo__/zdrowie
   ```

   It reads the database, REST and cache settings from the same
   `/etc/turbo/turbo.env`; its own variables are set in the unit:
   `TURBO_SILNIK_ADRES` (listen address, `127.0.0.1:8350`),
   `TURBO_SILNIK_PYTHON` (gunicorn, `http://127.0.0.1:8100`),
   `TURBO_SILNIK_UFAJ_XFF=1` (nginx overwrites `X-Forwarded-For` with the
   client address, so the engine may trust it and passes it on),
   `TURBO_SILNIK_POLACZENIA` (its database pool, 4 is plenty: its queries take
   ~0.2 ms), optionally `TURBO_SILNIK_KONTEKST_CO` (how often it fetches the
   cache-key recipe from gunicorn, 5 s) and `TURBO_SILNIK_LOG=debug` (logs why
   a request went to Python). It runs as a `DynamicUser` with no files of its
   own and `MemoryMax=256M` (RSS is ~15–20 MB). Gunicorn stays as it is; for
   view statistics behind the engine set `TURBO_UFAJ_X_FORWARDED_FOR=1` in
   `turbo.env`, as behind nginx.

3. **nginx**: point the pages at the engine, keep the rest as it was:

   ```nginx
   upstream silnik { server 127.0.0.1:8350; keepalive 16; }
   # the recipe is for the engine only (it asks gunicorn directly)
   location = /__turbo__/silnik/przepis { return 404; }
   location / {
       proxy_pass http://silnik;   # was: http://turbo
       ...                         # headers as before (X-Forwarded-For $remote_addr)
   }
   ```

   `/static/` and `/__turbo__/` may keep going straight to gunicorn. Then
   `nginx -t && systemctl reload nginx`. Rolling back = `proxy_pass` back to
   gunicorn and `systemctl disable --now turbo-silnik`; Turbo itself does not
   change.

   A hit served by the engine carries `X-Turbo-Cache: hit` exactly like one
   served by Python; whether the engine or Python answered shows only in
   `TURBO_SILNIK_LOG=debug`. Responses are the same as Python's except that a
   304 has no `Content-Length: 0` and there is no `Server: gunicorn`
   (`silnik-rust/README.md`, "Znane różnice").

## Docker Compose, standalone stack

`compose/compose.yml`: Turbo built from this repository and a Redis for the page
cache, on the host network, next to a DSpace installed on the host.

```bash
cd deploy/compose
cp turbo.env.example turbo.env      # fill in; the role as in step 2 above
docker compose up -d --build
curl -s http://127.0.0.1:8100/__turbo__/zdrowie
```

- The database through the host's socket (`/var/run/postgresql` mounted), Solr
  and REST on `127.0.0.1`. Host networking is needed because a classic DSpace
  listens on localhost only.
- **Theme**: the directory in `TURBO_KATALOG_MOTYWU` (default: the example
  theme `motywy/przyklad`) is mounted as `/motyw`, and `turbo.env` has
  `TURBO_MOTYW=/motyw`.
- **Plugins**: `TURBO_WTYCZKI=cytowania,/wtyczki` switches on the built-in
  `cytowania` and every plugin dropped into `compose/wtyczki/` (or the
  directory in `TURBO_KATALOG_WTYCZEK`).
- After changing the theme, plugins or `turbo.env`:
  `docker compose up -d` (or `restart turbo`).
- nginx in front, as in `nginx/turbo.conf`.
