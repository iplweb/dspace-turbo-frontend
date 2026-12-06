"""Configurator for dspace-turbo-frontend: edits .env and checks the connections.

    uv run python bin/configure.py tui    # make configure: questions in the terminal
    uv run python bin/configure.py web    # make web-configure: a form in the browser

Both share one description of the settings (FIELDS below) and the same checks:
the DSpace database (read-only role), Solr, the DSpace REST API and the Angular
panel. The previous .env is kept as .env.bak-<date> before every save. Keys the
configurator does not know are kept as they are.

The web version listens on 127.0.0.1 only, on a free port from 8766, and
accepts requests only with the one-time token printed in the terminal. On a
remote machine use an SSH tunnel (the command is printed).
"""

import argparse
import datetime
import getpass
import html
import http.server
import json
import secrets
import shutil
import socket
import sys
import threading
import urllib.parse
import webbrowser
from dataclasses import dataclass
from pathlib import Path

import httpx
import psycopg

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
sys.path.insert(0, str(ROOT))  # turbo.wyglad: the same CSS generator as Turbo

import configure_appearance

from turbo.wyglad import motyw as appearance

PRESETS = tuple(appearance.zestawy())


@dataclass
class Field:
    key: str
    label: str
    help: str
    default: str = ""
    kind: str = "text"  # text, password, bool, choice (UPPER), lower (choice)
    choices: tuple = ()


