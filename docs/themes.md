# Themes: changing the look without changing code

A theme is a directory with two subdirectories. Point to it in `.env`:

    TURBO_MOTYW=/path/to/theme

```
motyw/
  templates/turbo/   templates you replace (only the ones you want to change)
  static/            images, fonts: {% static 'motyw/logo.svg' %}
```

A template from the theme takes precedence over the Turbo template with the same
name. Anything not in the theme stays the default. A ready example:
`motywy/przyklad/` (run with `TURBO_MOTYW=motywy/przyklad`).

A theme changes the look. To add a function (a button, a page, a block),
write a plugin instead (`docs/plugins.md`); both can be used together.

## From the simplest

1. **Only colours and fonts: `turbo/motyw.css`.** Usually you don't need a
   theme for this: colours and fonts come from the appearance settings
   (`docs/appearance.md`): the DSpace panel's appearance editor, a preset or
   `make web-configure`. A theme's `motyw.css` is appended after them, so it
   can still override the variables, per mode:

   ```css
   :root:where([data-bs-theme="light"]){--link:#7a1f3d;--wypelnienie:#7a1f3d}
   :root:where([data-bs-theme="dark"]){--link:#e59ab6}
   ```

   The variables are listed in `docs/appearance.md`.

2. **Header and footer: `turbo/_naglowek.html`, `turbo/_stopka.html`.** Logo,
   menu, library address. Copy the default file from `turbo/templates/turbo/`
   and change it.

3. **Extras in `<head>`: `turbo/_glowa.html`.** Favicon, a font from a file,
   analytics.

4. **Home page sections: `turbo/glowna/_<section>.html`** (`header`, `banner`,
   `search`, `news`, `communities`, `recent`); their order comes from the
   appearance settings (`docs/appearance.md`).

5. **Info pages: `turbo/info/strony/<name>.html`** serve `/info/<name>`.
   This is how a theme adds the pages its Angular theme has (a cookie policy,
   say) and replaces the text of the built-in ones (`privacy`,
   `end-user-agreement`). A theme page wins over the Site metadata, as a
   template in an Angular theme does. Without a theme page, `/info/<name>`
   goes to the panel. The template extends `turbo/info.html` and fills two
   blocks:

   ```django
   {% extends "turbo/info.html" %}{% load i18n %}
   {% block tytul %}{% get_current_language as J %}{% if J == "pl" %}Polityka cookies{% else %}Cookie policy{% endif %} · {{ nazwa_repozytorium }}{% endblock %}
   {% block info %}<h1>…</h1><p>…</p>{% endblock %}
   ```

   A child template renders only its blocks, so a variable such as `J`
   must be set inside each block that uses it.

   See `docs/differences.md` for the info pages Turbo leaves to the panel.

6. **Any page.** Every template in `turbo/templates/turbo/` can be replaced
   entirely, e.g. `rekord.html` (the item page), `_lista_wynikow.html` (one
   result in the search and browse lists), `szukaj.html`, `home.html`.
   Pieces starting with `_` are shared by many pages, so a change applies
   everywhere.

## Good to know

- The CSS is inlined in the page (`<style>`), not a separate file: zero
  extra requests. Keep `motyw.css` small. Put large images in `static/`.
- Files from `static/` are served right away, without `collectstatic`
  (WhiteNoise).
- Page cache: the key contains a hash of the template and theme files taken at
  startup. After changing the theme, **restart Turbo** (e.g. `kill -HUP` on
  gunicorn), and old pages in the cache will stop being used.
- Interface texts are English `{% translate %}` strings with translations in
  `locale/` (see `docs/i18n.md`); facet, sort and browse labels use the same
  i18n keys as dspace-angular (`turbo/angular_labels.py`). New text in a theme
  template: wrap it in `{% translate %}` and run `make messages`, or keep it
  in one language.
- Templates use the ordinary Django template language: `{{ zmienna }}`,
  `{% if %}`, `{% for %}`. One-line comment `{# … #}` (each line
  separately).

## What theme templates get

Besides the page context, a few things exist mainly for themes:

- **Communities on the home page and in the community list** (`Wezel`):
  `w.nazwa`, `w.krotki_opis`, `w.sciezka`, `w.handle` and `w.liczba`, the
  number of items an anonymous visitor can see in that community or collection
  (the same as `archivedItemsCount` in the REST API; one Solr query per page).
- **Bilingual names** such as `Wydział Zarządzania / Faculty of Management`:
  `{{ w.nazwa|czesc_nazwy }}` (load `turbo`) shows the part in the interface
  language. The parts follow `TURBO_LANGUAGES` order; give another order as an
  argument: `{{ w.nazwa|czesc_nazwy:"en,pl" }}`. A name without ` / ` stays as
  it is; another language gets the first part.
- **Translations**: a theme may have its own `locale/<lang>/LC_MESSAGES/django.mo`
  (and `.po`). It takes precedence over Turbo's own translations, so a theme
  can both translate its new texts and reword Turbo's. Compile with
  `django-admin compilemessages` in the theme directory.
- **Appearance**: an `appearance.json` in the theme directory is used without
  any `TURBO_APPEARANCE*` setting (colours, layout, and whether visitors get
  the light/dark switch: `scheme.toggle`).
- **Fonts**: `TURBO_APPEARANCE_FONTS=0` ignores the fonts from the appearance
  settings (system fonts, nothing downloaded), so that the theme's
  `motyw.css` sets `--czcionka` and `--czcionka-naglowkow` itself.
