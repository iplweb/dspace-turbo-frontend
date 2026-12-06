"""The Appearance page of the web configurator (bin/configure.py web).

A gallery of the 16 presets of dspace-iplweb's appearance editor, colour
pickers, fonts and the light/dark default, with a live preview and WCAG AA
contrast warnings. The preview is self-contained: a sample page styled by
Turbo's own style.css and the CSS that Turbo would generate (turbo/wyglad/css.py),
so it works without a running Turbo or DSpace.

Save writes TURBO_APPEARANCE_FILE (the preset plus what you changed, the same
JSON schema as dspace.cms.theme) and sets TURBO_APPEARANCE=file in .env.
"""

import html
import json
import mimetypes
from pathlib import Path

from django.conf import settings

from turbo.wyglad import css as appearance_css
from turbo.wyglad import motyw as appearance

if not settings.configured:  # preset names are lazy translations; English here
    settings.configure(USE_I18N=False)

from turbo.wyglad.nazwy import nazwa_zestawu

ROOT = Path(__file__).resolve().parent.parent
STYLE = ROOT / "turbo" / "templates" / "turbo" / "style.css"
FONTS = ROOT / "turbo" / "static" / "turbo" / "fonty"

COLOURS = [
    ("primary", "Primary (buttons, badges)"),
    ("accent", "Accent (header bar, hover)"),
    ("link", "Links"),
    ("background", "Background"),
    ("surface", "Surfaces (filters, suggestions)"),
    ("text", "Text"),
    ("muted", "Muted text"),
    ("border", "Borders"),
    ("headerBg", "Header background"),
    ("headerText", "Header text"),
    ("navBg", "Menu background"),
    ("navText", "Menu text"),
    ("footerBg", "Footer background"),
    ("footerText", "Footer text"),
]
SCHEMES = [
    ("theme", "As the preset is designed"),
    ("light", "Light"),
    ("dark", "Dark"),
    ("system", "Follow the visitor's device"),
]


def appearance_file(values):
    return (ROOT / (values.get("TURBO_APPEARANCE_FILE") or "appearance.json")).resolve()


def initial(values):
    """The document to start from: the file, the chosen preset, or DSpace."""
    path = appearance_file(values)
    if values.get("TURBO_APPEARANCE") == "file" and path.exists():
        try:
            return appearance.z_pliku(json.loads(path.read_text()))[0]
        except json.JSONDecodeError:
            pass  # a broken file: start from a preset, Save will replace it
    return appearance.zestaw(values.get("TURBO_APPEARANCE")) or appearance.zestaw(
        "dspace"
    )


def to_hex(colour):
    """<input type=color> takes #rrggbb only (rgba() and #rgba lose alpha)."""
    from turbo.wyglad.kolory import na_hex, parsuj

    c = parsuj(colour)
    return na_hex(c[0], c[1], c[2]) if c else "#000000"


def _clean(doc):
    """Drop colours the pickers did not change.

    <input type=color> has no alpha, so a preset's rgba() colour comes back as
    plain hex; keep the preset's own value unless the user picked another one.
    """
    if not isinstance(doc, dict):
        return doc
    base = appearance.zestaw(doc.get("preset")) or appearance.domyslny()
    colours = doc.get("colors")
    if isinstance(colours, dict):
        doc = {
            **doc,
            "colors": {
                k: v
                for k, v in colours.items()
                if not isinstance(v, str)
                or to_hex(v) != to_hex(base["colors"].get(k, ""))
            },
        }
    return doc


def overrides(doc):
    """The file to save: the preset id and only what differs from the preset."""
    theme, _ = appearance.z_pliku(_clean(doc))
    base = appearance.zestaw(theme.get("preset")) or appearance.domyslny()
    out = {"version": theme.get("version", 1), "preset": theme.get("preset")}
    if theme["mode"] != base["mode"]:
        out["mode"] = theme["mode"]
    colours = {k: v for k, v in theme["colors"].items() if v != base["colors"].get(k)}
    if colours:
        out["colors"] = colours
    scheme = {
        k: theme["scheme"][k]
        for k in ("default", "toggle")
        if theme["scheme"][k] != base["scheme"][k]
    }
    if scheme:
        out["scheme"] = scheme
    typo = {
        k: theme["typography"][k]
        for k in ("body", "headings")
        if theme["typography"][k] != base["typography"][k]
    }
    if typo:
        out["typography"] = typo
    return out


