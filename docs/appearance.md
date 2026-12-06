# Appearance: colours, dark mode, fonts, layouts and branding

Turbo takes its colours, light/dark mode and fonts from the same settings as
the dspace-iplweb Angular frontend, so both look alike without extra work. The
CSS is generated on the server from a small JSON document (the "theme
document", schema `engine/theme.model.ts` of the appearance engine) and
inlined into every page; there is no Bootstrap and no JavaScript is needed.

## Where the settings come from

`TURBO_APPEARANCE` in `.env` (default `panel`):

| Value | Source |
|---|---|
| `panel` | The Site metadata field `dspace.cms.theme`, written by the appearance editor in the DSpace panel. Read with the read-only role, at most every 30 s. Without it: the `dspace` preset (classic DSpace 10). |
| a preset id | One of the 16 presets of the appearance editor: `dspace` (the original DSpace look), `university`, `gallery`, `minimal`, `archive`, `modern`, `library`, `night`, `journal`, `heritage`, `brutalist`, `nordic`, `accessible`, `lab`, `avantgarde`, `editorial`. |
| `file` | `TURBO_APPEARANCE_FILE` (default `appearance.json` in the Turbo directory): `{"preset": "night", "colors": {"link": "#ff8800"}}`, i.e. a preset plus overrides, in the same schema. |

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
`--wypelnienie`/`--wypelnienie-tekst` (buttons, badges), `--pole-tlo` (form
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
- `results.layout` (`list`, `compact`, `cards`, `gallery`),
  `results.columns`, `results.thumbnails` and `results.filters` (`left`,
  `right`, `top`, `hidden`) on search and browse result lists.
- `footer.variant`, `layout.width` (the same container widths per breakpoint
  as Bootstrap/Angular), `shape` (radius, button style, shadows, density).

Not applied yet: `item.layout` (Turbo keeps its own item page), the mega
menu (Turbo's menu has no drop-downs) and the panel's custom CSS
(`customCss`), which targets Angular's markup.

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
| `communities` | Top-level communities; `home.communities`: `list` or `cards` |
| `recent` | Recent submissions; `home.recent`: `list`, `cards` or `scroller`; `TURBO_HOME_RECENT` (default 5) |

The banner image is one file for all widths (like in Angular), sent with its
`width`/`height` and `fetchpriority="high"`, so the page does not jump.

## Logo, favicon and banner

The same files as the dspace-iplweb frontend (`docs/site.md` there):
`branding/logo.{svg,png,jpg,jpeg,webp,gif}` (SVG wins),
`branding/favicon.{svg,ico,png}` (PNG is also the Apple touch icon) and
`branding/banner.{jpg,jpeg,webp}` in the site directory. Point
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