GROUPS = [
    (
        "DSpace database",
        (
            "Turbo reads DSpace's PostgreSQL database directly, as a read-only "
            "role (create it with sql/rola_turbo.sql)."
        ),
        [
            Field(
                "DSPACE_DB_HOST",
                "Host",
                "Host name, IP, or a directory with "
                "the Unix socket (e.g. /var/run/postgresql).",
                "/var/run/postgresql",
            ),
            Field("DSPACE_DB_PORT", "Port", "", "5432"),
            Field("DSPACE_DB_NAME", "Database", "", "dspace"),
            Field(
                "DSPACE_DB_USER",
                "User",
                "The read-only role, not the DSpace owner.",
                "dspace_turbo",
            ),
            Field("DSPACE_DB_PASSWORD", "Password", "", "", "password"),
        ],
    ),
    (
        "DSpace services",
        (
            "Search and browse go to Solr; REST is used only for file "
            "downloads, view statistics and Signposting."
        ),
        [
            Field(
                "DSPACE_SOLR_URL",
                "Solr",
                "Base URL, without the core name.",
                "http://solr:8983/solr",
            ),
            Field(
                "DSPACE_REST_URL",
                "REST API (internal)",
                "As Turbo reaches it, e.g. inside the Docker network.",
                "http://backend:8080/server",
            ),
            Field(
                "DSPACE_REST_PUBLIC_URL",
                "REST API (public)",
                "As browsers reach it, for file downloads. Empty = the internal one.",
                "",
            ),
            Field(
                "TURBO_PANEL_URL",
                "Angular frontend (panel)",
                "Where login, submission and administration go. No trailing slash.",
                "http://panel.localhost",
            ),
            Field(
                "DSPACE_UI_URL",
                "dspace.ui.url",
                "Handles point to <this>/handle/<prefix>/<n>. Empty = the panel URL.",
                "",
            ),
        ],
    ),
    (
        "Site",
        "",
        [
            Field(
                "TURBO_NAZWA",
                "Repository name",
                "Shown in the header and page titles.",
                "Repository",
            ),
            Field(
                "TURBO_ALLOWED_HOSTS",
                "Host names",
                "Comma-separated names Turbo answers to.",
                "localhost,127.0.0.1",
            ),
            Field(
                "TURBO_MOTYW",
                "Theme directory",
                "A directory with templates/ "
                "and static/ overriding the look (docs/themes.md). Empty = "
                "built-in look.",
                "",
            ),
            Field(
                "TURBO_TIME_ZONE",
                "Time zone",
                "Must be the DSpace backend's "
                "time zone: embargoes end at its midnight.",
                "Europe/Warsaw",
            ),
            Field(
                "TURBO_LANGUAGES",
                "Interface languages",
                "Comma-separated codes like in dspace-angular's languages "
                "(e.g. en,pl); the first is the default. One code = no "
                "language switcher. Each needs locale/<code>/ (docs/i18n.md).",
                "en,pl",
            ),
            Field(
                "DSPACE_DEFAULT_LOCALE",
                "Default metadata language",
                "default.locale in DSpace.",
                "en",
            ),
            Field(
                "DSPACE_HIDDEN_FIELDS",
                "Hidden metadata fields",
                "metadata.hide.* in DSpace, comma-separated.",
                "dc.description.provenance,person.email",
            ),
            Field(
                "TURBO_APPEARANCE",
                "Appearance",
                "panel = the colour theme set in the DSpace panel (Site "
                "dspace.cms.theme; classic DSpace when none), a preset name, or "
                "file = TURBO_APPEARANCE_FILE (the Appearance page here writes "
                "it). docs/appearance.md.",
                "panel",
                "lower",
                ("panel", "file", *PRESETS),
            ),
            Field(
                "TURBO_APPEARANCE_FILE",
                "Appearance file",
                "JSON like dspace.cms.theme: a preset and your changes.",
                "appearance.json",
            ),
            Field(
                "TURBO_SITE_DIR",
                "dspace-iplweb site directory",
                "The same site/ directory the Angular frontend mounts (read-only): "
                "logo, favicon and home page banner from its branding/.",
                "",
            ),
            Field(
                "TURBO_HOME_NEWS",
                "News on the home page",
                "How many (homePage.news.pageSize in Angular); 0 hides the block.",
                "5",
            ),
            Field(
                "TURBO_HOME_RECENT",
                "Recent submissions on the home page",
                "homePage.recentSubmissions.pageSize in Angular; 0 hides them.",
                "5",
            ),
            Field(
                "TURBO_HOME_COMMUNITIES",
                "Communities per page on the home page",
                "homePage.topLevelCommunityList.pageSize in Angular.",
                "5",
            ),
            Field(
                "TURBO_MEDIA_CACHE_DIR",
                "Image cache directory",
                "Writable directory for smaller copies of the banner, logo and "
                "favicon (the site directory is read-only). Empty = originals.",
                "media-cache",
            ),
            Field(
                "TURBO_THEME_PICKER",
                "Let visitors pick a colour theme",
                "A preset selector in the footer, for demos.",
                "0",
                "bool",
            ),
        ],
    ),
    (
        "Behaviour",
        "",
        [
            Field(
                "TURBO_CACHE",
                "Whole-page cache",
                "Pages for anonymous "
                "visitors are cached and invalidated by DSpace changes.",
                "1",
                "bool",
            ),
            Field(
                "TURBO_CACHE_URL",
                "Redis for the cache",
                "redis://... shared "
                "by all workers. Empty = per-worker memory (development only).",
                "",
            ),
            Field(
                "TURBO_STATYSTYKI",
                "Report views to DSpace statistics",
                "Sends view events to the REST API, like Angular does.",
                "1",
                "bool",
            ),
            Field(
                "TURBO_UFAJ_X_FORWARDED_FOR",
                "Trust X-Forwarded-For",
                "Only behind your own reverse proxy.",
                "0",
                "bool",
            ),
            Field("TURBO_DEBUG", "Debug mode", "Never in production.", "0", "bool"),
            Field(
                "TURBO_LOG_LEVEL",
                "Log level",
                "",
                "INFO",
                "choice",
                ("DEBUG", "INFO", "WARNING", "ERROR"),
            ),
        ],
    ),
    (
        "Handle server (optional)",
        (
            "manage.py serwer_handle replaces the CNRI handle server "
            "(docs/handle-server.md)."
        ),
        [
            Field(
                "TURBO_HANDLE_DIR",
                "Handle server directory",
                "The CNRI directory: privkey.bin and siteinfo.json.",
                "/dspace/handle-server",
            ),
            Field(
                "DSPACE_HANDLE_PREFIX",
                "Handle prefix",
                "handle.prefix in DSpace.",
                "123456789",
            ),
            Field(
                "DSPACE_HANDLE_ADDITIONAL_PREFIXES",
                "Additional prefixes",
                "handle.additional.prefixes, comma-separated.",
                "",
            ),
            Field("TURBO_HANDLE_PORT", "Handle port (TCP and UDP)", "", "2641"),
            Field("TURBO_HANDLE_HTTP_PORT", "Handle HTTP port", "0 = off.", "8000"),
        ],
    ),
]
FIELDS = {f.key: f for _, _, fields in GROUPS for f in fields}


# --- .env -----------------------------------------------------------------------


def read_env(path=ENV):
    values = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip().strip("'\"")
    return values


UNSAFE = '"$`\\'


def quote(value):
    """Double quotes: read the same by a shell (make rola), uv --env-file and us."""
    if value and all(c.isalnum() or c in "-_.,:/@+=%" for c in value):
        return value
    return f'"{value}"'


