# Deliberate differences from dspace-angular and the REST API

Turbo aims to show an anonymous visitor the same thing dspace-angular does,
at the same addresses. This page lists every place where it does not, on
purpose, and why. Other documents link here instead of repeating the
reasoning. A difference that is not on this list is a bug.

## Responses

### Withdrawn items: HTTP 410

A withdrawn item (`item.withdrawn = true`) gets a tombstone page with
**HTTP 410 Gone**, with no metadata except the handle.

DSpace 10 REST returns a withdrawn item to an anonymous user with 200
(`withdrawn: true`), and dspace-angular shows only the alert "This item has
been withdrawn" without metadata (`item-page.component.html` renders the item
only when `!item.isWithdrawn`, or for administrators), also with 200. Turbo
shows the same content, but with 410: search engines drop the page instead of
keeping an empty one in their index. The parity test accepts this pair (REST
200 with `withdrawn: true`, Turbo "withdrawn").

### Unknown addresses: a real 404

Where Angular answers 200 with a "page not found" message, Turbo answers
**404**. Of the 59 test URLs
taken from Angular's routes, these are the 3 that end differently.

## Visibility

### Files in bundles an anonymous user cannot read

A file is listed and downloadable only when the anonymous user has READ on
the **bitstream and on its bundle**. REST lists to an anonymous user only the
bundles it may read (a common setup: `ORIGINAL` without READ, `THUMBNAIL`
with READ), but on download it checks only the bitstream's own policy. Turbo
is stricter on purpose: it never serves a file the visitor cannot see on the
list. Details: `docs/specification.md`, chapter 5.

### Duplicated metadata positions

When two values of one field share a `place`, REST shows one of them,
arbitrarily (`MetadataConverter` keeps a `TreeSet` by `place`). Turbo shows
the one with the lowest `metadata_value_id`, so the page is the same every
time.

## Info pages (`/info/*`)

| Angular | Turbo |
|---|---|
| `/info/privacy` | served: the theme's page (`turbo/info/strony/privacy.html`), otherwise `dspace.cms.privacy-statement` of the Site object, otherwise dspace-angular's default text |
| `/info/end-user-agreement` | served: the theme's page, otherwise `dc.rights` of the Site object, otherwise the default text; **without** the "I have read and I agree" form (below) |
| other pages of an Angular theme (e.g. `/info/cookies` in the WSB-NLU fork) | served when the Turbo theme has `turbo/info/strony/<name>.html` with the same text (`docs/themes.md`) |
| `/info/accessibility` | **redirect to the panel** (below) |
| `/info/feedback` | **redirect to the panel** (below) |
| `/info/coar-notify-support` | redirect to the panel |

- **A theme page wins over the Site metadata.** In Angular a theme that
  replaces an info page's template shows its own text whatever is in the
  Site metadata (the WSB-NLU fork does this for the privacy policy and the
  repository rules). A Turbo theme page does the same, so both frontends
  show the same text.
- **The end user agreement form.** Angular shows a checkbox and "Save" under
  the agreement; it records the acceptance in the logged-in user's profile
  Turbo has no accounts and writes
  nothing, so it shows only the text. Acceptance happens in the panel, where
  DSpace asks for it on login and submission anyway.
- **Accessibility settings** (`/info/accessibility`) save preferences (a
  cookie, or the profile of a logged-in user) that only Angular reads. Turbo
  sends the visitor to the same page in the panel. For an accessibility
  widget on Turbo's own pages see the `dostepnosc` plugin
  (`docs/plugins.md`).
- **The feedback form** (`/info/feedback`) writes data (it sends an e-mail
  through the REST API), so it stays in the panel, like every other form.

## Cookie consent

Angular uses its own consent dialog (Orejime/Klaro) with its own cookie.
Turbo uses the `zgoda_cookies` plugin (`docs/plugins.md`): a banner with
"Accept" and "Only necessary" and the `turbo_zgoda` cookie. The footer's
"Cookie settings" link opens Turbo's banner again (Angular's opens its
dialog); without the plugin the link is not shown. The two choices are
separate: Turbo and the panel are different domains and cannot read each
other's cookies.

## Look

- **No Bootstrap.** Turbo has its own small stylesheet driven by the same
  appearance settings as Angular (`docs/appearance.md`). Custom CSS written
  for Angular's markup (the panel's `customCss`, `site/css/`) is not applied;
  a Turbo theme (`docs/themes.md`) restyles Turbo's own markup.
- **Item count badges** (community list, sub-communities and collections,
  facets, browse values) use the colour Angular gives `bg-secondary`: from
  the appearance engine (`secondary` in `render.ts`) when the appearance
  settings apply, otherwise Bootstrap's `#495057`. A theme sets
  `--plakietka`/`--plakietka-tekst` in its `motyw.css` when its Angular theme
  uses another colour (the WSB-NLU theme: the university's navy `#0B335C`,
  the same in its Angular theme).
