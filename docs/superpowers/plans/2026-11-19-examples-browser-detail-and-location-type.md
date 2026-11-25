# Examples Browser Row Detail + Location Type Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reclassify `location_type` into a fixed 3-value taxonomy (Location Object / Link / String, plus the existing "Not specified") with real URL detection, and let a user expand an Examples-table row in place to see the fields not already shown in a column.

**Architecture:** The location reclassification is a pure data change inside `extract_catalog_data_example_row` (already the single IFAC-specific extraction point) — no view or walker change. Row expansion is a template-only Alpine.js toggle over data already present in each row dict; no new URL, view, or backend call.

**Tech Stack:** Python (Pydantic-adjacent dict logic), Django templates, Alpine.js (already loaded app-wide).

**Spec:** `docs/superpowers/specs/2026-11-19-examples-browser-detail-and-location-type-design.md`

## Global Constraints

- `location_type`'s value set becomes exactly `{'Location Object', 'Link', 'String'}` for a present location, plus `'Not specified'` for a missing one — no per-`system_type` free-text values anymore.
- A link is detected via `urllib.parse.urlparse`: `scheme in ('http', 'https')` and a non-empty `netloc` — not a regex.
- No change to `CatalogExamplesView.py`'s visibility, facet-computation, or filtering logic — `location_type` already flows through existing generic machinery unchanged.
- No new URL, view, or per-example identifier for row detail — every field it shows is already in the existing row dict.
- Reuse the existing `nested_value` template filter (`pipes/home/templatetags/pipes_tags.py:95`, already loaded via `{% load pipes_tags %}` in `catalog-examples.html`) for any value that should auto-link when it's an `http(s)://` string — it already does this (`_render_scalar`, `pipes_tags.py:24-25`). Do not write bespoke `<a href>` markup.
- Empty/missing fields in the expanded row section are skipped entirely, not shown as a blank or placeholder.

## Review Focus

- A location string with a non-http(s) scheme (e.g. `s3://bucket/key`, `ftp://host/path`) must classify as `'String'`, not `'Link'` — it has a scheme but `urlparse` still requires `scheme in ('http', 'https')`.
- A structured location dict with a falsy/missing `system_type` must not render `location_display` as `"None — <path>"` — must fall back to the bare `storage_path`.
- The existing fixture in `test_location_type_for_bare_string_location` (`'https://x/y.csv'`) is itself a URL — its expected value must become `'Link'`, not be left asserting the old `'Unstructured (string)'` string; a separate, genuinely non-URL fixture must cover `'String'`.
- Clicking a link or the model-name link inside an Examples row must not also toggle that row's expand/collapse state (Alpine's row-level `@click` would otherwise catch the bubbled event).
- A row whose extra fields (`description`, `data_format`, `resource_url`, `model_years`, `weather_years`, `units`, `scenarios`) are all empty/missing must expand to show nothing extra (no wall of "—" placeholders), not rely on `nested_value`'s default empty-renders-as-"—" behavior.
- Review Focus items are covered by: Task 1 (`test_location_type_for_non_http_scheme_is_string`, `test_location_type_from_structured_location_without_system_type`, `test_location_type_for_url_string_is_link`/`test_location_type_for_non_url_string_is_string`) and Task 2 (`test_model_link_has_click_stop_so_it_does_not_toggle_the_row`, `test_expanded_section_skips_empty_fields`).

---

## File Structure

- `pipes/family/contrib/ifac/collection_views.py` — modify: replace the location-classification block in `extract_catalog_data_example_row`.
- `pipes/family/tests/test_ifac_collection_views.py` — modify: update/add location-type tests.
- `pipes/catalog/templates/catalog-examples.html` — modify: `nested_value` for `location_display`, Alpine row-expansion section.
- `pipes/catalog/tests/test_catalog_examples_view.py` — modify: add row-expansion and link-rendering tests.

---

### Task 1: Location type classification

**Files:**
- Modify: `pipes/family/contrib/ifac/collection_views.py:40-49`
- Test: `pipes/family/tests/test_ifac_collection_views.py`

**Interfaces:**
- Produces: `extract_catalog_data_example_row`'s returned row dict now has `row['location_type']` drawn from `{'Location Object', 'Link', 'String', 'Not specified'}` and `row['location_display']` built as described below. No signature change — same function, same callers (Task 3/5 of the original plan, unaffected).

- [ ] **Step 1: Update the existing location tests and add new ones**

In `pipes/family/tests/test_ifac_collection_views.py`, change the existing three tests
(`test_location_type_from_structured_location`, `test_location_type_for_bare_string_location`,
`test_location_type_when_missing`) and add two more:

