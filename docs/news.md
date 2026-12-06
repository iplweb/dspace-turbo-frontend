# News

Turbo shows the news of the dspace-iplweb repository (written by
administrators in the Angular UI, *Administration → News*) the same way as the
Angular frontend. Turbo only reads them.

- **Home page block** (section `news` of the appearance theme, see
  `docs/appearance.md`): the latest `TURBO_HOME_NEWS` items (default 5, 0 hides
  the block) for the visitor's UI language, pinned first, each with its date,
  title, the first sentences of the text and *Read more*, plus *All news*.
  Without items the block is not rendered.
- **`/news`**: all items, pinned first, then newest first, 10 per page
  (`/news?page=2`).
- **`/news/<address>`**: one item with its own `<title>`, meta description and
  OpenGraph tags (`og:title`, `og:description`, `og:type=article`, `og:url`,
  `og:site_name`, `article:published_time`, `og:image` from the first image
  with an absolute address). Unknown addresses, hidden items and items in
  another UI language answer 404.

## Storage

Each item is one value of the repeatable Site metadata field
`dspace.cms.news`, a JSON object:

```json
{"id": "k3v9x0a1b2c3", "title": "New version of the repository", "date": "2026-12-05",
 "html": "<p>…</p>", "lang": "", "pinned": false, "hidden": false,
 "slug": "new-version-of-the-repository"}
```

`turbo/aktualnosci.py` parses and orders them like `news.model.ts` of the
frontend (invalid values and repeated ids or addresses are skipped). The text
is cleaned with nh3 using the frontend's allow-list: paragraphs, headings
(`<h1>` becomes `<h2>`), emphasis, lists, quotes, code, tables, links
(`http(s)`, `mailto`, `tel` or paths of this site; `target="_blank"` gets
`rel="noopener noreferrer"`) and images (`http(s)` or paths of this site).
Excerpts and the meta description are plain text.

The pages are cached with the Site metadata fingerprint: a saved item shows
at once. `tests/test_aktualnosci.py` compares the items with the REST API
(Site object) and the order of titles with the Angular `/news` page.