def preview(doc):
    theme, problems = appearance.z_pliku(_clean(doc))
    result = appearance_css.renderuj(theme)
    return {
        "css": result.css,
        "attrs": result.atrybuty,
        "fonts": result.czcionki,
        "warnings": problems + result.ostrzezenia,
        "modes": appearance_css.tryby(theme),
    }


def save(doc, values, write_env):
    """Write the appearance file and switch Turbo to it; returns a message."""
    path = appearance_file(values)
    data = overrides(doc)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    values = {**values, "TURBO_APPEARANCE": "file"}
    backup = write_env(values)
    return (
        f"Saved {path} and TURBO_APPEARANCE=file"
        + (f" (previous .env: {backup.name})" if backup else "")
        + ". Restart Turbo to apply."
    )


def font_file(path):
    """(bytes, content type) of a font file for the preview, or None."""
    name = path.removeprefix("/fonty/")
    target = (FONTS / name).resolve()
    if not target.is_relative_to(FONTS.resolve()) or not target.is_file():
        return None
    ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    if target.suffix == ".woff2":
        ctype = "font/woff2"
    return target.read_bytes(), ctype


SAMPLE = """<header class="naglowek"><div><a class="logo" href="#">Repository</a>
<form class="szukajka" role="search"><input placeholder="Search the repository"></form>
<nav class="menu-glowne"><a class="menu-pozycja" href="#">Communities &amp; Collections</a>
<a class="menu-pozycja" href="#">All of DSpace</a><a class="menu-pozycja" href="#">Statistics</a></nav>
<form class="jezyki"><button aria-current="true">EN</button><button>PL</button></form>
</div></header><main><ol class="okruszki"><li><a href="#">Publications</a></li>
<li><a href="#">Articles</a></li></ol><span class="typ">Publication</span>
<h1>The pathogenesis of dengue</h1><div class="uklad"><div class="boczny">
<h2>Files</h2><ul class="pliki"><li><a href="#">article.pdf</a><br>
<small>537.3 KB · Adobe PDF</small></li></ul><h2>Filters</h2>
<div class="filtry"><a class="filtr" href="#">Type: Article ×</a></div></div>
<div class="tresc"><h2>Authors</h2><p><a href="#">Simmons, Cameron</a>;
<a href="#">Doe, John A.</a></p><h2>Abstract</h2><p>Dengue is an
important cause of childhood and adult morbidity in Asian and Latin American
countries. <span class="cichy">Muted text, e.g. dates and counts.</span></p>
<div class="szukaj-glowne"><input value="dengue"><button>Search</button></div>
<div class="paginacja"><a href="#">‹</a><span>1</span><a href="#">2</a>
<a href="#">3</a></div><p class="uwaga">A notice on a surface.</p></div></div>
</main><footer class="stopka"><div>Repository · DSpace Turbo ·
<a href="#">Privacy Statement</a></div></footer>"""


def gallery():
    cards = []
    for pid, theme in appearance.zestawy().items():
        c = theme["colors"]
        swatches = "".join(
            f'<i style="background:{html.escape(c[k])}"></i>'
            for k in ("headerBg", "primary", "accent", "background", "text")
        )
        cards.append(
            f'<button type="button" class="preset" data-id="{pid}">'
            f'<span class="sw">{swatches}</span>'
            f"<span>{html.escape(nazwa_zestawu(pid))}</span>"
            f"<small>{pid}</small></button>"
        )
    return "".join(cards)