def invalid(values):
    """Values a shell and a .env parser would read differently."""
    return [k for k, v in values.items() if any(c in UNSAFE for c in v)]


def write_env(values, path=ENV):
    """Write only what differs from the defaults or was already in the file.

    Known keys are updated in place; comments and unknown keys stay. An empty
    value removes the key, so settings.py falls back to its own default (an
    empty DSPACE_REST_PUBLIC_URL would otherwise override it).
    """
    old = read_env(path)
    if path.exists():
        backup = path.with_name(f".env.bak-{datetime.datetime.now():%Y%m%d-%H%M%S}")
        lines = path.read_text().splitlines()
    else:
        backup = None
        lines = ["# dspace-turbo-frontend, written by bin/configure.py"]
        values = {**values, "TURBO_SECRET_KEY": secrets.token_urlsafe(48)}
    wanted = {
        k: v
        for k, v in values.items()
        if v != "" and (k in old or k not in FIELDS or v != FIELDS[k].default)
    }
    done = set()
    out = []
    for line in lines:
        key = line.partition("=")[0].strip()
        if "=" in line and not line.lstrip().startswith("#") and key in values:
            if key in wanted:
                out.append(f"{key}={quote(wanted[key])}")
            done.add(key)
        else:
            out.append(line)
    out += [f"{k}={quote(v)}" for k, v in wanted.items() if k not in done]
    text = "\n".join(out) + "\n"
    if path.exists() and path.read_text() == text:
        return None  # nothing changed: no backup, no rewrite
    if backup:
        shutil.copy2(path, backup)
    path.write_text(text)
    path.chmod(0o600)
    return backup


def current():
    env = read_env()
    return {k: env.get(k, f.default) for k, f in FIELDS.items()}


# --- checks ---------------------------------------------------------------------


def checks(v):
    """[(name, ok, message)] for the database, Solr, REST and the panel."""
    out = []
    try:
        with psycopg.connect(
            host=v["DSPACE_DB_HOST"],
            port=v["DSPACE_DB_PORT"],
            dbname=v["DSPACE_DB_NAME"],
            user=v["DSPACE_DB_USER"],
            password=v["DSPACE_DB_PASSWORD"],
            connect_timeout=5,
            options="-c default_transaction_read_only=on",
        ) as conn:
            items = conn.execute("select count(*) from item").fetchone()[0]
            writes = conn.execute(
                "select has_table_privilege(current_user, 'item', 'UPDATE')"
            ).fetchone()[0]
        msg = f"{items:,} items".replace(",", " ")
        if writes:
            msg += "; WARNING: this role can write, use the read-only role"
        out.append(("Database", not writes, msg))
    except psycopg.Error as e:
        out.append(("Database", False, str(e).strip().splitlines()[0]))

    def get(name, url, ok_text):
        try:
            r = httpx.get(url, timeout=5, follow_redirects=True)
            out.append((name, r.status_code < 400, f"{ok_text} (HTTP {r.status_code})"))
        except httpx.HTTPError as e:
            out.append((name, False, f"{type(e).__name__}: {e}"))

    solr = v["DSPACE_SOLR_URL"].rstrip("/")
    get("Solr", f"{solr}/search/admin/ping?wt=json", "search core answers")
    get("REST API", f"{v['DSPACE_REST_URL'].rstrip('/')}/api", "DSpace REST answers")
    get("Panel", v["TURBO_PANEL_URL"], "Angular answers")
    hdir = Path(v["TURBO_HANDLE_DIR"])
    if hdir.exists():
        has_key = (hdir / "privkey.bin").exists()
        out.append(
            (
                "Handle server",
                has_key,
                "privkey.bin found"
                if has_key
                else "no privkey.bin (only needed for the handle server)",
            )
        )
    return out


# --- terminal -------------------------------------------------------------------


