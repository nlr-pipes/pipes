# Examples Browser: Row Detail + Location Type Classification — Design

Short design for two small, related changes to the already-shipped Catalog Examples
Browser (ADR 0028): `pipes/catalog/views/CatalogExamplesView.py`,
`pipes/catalog/templates/catalog-examples.html`,
`pipes/family/contrib/ifac/collection_views.py`.

## Intent & why

The Examples table currently shows only a subset of each example's fields (name,
category, provider, location, private/NDA, direction, model, group). Every other field
(`description`, `data_format`, `resource_url`, `model_years`, `weather_years`, `units`,
`scenarios`) is already computed by `extract_catalog_data_example_row` and present in
each row dict — it's just never rendered. The user wants to see it without leaving the
page.

Separately, `location_type` today uses a structured location's `system_type` value
verbatim as the filter/badge value (free text, e.g. "S3", "SharePoint") and buckets every
bare string under one label, "Unstructured (string)" — which incorrectly lumps a real URL
(e.g. `https://oedi-data-lake.s3.amazonaws.com/ATB/electricity/csv/2024/v3.0.0/ATBe.csv`)
in with a plain non-URL string. The user wants exactly three fixed categories instead of
free-text system types, with strings split by whether they're a link.

## Goals

- Clicking an example row reveals its remaining fields in place — no new URL, no new
  backend call (the data is already in the rendered row).
- `location_type` becomes a fixed, 3-value taxonomy (plus "Not specified" for a missing
  location, unchanged from today): **Location Object** (a structured `DatasetLocation`
  dict), **Link** (a string that is a URL), **String** (a string that isn't a URL). This
  replaces today's per-`system_type` free-text values.
- The `system_type` detail that today was the badge value moves into the existing
  secondary display line, so it isn't lost — just no longer a filter dimension.
- A `location_display` value classified as **Link** renders as a clickable `<a href>` in
  the table.

## Non-goals

- No new URL, view, or stable per-example identifier — explicitly ruled out (see
  Approaches). This isn't a backend change at all for the row-detail feature; every field
  the expanded row shows is already in the existing row dict.
- No change to the filter/search mechanics (facet computation, `q` search, active-filter
  chips) beyond the `location_type` value set itself — the existing generic
  `_distinct`/`_in`/`_matches_facets` machinery in `CatalogExamplesView.py` is reused
  unchanged.
- No change to `walk_collection_view` or the schema (Tasks 2/3 of the original plan) —
  both changes live entirely in `extract_catalog_data_example_row` (location
  classification) and the view/template (row expansion).

## Approaches considered

**Row detail — three options, confirmed with user:**
- **A (chosen):** expandable row via Alpine.js (`x-data="{open:false}"` on the `<tr>`,
  toggled on click, a second `<tr>` with `colspan` holding the extra fields, hidden via
  `x-show`). Zero new backend surface — every field is already rendered server-side in
  the row; Alpine only toggles visibility. Matches this app's existing "Alpine.js for
  inline reactivity" convention (CLAUDE.md §3).
- **B (documented as a fallback, not built now):** a Bootstrap modal per row, populated
  from the same already-rendered data instead of expanding inline. Visually calmer for a
  very wide table, at the cost of one modal element per row in the DOM and a second click
  target convention on the page. If A ever feels cramped (e.g. the hidden-field set grows
  a lot), switching to B is a template-only change — no view/data change — since both
  options consume the exact same row data.
- **C (ruled out):** a dedicated detail page/URL. Rejected because an example has no
  stable identity (it's nested metadata, not a database row) — addressing one by URL
  means inventing a fragile scheme (model pk + direction + index within a list that can
  shift whenever the model's metadata changes), and the original design (ADR 0028)
  deliberately avoided a detail page for this exact reason.

**Location type — one sensible way:** classify by Python's `urllib.parse.urlparse` —
`scheme in ('http', 'https')` and a non-empty `netloc` — rather than a regex. This is the
standard, idiomatic way to recognize a URL and handles the user's example correctly
without inventing custom pattern-matching.

## Decided how

### 1. `extract_catalog_data_example_row` (`pipes/family/contrib/ifac/collection_views.py`)

Replace the location block:

```python
from urllib.parse import urlparse

def _is_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in ('http', 'https') and bool(parsed.netloc)

location = example.get('location')
if isinstance(location, dict):
    location_type = 'Location Object'
    system_type = location.get('system_type')
    storage_path = location.get('storage_path', '')
    location_display = f'{system_type} — {storage_path}' if system_type else storage_path
elif isinstance(location, str) and location:
    location_type = 'Link' if _is_url(location) else 'String'
    location_display = location
else:
    location_type = 'Not specified'
    location_display = ''
```

`location_type`'s value set is now exactly `{'Location Object', 'Link', 'String'}` (plus
rows with no location at all simply don't carry `'Not specified'` into the facet options,
same as today — `CatalogExamplesView._distinct` only offers values that actually occur).

### 2. `CatalogExamplesView.py`

No changes to visibility, facet computation, or filtering logic — `location_type` is
already a plain string field flowing through the existing generic `_distinct`/`_in`
machinery, so the new fixed values pass through unchanged. Only the row dict's
`location_type`/`location_display` values change, via (1).

### 3. `catalog-examples.html`

- **Location column:** when `row.location_type == 'Link'`, render `location_display` as
  `<a href="{{ row.location_display }}" target="_blank" rel="noopener">{{ row.location_display }}</a>`
  instead of plain text (still truncated/titled the same way as today). Other location
  types keep today's plain-text rendering.
- **Row expansion:** add `x-data="{ open: false }"` to each example `<tr>`, make the row
  clickable (`@click="open = !open"`, cursor pointer, and a small chevron icon that
  rotates via `:class`), and add a second `<tr x-show="open">` with one `<td colspan="8">`
  containing the fields not already in the visible columns: `description`, `data_format`,
  `resource_url` (as a link if present), `model_years`, `weather_years`, `units`,
  `scenarios`. Render as a small label/value list (reuse existing `pretty_key`/
  `nested_value`-style conventions already used elsewhere in the catalog templates for
  consistency, or plain `<dl>` markup if those filters don't fit a flat dict cleanly —
  builder's call, follow whichever existing templates already render a label/value list
  most simply). Empty/missing fields in the expanded section are skipped, not shown as
  blank.
- Clicking inside an `<a>` within the row (the Model link, a Link-type location, a future
  `resource_url` link) must not toggle the row open/closed — use `@click.stop` on those
  links, or check existing Alpine usage elsewhere in the app for the established way this
  is handled.

## What's left to the builder

- Exact chevron/expand-indicator styling and the expanded section's markup — follow
  `catalog-examples.html`'s and neighboring catalog templates' existing visual
  conventions; no new CSS framework or component needed.
- Whether `resource_url` (if present) also renders as a clickable link in the expanded
  section, same treatment as a Link-type location — sensible default: yes, same rule
  (it's already a URL-shaped field by name).