- **Icons** are the Font Awesome Free icons Angular shows (`turbo/ikony/`),
  inlined as SVG; the icon font is not loaded.

## Header

- **Languages.** The globe lists only the languages Turbo is configured for
  (`TURBO_LANGUAGES`); Angular lists every language it ships. Choosing one
  sets the same `dsLanguage` cookie.
- **No logged-in state.** Turbo has no sessions, so its header never shows a
  user menu or "Log out": a logged-in user works in the panel. "Log in" is
  the `logowanie` plugin's dropdown (below) or a link to the panel's login
  page; on narrow screens it is always the link, as in Angular.
- **Light/dark switch.** Shown only when the appearance settings allow it
  (`scheme.toggle`), next to the language switch.

## Search page

The layout, labels, sort options (from the discovery configuration) and
results-per-page choices (1, 5, 10, 20, 40, 60, 80, 100; 10 by default) are
Angular's, at the same addresses (`spc.sf`, `spc.sd`, `spc.rpp`, `f.<facet>`,
`f.<facet>.min/max`, `view=grid`). The differences:

- **Only items.** Turbo searches items (`dsoType=ITEM`); Angular's default
  search also lists communities and collections, so its total is higher by
  their number (WSB-NLU test, 06.12.2026: 11171 in Angular, 11041 in Turbo,
  the same as REST with `dsoType=ITEM`).
- **Without JavaScript** everything still works: facets fold with
  `<details>`, a checkbox is a link, "Show more" and "Collapse" are links
  (`fp.<facet>=<pages>` in the address), the sort and per-page lists have a
  "Submit" button, and a facet's search field submits the typed text as an
  `f.<facet>=<text>,query` filter. With JavaScript the lists apply on change
  and results are swapped in place (HTMX).
- **Date facet**: "Start"/"End" fields and the year ranges, without
  Angular's slider.
- **Scope selector** is a plain `<select>` of all communities and
  collections (indented by depth) instead of Angular's searchable dialog;
  it sets the same `scope` parameter.
- **Result rows** follow `ds-item-search-result-list-element` (thumbnail or
  placeholder, type badge, title, "(publisher, date) authors", three-line
  abstract with "Show more"). People come from the same fields in the same
  order as Angular's `searchResult.authorMetadata` (`dc.contributor.author`,
  `dc.creator`, then the other `dc.contributor.*` alphabetically), joined
  with "; " in one line: the first five until "Show more", then all (the grid
  view lists all, after the date, joined with ", "). Without JavaScript the
  abstract and all people are shown in full. The same rows are used for browse lists and, in the `list` layout,
  for "Recent submissions".
- **RSS button** links to the same DSpace OpenSearch Atom feed as Angular.
  With the `kanaly` plugin, its "Export" menu (BibTeX, RIS, CSV, Atom) sits
  just left of it on the same line; Angular has no export there.
- **Breadcrumbs** start with "Home" and end with the current page, as in
  Angular; long names are cut at 24 characters (Angular cuts by width).

## Accessibility widget (`dostepnosc` plugin)

The plugin loads the same provider script with the same attributes as the
WSB-NLU fork's `UserWayService` (`docs/plugins.md`). The fork also adds a
`<noscript>` sentence in English; Turbo does not, since the widget cannot
work without JavaScript anyway.

On WSB-NLU the widget loads at once, without waiting for cookie consent
(`TURBO_DOSTEPNOSC_BEZ_ZGODY=1`), as in Angular: the user's decision of
07.12.2026, for the test server and production.

## Everything that writes data

Logging in, submitting and editing, workflow, administration, request-a-copy
and the feedback form are answered with a redirect to the same path on the
panel (`docs/specification.md`, chapter 4). This is the split Turbo is built
on, not a gap.

### Logging in from Turbo's header (`logowanie` plugin, prototype)

With the `logowanie` plugin the "Log in" dropdown in Turbo's header logs in
with a password directly against the REST API, and the panel takes over the
session (`docs/plugins.md`, section `logowanie`). Everything after the login
still happens in the panel.

**Deliberate, temporary risk.** The hand-over relies on DSpace 10.1's
`OidcLoginFilter` (`/server/api/authn/oidc`) not checking whether OIDC is
enabled: an already authenticated request gets its token back in the
`Authorization-cookie`, as after a Shibboleth or ORCID login. This is
undocumented behaviour, not an API. If a later DSpace adds the check
(`isEnabled()`), the hand-over stops working: the dropdown says "The login
could not be completed" and links to the panel's login page; nothing else
breaks. Check it on every DSpace upgrade, and replace the prototype with a
supported hand-over before relying on it in production.

## Elsewhere

- Citation export (`cytowania` plugin) compared with the WSB-NLU fork's
  citation-js export: `docs/plugins.md`, section `cytowania`.
- Handle server compared with CNRI's: `docs/handle-server.md`.