def page(values, token):
    theme = initial(values)
    fonts = "".join(
        f'<option value="{f["id"]}">{html.escape(f["label"])}</option>'
        for f in appearance.fonty().values()
    )
    pickers = "".join(
        f'<label class="col"><input type="color" name="{k}"> {html.escape(label)}</label>'
        for k, label in COLOURS
    )
    schemes = "".join(
        f'<option value="{k}">{html.escape(label)}</option>' for k, label in SCHEMES
    )
    presets = {
        pid: {
            "colors": {k: to_hex(v) for k, v in t["colors"].items()},
            "mode": t["mode"],
            "scheme": {
                "default": t["scheme"]["default"],
                "toggle": t["scheme"]["toggle"],
            },
            "typography": {
                "body": t["typography"]["body"],
                "headings": t["typography"]["headings"],
            },
        }
        for pid, t in appearance.zestawy().items()
    }
    start = {
        "preset": theme.get("preset") or "dspace",
        "mode": theme["mode"],
        "colors": {k: to_hex(v) for k, v in theme["colors"].items()},
        "scheme": {
            "default": theme["scheme"]["default"],
            "toggle": theme["scheme"]["toggle"],
        },
        "typography": {
            "body": theme["typography"]["body"],
            "headings": theme["typography"]["headings"],
        },
    }
    return APPEARANCE_PAGE.format(
        gallery=gallery(),
        pickers=pickers,
        fonts=fonts,
        schemes=schemes,
        file=html.escape(str(appearance_file(values))),
        token=json.dumps(token),
        presets=json.dumps(presets),
        start=json.dumps(start),
        style=json.dumps(STYLE.read_text()).replace("</", "<\\/"),
        sample=json.dumps(SAMPLE),
    )


