# Appearance: colours, dark mode, fonts, layouts and branding

Turbo takes its colours, light/dark mode and fonts from the same settings as
the dspace-iplweb Angular frontend, so both look alike without extra work. The
CSS is generated on the server from a small JSON document (the "theme
document", schema `engine/theme.model.ts` of the appearance engine) and
inlined into every page; there is no Bootstrap and no JavaScript is needed.

## Where the settings come from

`TURBO_APPEARANCE` in `.env` (default `panel`, or `file` when the theme in
`TURBO_MOTYW` has an `appearance.json`):

| Value | Source |
|---|---|
| `panel` | The Site metadata field `dspace.cms.theme`, written by the appearance editor in the DSpace panel. Read with the read-only role, at most every 30 s. Without it: the `dspace` preset (classic DSpace 10). |
| a preset id | One of the 16 presets of the appearance editor: `dspace` (the original DSpace look), `university`, `gallery`, `minimal`, `archive`, `modern`, `library`, `night`, `journal`, `heritage`, `brutalist`, `nordic`, `accessible`, `lab`, `avantgarde`, `editorial`. |
| `file` | `TURBO_APPEARANCE_FILE` (default: the theme's `appearance.json`, else `appearance.json` in the Turbo directory; a missing file stops Turbo at start): `{"preset": "night", "colors": {"link": "#ff8800"}}`, i.e. a preset plus overrides, in the same schema. |

Turbo never writes the Site metadata. To change the panel's theme, use the
panel; to give Turbo its own look, use a preset or a file.

A bad value never breaks the page: like the Angular engine's `validateTheme`,
unknown or invalid fields fall back to the preset (or DSpace's defaults),
numbers are clamped and colours are accepted only as `#hex`, `rgb()`/`rgba()`
or `transparent`. Problems are logged at INFO level (`turbo.wyglad`).

A theme (`TURBO_MOTYW`, `docs/themes.md`) can still override everything:
its `motyw.css` comes after the generated CSS.

## Configurator

`make web-configure` has an **Appearance** page: a gallery of the presets,
colour pickers (primary, accent, links, background, surfaces, text, muted text,
borders, header, menu and footer), body and heading fonts, the light/dark
default and whether visitors can switch. The preview on the right is a sample
page styled with Turbo's own `style.css` and the CSS Turbo would generate, so
it works without a running Turbo. Contrast below WCAG AA (4.5:1 for text) is
listed under the pickers. **Save** writes `appearance.json` with the preset and
only what you changed, and sets `TURBO_APPEARANCE=file`. Restart Turbo to
apply. The page has the same protection as the rest of the configurator
(127.0.0.1 only, one-time token); only the public font files are served
without the token, for the preview.

`make configure` (terminal) only asks for `TURBO_APPEARANCE`: `panel`, `file`
or a preset id.

## How the colours are computed

The same way as the Angular engine (`engine/color.ts`, `palette.ts`,
`render.ts`), ported to Python in `turbo/wyglad/`; `tests/test_wyglad.py`
checks every preset in both modes against vectors exported from the
TypeScript engine (`make appearance-export`, `bin/appearance_export.mts`):

- `colors` are the colours of the theme's own `mode`; the other mode uses
  `scheme.alternate` where given and derives the rest (`oppositeColors`),
  then `settle` fixes anything that would be unreadable.
- Buttons, badges and the current page use `solidFill(primary)` with
  `textOn(fill)`; link hover is `link` moved 18 % away from the background;
  header hover is the accent when it reads at least as well as the header
  text, otherwise the header text moved 25 % away; cards in dark mode are the
  background lightened 5 %.
- Footer by `footer.variant`: `light` = surface/text, `dark` = a darkened
  footer colour when it is not dark already, `minimal` = page background and
  muted text, otherwise `footerBg`/`footerText`; `centered` centres it.
- Typography: `body` and `headings` fonts, `baseSize`, `headingWeight`,
  `headingCase`, `headingSpacing`, `lineHeight`. Shape: `radius`, `buttons`
  (rounded/pill/square), `shadow`, `density`. `layout.width`,
  `header.accentBar`.

Generated variables (use them in a theme's `motyw.css`): `--tlo` (page
background), `--karta` (cards), `--powierzchnia` (surfaces), `--tekst`,
`--cichy` (muted), `--linia` (borders), `--link`, `--link-hover`, `--akcent`,
`--wypelnienie`/`--wypelnienie-tekst` (buttons, badges),
`--plakietka`/`--plakietka-tekst` (item count badges, Angular's
`bg-secondary`: `secondary` in `render.ts`), `--pole-tlo` (form
fields), `--naglowek-tlo`/`--naglowek-tekst`/`--naglowek-hover`,
`--menu-tlo`/`--menu-tekst`, `--stopka-tlo`/`--stopka-tekst`/`--stopka-link`,
`--zaznaczenie`, `--akcent-tlo`, and the mode-independent `--czcionka`,
`--czcionka-naglowkow`, `--waga-naglowkow`, `--interlinia`, `--promien`,
`--promien-przycisku`, `--cien`, `--gestosc`, `--szerokosc`, `--pasek-akcentu`.

## Layouts

The rest of the theme document is applied as well, with the same
`data-ap-*` attributes on `<html>` as Angular and the CSS in `style.css`
(the counterpart of `engine/layouts.ts`):

- `header.variant`: `classic`, `centered` (logo above a full-width menu
  bar), `compact`, `side` (a column on the left on wide screens), `bottom`
  (fixed at the bottom), `overlay` (over the home page banner);
  `header.logoHeight`, `header.sticky`, `header.accentBar`.
- `home`: see below.
- `header.megaMenu`: see [Menu](#menu-and-mega-menu).
- `results.layout` (`list`, `compact`, `cards`, `gallery`),
  `results.columns`, `results.thumbnails` and `results.filters` (`left`,
  `right`, `top`, `hidden`) on search and browse result lists. Results
  without a thumbnail get a "No Thumbnail Available" placeholder in `cards`
  and `gallery`, like Angular's `ds-thumbnail`; with `results.thumbnails`
  off the thumbnails (and placeholders) are hidden except in `gallery`.
- `item.layout`: see [Item pages](#item-pages).
- `footer.variant`, `layout.width` (the same container widths per breakpoint
  as Bootstrap/Angular), `shape` (radius, button style, shadows, density).

Not applied: the panel's custom CSS (`customCss`), which targets Angular's
markup.

## Menu and mega menu

The header menu has the same items as Angular's public menu:
*Communities & Collections*, *All of DSpace* (a drop-down with the browse
indexes from `/api/discover/browses`, in the same order: *By Issue Date*,
*By Author*, …) and *Statistics* (hidden when
`DSPACE_USAGE_STATISTICS_ADMIN_ONLY=1`). *Log in* sits next to the language
and light/dark switches, as in Angular. If REST does not answer, the
drop-down lists DSpace's default indexes.

Drop-downs are `<details>`/`<summary>`: they open with a click, Enter or
Space without JavaScript. A few lines of JavaScript add the rest of the
usual behaviour: one open at a time, closed by a click elsewhere, by Esc
(focus returns to the menu item) and when the keyboard focus leaves them.

- `header.megaMenu` (`data-ap-mega`): on screens of 768 px and more the
  drop-down becomes a full-width panel under the header, with the links in
  a grid and an accent line on top (as `engine/layouts.ts`); not with the
  `side` and `bottom` headers, like Angular. Hover colours are
  `navHoverBg`/`navTextHover` of the engine (`--menu-hover-tlo`,
  `--menu-hover-tekst`).
- Below 768 px the menu folds into a ☰ button (again `<details>`) that opens
  it under the header (above it with the `bottom` header), with *Log in* at
  the end. Menu items never wrap inside; below 992 px the header search box
  moves to its own row, so nothing overflows at 320–430 px in any header
  variant.

## Item pages

`item.layout` arranges the simple item page (`/items/…`, `/entities/…`, every
entity type) like Angular's variants. Turbo's left column (thumbnail, files,
links) plays the part of Angular's `col-md-4`, the right one (metadata,
relations, collections) of `col-md-8`:

| Layout | What it does |
|---|---|
| `classic` | Turbo's own page: a 16rem column on the left, metadata on the right. |
| `wide` | A wider container (up to 1440 px) and columns of 1/3 and 2/3. |
| `reversed` | Metadata on the left (2/3), thumbnail and files on the right (1/3) behind a line. |
| `reading` | One narrow column (860 px), larger text; thumbnail, files and links in a row above the metadata. |
| `hero` | The thumbnail big on a full-width band (`--hero-tlo`), files and links in three columns under it, then the metadata. |

The full item page (`/full`) is the same in every layout, as in Angular.

## System-wide alert

The alert set in the panel (*Admin → System-wide alerts*) is shown as a
strip above the header on every page, like Angular's
`ds-system-wide-alert-banner`: the message (HTML, cleaned with nh3) and,
when the alert counts down to a date, "In 2 day(s), 3 hour(s) and 5
minute(s):" before it. Turbo reads the active alert from REST
(`/api/system/systemwidealerts/search/active`, the endpoint Angular uses; the
`systemwidealert` table is not among the read-only role's grants) at most
every 30 s; when REST does not answer there is no strip.

The page cache keys on the alert (its id, text and date), so a new or
removed alert shows at once. While a countdown runs the key also has the
current minute: a cached page never shows a stale countdown, even without
JavaScript; with JavaScript the countdown ticks on its own and disappears at
zero.

## Images: banner, logo and favicon sizes

The files in `branding/` are used as they are, however big. The banner of
the demo is 3840×2160 and 6 MB, the logo 472×472 (187 KB) for a 40 px
header, the favicon 1715×1562 (408 KB). Turbo therefore makes smaller copies
with Pillow (`turbo/obrazy.py`):

- banner: 640, 1280, 1920 and 2560 px wide, WebP and JPEG (`<picture>` with
  `srcset` and `sizes`: the full width, or half of it in the `split` banner),
  with the original's `width`/`height` and `fetchpriority="high"`; the
  original is added to `srcset` only when it is not wider than 2560 px;
- raster logo: 1× and 2× the header's `logoHeight`, WebP and PNG (keeps
  transparency); SVG stays as it is;
- `favicon.png`: 32 px (browser tab) and 180 px (Apple touch icon), square.

Copies are made on the first request for them and written to
`TURBO_MEDIA_CACHE_DIR` (default `media-cache/` in the Turbo directory; the
Docker image creates `/app/media-cache` for the `turbo` user and
`deploy/compose.turbo.yml` keeps it in the `turbo-media` volume). Names
contain the hash of the source file and the quality, so a new file gets new
addresses and old copies can be deleted at any time. They are served at
`/__turbo__/obraz/<name>.<hash>.<width>.<format>` with a one-year immutable
cache; only the widths listed above are accepted. With an empty
`TURBO_MEDIA_CACHE_DIR` (or a directory Turbo cannot write) the originals are
used.

Measured on the demo home page (`dspace` preset, Chromium):

| Screen | Before | After |
|---|---|---|
| Phone, 390 px, DPR 2–3 | 6.35 MB (banner 6.17 MB + logo 187 KB) | 235 KB (banner 1280 px WebP 234 KB + logo 1 KB) |
| Desktop, 1280 px, DPR 1 | 6.35 MB | 234 KB |
| Desktop, 1280 px, DPR 2 | 6.35 MB | 889 KB (2560 px WebP) |

## Home page

The sections and their order come from `home.order` (sections missing from it
are hidden, `news` is added to themes saved before it existed, like in
Angular). Each section is a template that a theme can replace:
`turbo/glowna/_<section>.html`.

| Section | Content |
|---|---|
| `header` | Site text *Home page header* (`dspace.cms.home-header`, UI language, then English) |
| `banner` | Site text *Home page text* (`dspace.cms.home-news`) over the banner image; `home.banner`: `image`, `tall`, `split` (text left, image right), `plain` (primary colour, no image), `none` |
| `search` | The search box; `home.search`: `standard` or `large` |
| `news` | Latest news, see `docs/news.md`; `TURBO_HOME_NEWS` (default 5, 0 = off) |
| `communities` | Top-level communities, `TURBO_HOME_COMMUNITIES` (default 5) per page with a pager (`?tl.page=2`, as Angular); `home.communities`: `list` or `cards` |
| `recent` | Recent submissions; `home.recent`: `list`, `cards` or `scroller`; `TURBO_HOME_RECENT` (default 5) |

The banner image comes in several widths (see [Images](#images-banner-logo-and-favicon-sizes)),
with its `width`/`height` and `fetchpriority="high"`, so the page does not
jump. Headings in the banner text (for example an `<h2>` above the title)
take the banner's text colour, never the muted grey of headings on item
pages; the contrast test covers them for every preset, in both modes and
every banner style.

An invalid number in `TURBO_HOME_NEWS`, `TURBO_HOME_RECENT` or
`TURBO_HOME_COMMUNITIES` does not stop Turbo: it logs a warning and uses the
default.

## Logo, favicon and banner

The same files as the dspace-iplweb frontend (`docs/site.md` there):
`branding/logo.{svg,png,jpg,jpeg,webp,gif}` (SVG wins),
`branding/favicon.{svg,ico,png}` (PNG is also the Apple touch icon) and
`branding/banner.{jpg,jpeg,webp}` in the site directory. A photo credit for
the banner goes into `branding/banner-credit.html` next to the banner (for
example `Photo by <a href="…">@author</a>`); it is shown in the corner of the
banner like Angular's `small.credits` (which always credits the upstream
DSpace photo), not in the `plain` style. Point
`TURBO_SITE_DIR` at the same directory (read-only; `deploy/compose.turbo.yml`
mounts `${SITE_DIR:-./site}` at `/site`). Missing files are looked up in the
theme's `branding/` directory (`TURBO_MOTYW`); without a logo the header shows
the repository name, without a banner image the banner uses a plain
background.

The files are read once per process (restart Turbo after changing them, as
for the frontend) and served at `/__turbo__/branding/<name>.<hash>.<ext>` with
a one-year immutable cache: a new file gets a new address.

## Light and dark mode

Exactly like Angular: `<html data-bs-theme="light|dark" data-ap-scheme="…">`,
with both modes in the CSS when `scheme.toggle` is on or `scheme.default` is
`system`. The visitor's choice is the `dsColorScheme` cookie (the same cookie
as Angular, so the choice carries over between the panel and Turbo on one
domain). The header button switches instantly with JavaScript and, without
it, posts a form to `/__turbo__/tryb`. The server reads the cookie too, so
pages are rendered in the right mode from the first byte; the page cache key
includes the mode and the theme version.

## Fonts

All fonts are self-hosted, like in the Angular frontend: `make fonts`
(`bin/fonts.py`) downloads the pinned `@fontsource-variable` packages listed
by the engine from the npm registry, keeps the Latin and Latin Extended
subsets and writes `turbo/static/turbo/fonty/` (not in git; the Docker image
does this at build time). Visitors' browsers load fonts from Turbo only, and
only the one or two the theme uses. Without the files Turbo uses the fallback
stacks (system UI, Georgia, …). Licences: `fonty/LICENSES/`.

## Letting visitors pick a preset

`TURBO_THEME_PICKER=1` (off by default) adds a preset selector to the footer,
for demos. It sets the `turboTheme` cookie (form + redirect, works without
JS); "Repository settings" removes it. The page cache keys on it.
