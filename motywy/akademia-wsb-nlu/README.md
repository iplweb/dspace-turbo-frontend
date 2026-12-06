# Theme: Akademia WSB-NLU

The look of the WSB-NLU repository (the dspace-angular branch
`akademia-wyglad-10`) for Turbo, done with the theme mechanism only
(`docs/themes.md`): no change to Turbo's code.

## Turning it on

In Turbo's settings (`/etc/turbo/turbo.env` with the systemd unit from
`deploy/systemd/`):

    TURBO_MOTYW=motywy/akademia-wsb-nlu
    TURBO_HOME_COMMUNITIES=50

The theme's `appearance.json` is used without `TURBO_APPEARANCE*`.

then `manage.py collectstatic` (if you serve `staticroot/`) and restart
Turbo. `TURBO_HOME_COMMUNITIES=50` puts all top-level communities on one page
of tiles, without a pager.

## What is where

| Path | What |
|---|---|
| `appearance.json` | Colours (navy #0B335C, gold #B68E55), light mode only, header with a 50 px logo, home page order (banner, news, communities, recent). Fonts set to `system`, so Turbo loads no font of its own; Outfit comes from `motyw.css`. |
| `branding/` | `logo.svg` (horizontal logo), `favicon.svg`, `favicon.png` (180 px), `banner.jpg` (temporary photo from the university website, to be replaced by marketing). Replace a file to change it. |
| `static/motyw/` | Outfit (`fonty/`, SIL OFL), the white footer logo, the tree used as the "no thumbnail" placeholder, 11 Font Awesome Free icons (`ikony/`, CC BY 4.0). |
| `templates/turbo/motyw.css` | Everything else: font, link hover #8C6A3B, header, the banner card, tiles, footer, item page headings. |
| `templates/turbo/glowna/_banner.html` | Banner from proposal 2: a light card (#EAEAEA) with "Repozytorium Instytucjonalne", "AKADEMIA WSB-NLU", a description and a search box, a photo with rounded corners next to it. |
| `templates/turbo/glowna/_communities.html` | Communities as large coloured tiles (proposal 4). |
| `templates/turbo/_stopka.html` | Footer identical to Angular's (`src/app/footer/footer.component.html`): white logo, university links, the same info links in the same order (privacy, cookie policy, accessibility, rules, feedback, cookie settings), address, and the bottom line with "aktualizacja iplweb.pl" and "dspace turbo frontend" (the same line is in the Angular footer). "Ustawienia plików cookies" opens the `zgoda_cookies` banner, so it is shown only with that plugin. |
| `templates/turbo/info/strony/` | Info pages with the fork's text (`src/app/info/*/…-content.component.html`): `privacy`, `cookies`, `end-user-agreement`; titles from the fork's i18n. The text is Polish only, as in Angular. `/info/accessibility` and `/info/feedback` go to the panel (Turbo's `docs/differences.md`). |
| `przyklad-wdrozenia/turbo.env.przyklad` | The settings used on the WSB-NLU test host (Turbo without Docker). The systemd unit is Turbo's own `deploy/systemd/turbo.service`, unchanged. |

Item count badges are `#495057` (`--plakietka` in `motyw.css`), as the WSB
panel paints Bootstrap's `bg-secondary`.

Texts in the theme's templates are in Polish and English inline
(`{% if J == "pl" %}`), so the theme needs no translation files.

## Limits of a theme (no core change)

- **Tile colour and icon** are chosen in `motyw.css` by the community's UUID
  (`.kafel[data-zbior="…"]`); the template context has no handle. Another
  community gets the folder icon and a colour from the palette by position.
  The UUIDs are those of the WSB-NLU database (the test host is a copy of
  production).
- **Item counts** on the tiles come from one request to the DSpace REST API
  in the browser (`/server/api/core/communities/search/top`,
  `archivedItemsCount`, the same number Angular shows). Without JavaScript,
  or when REST is not on the same domain under `/server`, the tiles have no
  number.
- **Bilingual names** ("Prace dyplomowe / Diploma Theses"): a few lines of
  JavaScript keep the part in the interface language; without JavaScript the
  whole name is shown.