```python
def test_location_type_from_structured_location(self):
    example = {'name': 'ex1', 'version': '1.0',
               'location': {'system_type': 'S3', 'storage_path': 's3://bucket/key'}}
    meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
    row = self._rows(meta)[0]
    self.assertEqual(row['location_type'], 'Location Object')
    self.assertEqual(row['location_display'], 'S3 — s3://bucket/key')

def test_location_type_from_structured_location_without_system_type(self):
    """Review Focus: a falsy system_type must not leak 'None —' into the display."""
    example = {'name': 'ex1', 'version': '1.0',
               'location': {'system_type': '', 'storage_path': 's3://bucket/key'}}
    meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
    self.assertEqual(self._rows(meta)[0]['location_display'], 's3://bucket/key')

def test_location_type_for_url_string_is_link(self):
    example = {'name': 'ex1', 'version': '1.0',
               'location': 'https://oedi-data-lake.s3.amazonaws.com/ATB/electricity/csv/2024/v3.0.0/ATBe.csv'}
    meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
    self.assertEqual(self._rows(meta)[0]['location_type'], 'Link')

def test_location_type_for_non_url_string_is_string(self):
    """Review Focus: a genuinely non-URL string must classify as 'String'."""
    example = {'name': 'ex1', 'version': '1.0', 'location': 'shared drive, folder 3'}
    meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
    self.assertEqual(self._rows(meta)[0]['location_type'], 'String')

def test_location_type_for_non_http_scheme_is_string(self):
    """Review Focus: a scheme other than http/https is not a 'Link'."""
    example = {'name': 'ex1', 'version': '1.0', 'location': 's3://bucket/key'}
    meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
    self.assertEqual(self._rows(meta)[0]['location_type'], 'String')

def test_location_type_when_missing(self):
    example = {'name': 'ex1', 'version': '1.0'}
    meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
    self.assertEqual(self._rows(meta)[0]['location_type'], 'Not specified')
```

Remove the old `test_location_type_for_bare_string_location` (superseded by the two new
URL/non-URL tests above — same fixture value, now split into the case it actually is).

- [ ] **Step 2: Run tests to verify the new/changed ones fail**

Run: `docker compose exec app python manage.py test pipes.family.tests.test_ifac_collection_views --settings pipes.settings.local`
Expected: FAIL (old code still returns `'S3'`/`'Unstructured (string)'`, not the new values)

- [ ] **Step 3: Implement in `pipes/family/contrib/ifac/collection_views.py`**

Add `from urllib.parse import urlparse` to the imports. Replace the existing location
block (currently lines 40-49) with:

```python
def _is_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in ('http', 'https') and bool(parsed.netloc)


# (inside extract_catalog_data_example_row, replacing the old if/elif/else:)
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

Define `_is_url` as a module-level private helper (next to `extract_catalog_data_example_row`), not nested inside the function, since it has no closure dependency on it.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.family.tests.test_ifac_collection_views --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/family/contrib/ifac/collection_views.py pipes/family/tests/test_ifac_collection_views.py
git commit -m "feat: reclassify example location_type into Location Object/Link/String"
```

---

### Task 2: Row expansion + link rendering in the template

**Files:**
- Modify: `pipes/catalog/templates/catalog-examples.html`
- Test: `pipes/catalog/tests/test_catalog_examples_view.py`

**Interfaces:**
- Consumes: Task 1's `location_type`/`location_display` values (no new context keys needed from the view — `description`, `data_format`, `resource_url`, `model_years`, `weather_years`, `units`, `scenarios` are already present on every row dict per `extract_catalog_data_example_row`'s existing return value).

- [ ] **Step 1: Write the failing tests**

Append to `pipes/catalog/tests/test_catalog_examples_view.py` (reuse the module's existing
`make_role`/`make_ifac_tool`/`make_public_catalog`/`_gdd` helpers — read the top of the
file first to confirm their exact current signatures before using them):