APPEARANCE_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Appearance - dspace-turbo-frontend</title><style>
:root{{color-scheme:light dark;--bg:light-dark(#fff,#101418);--ink:light-dark(#101418,#eef1f4);
--soft:light-dark(#5b6670,#9aa5af);--line:light-dark(#d8dde2,#2f363d);--warn:#b35900}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.45 system-ui,sans-serif}}
.wrap{{display:grid;grid-template-columns:minmax(330px,430px) 1fr;gap:20px;padding:16px;
height:100vh}}.side{{overflow:auto;padding-right:6px}}
h1{{font-size:24px;margin:0 0 4px}}h2{{font-size:16px;margin:18px 0 6px}}
.soft{{color:var(--soft);font-size:13px}}a{{color:inherit}}
.gallery{{display:grid;grid-template-columns:repeat(2,1fr);gap:6px}}
.preset{{display:flex;flex-direction:column;align-items:flex-start;gap:2px;padding:6px 8px;
border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--ink);
cursor:pointer;font:inherit;text-align:left}}.preset small{{color:var(--soft)}}
.preset[aria-pressed=true]{{outline:3px solid #2b7de9}}
.sw{{display:flex;width:100%;height:16px;border-radius:4px;overflow:hidden;
border:1px solid var(--line)}}.sw i{{flex:1}}
.cols{{display:grid;grid-template-columns:1fr 1fr;gap:4px 10px}}
.col{{display:flex;align-items:center;gap:6px;font-size:13px}}
.col input{{width:34px;height:26px;padding:0;border:1px solid var(--line);background:none}}
select{{font:inherit;padding:5px;width:100%;margin-bottom:6px;background:var(--bg);color:var(--ink);
border:1px solid var(--line);border-radius:6px}}
.bar{{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0}}
button.act{{font:600 15px system-ui;min-height:40px;padding:0 16px;border-radius:20px;
border:1px solid var(--ink);background:var(--bg);color:var(--ink);cursor:pointer}}
button.main{{background:var(--ink);color:var(--bg)}}
#warn li{{color:var(--warn)}}#ok{{color:#1a7f37}}
.prev{{display:flex;flex-direction:column;min-height:0}}
.prev iframe{{flex:1;border:1px solid var(--line);border-radius:8px;width:100%;background:#fff}}
@media (max-width:800px){{.wrap{{grid-template-columns:1fr;height:auto}}
.prev iframe{{height:80vh}}}}</style></head><body><div class="wrap"><div class="side">
<h1>Appearance</h1><p class="soft"><a id="back" href="/">« Settings</a> ·
Save writes <code>{file}</code> and sets <code>TURBO_APPEARANCE=file</code>.</p>
<h2>Preset</h2><div class="gallery">{gallery}</div>
<h2>Colours</h2><p class="soft">For the preset's own mode; the other mode is
derived like in the DSpace panel.</p><div class="cols">{pickers}</div>
<h2>Fonts</h2><label class="soft">Body<select name="body">{fonts}</select></label>
<label class="soft">Headings<select name="headings">{fonts}</select></label>
<h2>Light and dark</h2><label class="soft">Mode the colours above are for
<select name="mode"><option value="light">Light</option><option value="dark">Dark</option>
</select></label><label class="soft">Default for visitors<select name="default">{schemes}
</select></label><label class="col"><input type="checkbox" name="toggle" style="width:auto;height:auto">
Visitors can switch light/dark</label>
<h2>Contrast (WCAG AA)</h2><p id="ok" hidden>All text passes 4.5:1.</p><ul id="warn"></ul>
<div class="bar"><button class="act" type="button" id="reset">Reset to preset</button>
<button class="act main" type="button" id="save">Save</button></div><p id="msg"></p>
</div><div class="prev"><div class="bar" style="margin:0 0 8px">Preview:
<button class="act" type="button" data-mode="light">Light</button>
<button class="act" type="button" data-mode="dark">Dark</button></div>
<iframe id="frame" title="Preview"></iframe></div></div><script>{{
const T={token},P={presets},STYLE={style},SAMPLE={sample};let doc={start},mode=null;
const $=s=>document.querySelector(s),$$=s=>document.querySelectorAll(s);
const fill=()=>{{for(const i of $$('input[type=color]'))i.value=doc.colors[i.name]||'#000000';
$('[name=body]').value=doc.typography.body;$('[name=headings]').value=doc.typography.headings;
$('[name=mode]').value=doc.mode;$('[name=default]').value=doc.scheme.default;
$('[name=toggle]').checked=doc.scheme.toggle;
for(const b of $$('.preset'))b.setAttribute('aria-pressed',b.dataset.id===doc.preset)}};
const post=async(p,b)=>(await fetch(p+'?token='+T,{{method:'POST',
headers:{{'Content-Type':'application/json'}},body:JSON.stringify(b)}})).json();
let timer;const render=()=>{{clearTimeout(timer);timer=setTimeout(async()=>{{
const r=await post('/appearance/preview',doc);
const m=r.modes.includes(mode)?mode:r.attrs['data-bs-theme'];
const fonts=r.fonts.map(f=>'<link rel="stylesheet" href="/fonty/'+f+'.css">').join('');
const f=$('#frame'),y=f.contentWindow?f.contentWindow.scrollY:0;
f.srcdoc='<!DOCTYPE html><html data-bs-theme="'+m+'"><head><base href="'+location.origin+'/">'+fonts
+'<style>'+STYLE+r.css+'</style></head><body>'+SAMPLE+'</body></html>';
f.onload=()=>f.contentWindow.scrollTo(0,y);
const w=$('#warn');w.innerHTML='';for(const t of r.warnings){{const li=document.createElement('li');
li.textContent=t;w.append(li)}}$('#ok').hidden=r.warnings.length>0}},120)}};
for(const b of $$('.preset'))b.onclick=()=>{{doc={{preset:b.dataset.id,...structuredClone(P[b.dataset.id])}};
fill();render()}};
for(const i of $$('input[type=color]'))i.oninput=()=>{{doc.colors[i.name]=i.value;render()}};
for(const n of ['body','headings'])$('[name='+n+']').onchange=e=>{{doc.typography[n]=e.target.value;render()}};
$('[name=mode]').onchange=e=>{{doc.mode=e.target.value;render()}};
$('[name=default]').onchange=e=>{{doc.scheme.default=e.target.value;render()}};
$('[name=toggle]').onchange=e=>{{doc.scheme.toggle=e.target.checked;render()}};
for(const b of $$('[data-mode]'))b.onclick=()=>{{mode=b.dataset.mode;render()}};
$('#reset').onclick=()=>{{doc={{preset:doc.preset,...structuredClone(P[doc.preset])}};fill();render()}};
$('#save').onclick=async()=>{{$('#msg').textContent='Saving...';
const r=await post('/appearance/save',doc);$('#msg').textContent=r.message}};
$('#back').href='/?token='+T;fill();render();
}}</script></body></html>"""