def tui():
    v = current()
    print("dspace-turbo-frontend configuration. Enter keeps the value in brackets.\n")
    for title, intro, fields in GROUPS:
        print(f"== {title}")
        if intro:
            print(f"   {intro}")
        for f in fields:
            if f.help:
                print(f"   {f.help}")
            shown = "*****" if f.kind == "password" and v[f.key] else v[f.key]
            if f.kind == "bool":
                shown = "yes" if v[f.key] == "1" else "no"
            prompt = f"   {f.label} [{shown}]: "
            answer = getpass.getpass(prompt) if f.kind == "password" else input(prompt)
            answer = answer.strip()
            if not answer:
                continue
            if f.kind == "bool":
                answer = "1" if answer.lower() in ("y", "yes", "1", "t", "tak") else "0"
            if f.kind == "lower":
                answer = answer.lower()
            if (
                f.kind in ("choice", "lower")
                and (answer if f.kind == "lower" else answer.upper()) not in f.choices
            ):
                print(f"   ! one of {', '.join(f.choices)}; kept {v[f.key]}")
                continue
            if invalid({f.key: answer}):
                print(f"   ! no {UNSAFE} characters, please; kept {v[f.key]}")
                continue
            v[f.key] = answer.upper() if f.kind == "choice" else answer
        print()
    print("Checking connections...")
    for name, ok, msg in checks(v):
        print(f"  {'ok ' if ok else 'ERR'} {name}: {msg}")
    if input("\nSave to .env? [Y/n] ").strip().lower() in ("", "y", "yes", "t", "tak"):
        backup = write_env(v)
        print(
            f"Saved {ENV}"
            + (f" (previous: {backup.name})" if backup else " (unchanged or new)")
        )
        print("Restart Turbo to apply (e.g. docker compose restart turbo).")


# --- browser --------------------------------------------------------------------

PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Configure dspace-turbo-frontend</title><style>
:root{{color-scheme:light dark;--bg:light-dark(#fff,#101418);--ink:light-dark(#101418,#eef1f4);
--soft:light-dark(#5b6670,#9aa5af);--line:light-dark(#d8dde2,#2f363d);--ok:#1a7f37;--err:#c0392b}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.5 system-ui,sans-serif}}main{{max-width:760px;margin:0 auto;padding:28px 16px 80px}}
h1{{font-size:30px;line-height:1.1;margin:0 0 6px}}h2{{font-size:19px;margin:30px 0 4px}}
.intro,.help{{color:var(--soft);font-size:14px;margin:0 0 10px}}
label{{display:block;font-weight:600;margin-top:14px}}
input,select{{width:100%;font:16px system-ui;padding:9px 10px;border:1px solid var(--line);
border-radius:6px;background:var(--bg);color:var(--ink)}}
.bool{{display:flex;gap:10px;align-items:center}}.bool input{{width:auto;transform:scale(1.3)}}
.bar{{position:sticky;bottom:0;background:var(--bg);border-top:1px solid var(--line);
padding:12px 0;display:flex;gap:10px;flex-wrap:wrap}}
button{{font:600 16px system-ui;min-height:44px;padding:0 18px;border-radius:22px;
border:1px solid var(--ink);background:var(--bg);color:var(--ink);cursor:pointer}}
button.main{{background:var(--ink);color:var(--bg)}}
#out{{margin-top:14px}}.r{{padding:4px 0}}.r b{{display:inline-block;width:2.4em}}
.ok b{{color:var(--ok)}}.err b{{color:var(--err)}}</style></head><body><main>
<h1>Configure dspace-turbo-frontend</h1>
<p class="intro">Edits <code>{env}</code>. The previous file is kept as .env.bak-&lt;date&gt;.
Colours and fonts: <a id="appearance" href="/appearance">Appearance</a>.</p>
<form id="f">{fields}
<div class="bar"><button type="button" id="check">Check connections</button>
<button class="main" type="submit">Save</button></div><div id="out"></div></form>
</main><script>{{
const f=document.getElementById('f'),out=document.getElementById('out'),T={token};
const data=()=>{{const o={{}};for(const el of f.elements){{if(!el.name)continue;
o[el.name]=el.type==='checkbox'?(el.checked?'1':'0'):el.value}}return o}};
const show=(rows,extra)=>{{out.innerHTML='';for(const [n,ok,m] of rows){{const d=document.createElement('div');
d.className='r '+(ok?'ok':'err');d.innerHTML='<b>'+(ok?'ok':'error')+'</b> ';
d.append(n+': '+m);out.append(d)}}if(extra){{const p=document.createElement('p');p.textContent=extra;out.append(p)}}}};
const post=async(path)=>{{const r=await fetch(path+'?token='+T,{{method:'POST',
headers:{{'Content-Type':'application/json'}},body:JSON.stringify(data())}});return r.json()}};
document.getElementById('appearance').href='/appearance?token='+T;
document.getElementById('check').onclick=async()=>{{out.textContent='Checking...';const j=await post('/check');show(j.checks)}};
f.onsubmit=async e=>{{e.preventDefault();out.textContent='Saving...';const j=await post('/save');show(j.checks,j.message)}};
}}</script></body></html>"""


def form_html(v):
    parts = []
    for title, intro, fields in GROUPS:
        parts.append(f"<h2>{html.escape(title)}</h2>")
        if intro:
            parts.append(f'<p class="intro">{html.escape(intro)}</p>')
        for f in fields:
            k, val = f.key, html.escape(v[f.key])
            hlp = f'<p class="help">{html.escape(f.help)} <code>{k}</code></p>'
            if f.kind == "bool":
                checked = " checked" if v[k] == "1" else ""
                parts.append(
                    f'<label class="bool"><input type="checkbox" id="{k}" '
                    f'name="{k}"{checked}>{html.escape(f.label)}</label>{hlp}'
                )
            elif f.kind in ("choice", "lower"):
                opts = "".join(
                    f"<option{' selected' if c == v[k] else ''}>{c}</option>"
                    for c in f.choices
                )
                parts.append(
                    f'<label for="{k}">{html.escape(f.label)}</label>'
                    f'<select id="{k}" name="{k}">{opts}</select>{hlp}'
                )
            else:
                typ = "password" if f.kind == "password" else "text"
                parts.append(
                    f'<label for="{k}">{html.escape(f.label)}</label>'
                    f'<input type="{typ}" id="{k}" name="{k}" value="{val}" '
                    f'autocomplete="off">{hlp}'
                )
    return "".join(parts)


def free_port(start=8766):
    for port in range(start, start + 30):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise SystemExit(f"No free port in {start}-{start + 29}")


def web(port=None, open_browser=True):
    sys.stdout.reconfigure(line_buffering=True)  # adres widać od razu, też w logu
    token = secrets.token_urlsafe(24)
    port = port or free_port()

    class Handler(http.server.BaseHTTPRequestHandler):
        def _token_ok(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            return secrets.compare_digest(q.get("token", [""])[0], token)

        def _send(self, code, body, ctype="text/html; charset=utf-8"):
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _send_bytes(self, data, ctype):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            if path.startswith("/fonty/"):
                # Public font files for the preview (no token: the preview's
                # stylesheets load them by relative URL).
                if found := configure_appearance.font_file(path):
                    return self._send_bytes(*found)
                return self._send(404, "Not found.", "text/plain")
            if not self._token_ok():
                return self._send(403, "Wrong or missing token.", "text/plain")
            if path == "/appearance":
                return self._send(200, configure_appearance.page(current(), token))
            page = PAGE.format(
                env=html.escape(str(ENV)),
                fields=form_html(current()),
                token=json.dumps(token),
            )
            self._send(200, page)

        def do_POST(self):
            if not self._token_ok():
                return self._send(403, "{}", "application/json")
            length = int(self.headers.get("Content-Length", 0))
            sent = json.loads(self.rfile.read(length) or b"{}")
            path = urllib.parse.urlparse(self.path).path
            if path == "/appearance/preview":
                result = configure_appearance.preview(sent)
                return self._send(200, json.dumps(result), "application/json")
            if path == "/appearance/save":
                msg = configure_appearance.save(sent, current(), write_env)
                return self._send(200, json.dumps({"message": msg}), "application/json")
            v = current()
            v.update({k: str(sent[k]).strip() for k in FIELDS if k in sent})
            if bad := invalid(v):
                msg = f"Not saved: no {UNSAFE} characters in {', '.join(bad)}."
                return self._send(
                    200, json.dumps({"checks": [], "message": msg}), "application/json"
                )
            result = {"checks": checks(v)}
            if urllib.parse.urlparse(self.path).path == "/save":
                backup = write_env(v)
                result["message"] = (
                    f"Saved {ENV}"
                    + (f" (previous: {backup.name})" if backup else "")
                    + ". Restart Turbo to apply."
                )
            self._send(200, json.dumps(result), "application/json")

        def log_message(self, *args):
            pass  # the token is in every URL: do not print request lines

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/?token={token}"
    print(f"Configurator: {url}")
    print(
        f"From another machine: ssh -L {port}:127.0.0.1:{port} "
        f"{socket.gethostname()}, then open the address above."
    )
    print("Ctrl-C ends.")
    if open_browser:
        threading.Timer(0.5, webbrowser.open, (url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDone.")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("mode", choices=("tui", "web"))
    p.add_argument("--port", type=int)
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()
    if a.mode == "tui":
        if not sys.stdin.isatty():
            raise SystemExit("make configure needs a terminal; try make web-configure")
        tui()
    else:
        web(a.port, open_browser=not a.no_browser)


if __name__ == "__main__":
    main()