```python
class CatalogExamplesRowDetailTests(TestCase):
    def test_link_location_renders_as_anchor(self):
        example = {'name': 'ex_link', 'version': '1.0',
                   'location': 'https://oedi-data-lake.s3.amazonaws.com/ATB/electricity/csv/2024/v3.0.0/ATBe.csv'}
        _, _, item = make_ifac_tool('t_link', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([item])
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertContains(
            response,
            '<a href="https://oedi-data-lake.s3.amazonaws.com/ATB/electricity/csv/2024/v3.0.0/ATBe.csv"',
        )

    def test_plain_string_location_does_not_render_as_anchor(self):
        example = {'name': 'ex_string', 'version': '1.0', 'location': 'shared drive, folder 3'}
        _, _, item = make_ifac_tool('t_string', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([item])
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertContains(response, 'shared drive, folder 3')
        self.assertNotContains(response, '<a href="shared drive, folder 3"')

    def test_expanded_section_shows_extra_fields(self):
        example = {
            'name': 'ex_full', 'version': '1.0', 'location': 'https://x/y.csv',
            'description': 'A full description.', 'data_format': 'CSV',
            'resource_url': 'https://x/resource', 'model_years': [2030, 2040],
            'weather_years': [2012], 'units': ['MW'], 'scenarios': ['high_solar'],
        }
        _, _, item = make_ifac_tool('t_full', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([item])
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertContains(response, 'A full description.')
        self.assertContains(response, 'CSV')
        self.assertContains(response, '<a href="https://x/resource"')
        self.assertContains(response, '2030')
        self.assertContains(response, 'high_solar')

    def test_model_link_has_click_stop_so_it_does_not_toggle_the_row(self):
        """Review Focus: the Model link must not also expand/collapse its row
        when clicked. Can't drive real click behavior from a server-rendered
        TestCase, so this pins the one thing that actually prevents it: the
        link carries @click.stop in the rendered markup."""
        example = {'name': 'ex_linked_model', 'version': '1.0', 'location': 'https://x/y.csv'}
        admin_role = make_role('Admin', 5)
        admin = User.objects.create_user(username='row_admin', password='pass')
        entity, _, item = make_ifac_tool(
            't_linked', user=admin, inputs=[{'general_data_description': _gdd([example])}],
        )
        catalog = make_public_catalog([item])
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(user=admin, content_type=ct, object_id=entity.pk, role=admin_role)
        self.client.force_login(admin)
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        detail_url = reverse('mycatalog_model_detail', args=[item.pk])
        self.assertContains(response, f'href="{detail_url}"')
        content = response.content.decode()
        link_pos = content.index(f'href="{detail_url}"')
        # @click.stop must appear on the same <a> tag — check the slice from the
        # tag's opening '<a' up through this href for the attribute, rather than
        # anywhere later in the document.
        tag_start = content.rindex('<a', 0, link_pos)
        tag_end = content.index('>', link_pos)
        self.assertIn('@click.stop', content[tag_start:tag_end])

    def test_expanded_section_skips_empty_fields(self):
        """Review Focus: an all-empty extra-field set renders nothing extra,
        not a wall of placeholders."""
        example = {'name': 'ex_bare', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool('t_bare', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([item])
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Data Format')
        self.assertNotContains(response, 'Resource Url')
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_examples_view.CatalogExamplesRowDetailTests --settings pipes.settings.local`
Expected: FAIL (template doesn't yet render `resource_url`/extra fields, and `location_display` isn't yet passed through `nested_value`)

- [ ] **Step 3: Implement in `pipes/catalog/templates/catalog-examples.html`**

In the Location column (currently around line 256-260), change
`{{ row.location_display }}` to `{{ row.location_display|nested_value }}` — `nested_value`
(already loaded via `{% load pipes_tags %}` at the top of this file) auto-renders an
`http(s)://`-prefixed string as a clickable `<a>` and anything else as plain escaped text,
so no `{% if row.location_type == 'Link' %}` branch is needed.

Make each example `<tr>` (currently around line 244) an Alpine toggle and add a sibling
details row:

```html
<tr x-data="{ open: false }" @click="open = !open" style="cursor:pointer;">
  ...existing <td> cells unchanged, except any inner <a> (the Model link) gets @click.stop
  added to its tag so clicking it doesn't also toggle the row...
</tr>
<tr x-show="open" x-cloak>
  <td colspan="8">
    {% if row.description %}<div><span class="text-muted">Description:</span> {{ row.description|to_display_text }}</div>{% endif %}
    {% if row.data_format %}<div><span class="text-muted">Data Format:</span> {{ row.data_format }}</div>{% endif %}
    {% if row.resource_url %}<div><span class="text-muted">Resource Url:</span> {{ row.resource_url|nested_value }}</div>{% endif %}
    {% if row.model_years %}<div><span class="text-muted">Model Years:</span> {{ row.model_years|nested_value }}</div>{% endif %}
    {% if row.weather_years %}<div><span class="text-muted">Weather Years:</span> {{ row.weather_years|nested_value }}</div>{% endif %}
    {% if row.units %}<div><span class="text-muted">Units:</span> {{ row.units|nested_value }}</div>{% endif %}
    {% if row.scenarios %}<div><span class="text-muted">Scenarios:</span> {{ row.scenarios|nested_value }}</div>{% endif %}
  </td>
</tr>
```

Each label above is written literally (not via `pretty_key`) since these are fixed,
known field names, matching how neighboring cells in this same table already write
literal labels in the header row — follow whichever of the two existing conventions
(literal label text vs. `|pretty_key` on the field name) reads more consistently with
the rest of this specific file once you're looking at it; either is acceptable, the test
assertions above only check for the rendered label text, not which mechanism produced it.
Add a small chevron icon (e.g. Font Awesome, matching this file's existing icon usage)
that visually indicates expand/collapse state via Alpine's `:class` or `x-show`/`x-else`
pairing on `open` — exact icon/styling is not test-pinned, use your judgment.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_examples_view --settings pipes.settings.local`
Expected: PASS (full file, including all pre-existing tests — confirms the row-structure
change didn't break the existing Model-link/group-badge/empty-state assertions)

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/templates/catalog-examples.html pipes/catalog/tests/test_catalog_examples_view.py
git commit -m "feat: expand Examples rows in place to show full example content"
```
