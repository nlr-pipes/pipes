# Catalog Item Public-Approval Confirmation Email — Design

**Date:** 2026-11-02
**Status:** Draft, pending approval

## Intent

When a curator clicks "Save & Approve for Public" on a catalog item's
curate page (`/catalogs/<catalog_pk>/items/<pk>/curate/`), there's
currently no notification that this happened — not to the curator who did
it, not to other curators who share responsibility for that catalog or
group, and not to the PIPES team. This adds an HTML confirmation email,
sent the moment the approval is actually persisted, containing the exact
metadata the public will now see.

## Why now

The user asked for this directly, as a follow-up to the existing "Notify
Curators via Email" digest feature (ADR 0024) — this is a distinct,
per-action confirmation rather than an admin-initiated batch digest.

## Goals

- The instant `CatalogItemCurateView` successfully sets
  `approved_public=True` on a `CatalogCurationItem`, send one HTML email.
- **To:** the curator who performed the action (`request.user`).
- **Cc:** catalog-wide curators, plus — if the item belongs to a
  `CatalogGroup` — that group's own curators; if the item is ungrouped,
  no group-specific addition (catalog-wide only). The acting curator is
  never duplicated into Cc even if they also hold one of these roles.
- **Bcc:** a new `PIPES_TEAM_EMAIL` setting (default `pipes@nlr.gov`).
- The email body contains the item's full metadata detail table — the
  same schema-driven sections (`build_metadata_sections`) rendered on the
  public catalog item detail page — as HTML.
- The email links to the catalog's public browse page and the item's own
  public detail page.
- A failure to send must never block or roll back the approval itself,
  which has already been persisted by the time the email is attempted.

## Non-goals

- No plain-text fallback/multipart — HTML only, since every recipient is
  a logged-in curator who just used a web page.
- No retry/queue for a failed send — same fire-and-log, never-raise
  convention as the existing `pipes/catalog/notify.py` digest feature.
- No email on a plain Save or on a Save that sets status to Curated
  without requesting/achieving public approval — only the actual
  `approved_public=True` write triggers this.
- No change to the existing digest-notification feature (ADR 0024) — this
  is new, separate code, not an extension of `pipes/catalog/notify.py`.

## Anti-goals

- Must not duplicate the acting curator into the Cc list.
- Must not send if the approval attempt was rejected (checkbox checked
  but terms not agreed, or status not Curated) — the existing rejection
  path already returns early with no save; this feature must not
  intercept or change that path.
- Must not expose non-public information — the email shows exactly the
  same fields the public detail page shows (same `build_metadata_sections`
  call, same schema-driven field set), nothing additional.

## Trigger point

In `pipes/catalog/views/CatalogItemCurateView.py`'s POST handler, the
success branch that already exists at the point `curation_item.save()`
completes with `approved_public=True` (currently followed by a success
message and redirect to `catalog_curation`). The email send is added
there, after the save, using the context already in scope: `catalog`,
`item`, `curation_item`, `request.user`, `request`.

## Recipient resolution

Reuses `pipes/catalog/notify.py`'s existing `_curators_for_resource(resource)`
helper (already resolves distinct `User`s holding Curator via
`GroupResourceBinding` → `GroupMembership`, for a `Catalog`, `CatalogGroup`,
or `CatalogUngroupedScope`) — imported, not duplicated:

- **Cc set** = `_curators_for_resource(catalog)` (catalog-wide curators)
  **union**, for *every* `CatalogGroup` the item belongs to within this
  catalog (`item.catalog_groups.filter(catalog=catalog)` — iterate all
  matches, not just `.first()`), `_curators_for_resource(that_group)`. An
  item can belong to more than one `CatalogGroup` (`CatalogGroup.items` is
  a plain M2M with no uniqueness constraint), and both
  `CatalogItemCurateView`'s own curate-permission check and
  `notify.py`'s digest resolver already treat "any matching group" as
  sufficient rather than just the first — this matches that convention.
  If the item matches no `CatalogGroup` (ungrouped), no additional set is
  unioned (per the user's explicit instruction: ungrouped CCs catalog-wide
  curators only, not the `CatalogUngroupedScope` curators).
- Remove `request.user` from the Cc set if present (dedup against To).
- Cc addresses are deduplicated by user (not just by address) and filtered
  to non-blank `User.email`, same convention as the existing digest feature.

## Email content

New HTML template (e.g. `pipes/catalog/templates/catalog-item-public-approval-email.html`)
rendered via `render_to_string`, built from:

- `item.entity_version.metadata` + the resolved schema class
  (`get_catalog_schema_class(family, kind)`, same call
  `CatalogModelDetailView`/`CatalogDatasetDetailView` already make) passed
  into `build_metadata_sections(meta, schema_class)` — the exact same data
  structure the public detail page renders.
- A new email-safe HTML rendering of that section/row structure, mirroring
  (not reusing via `{% extends %}`) the `k-detail-table` loop already in
  `catalog-model-detail.html`/`catalog-dataset-detail.html` — same
  `pretty_key`/`nested_value` filters, since those filters are pure string
  formatters with no page-chrome dependency, but with inline-safe CSS
  instead of Bootstrap classes (email clients don't reliably load
  stylesheets).
- Item identity header (display name, kind label via `get_kind_label`,
  catalog name).
- Two links: `request.build_absolute_uri(reverse('catalog_browse', kwargs={'pk': catalog.pk}))`
  and `request.build_absolute_uri(reverse('catalog_model_detail' | 'catalog_dataset_detail', kwargs={'pk': item.pk}))`
  (kind-selected the same way `CatalogItemCurateView` already branches on
  `item.entity.kind`).

Subject line: a new one-line template or an inline f-string (your call at
implementation time, consistent with whichever is more idiomatic given
this is a single fixed-shape subject, not a reusable template pair like
the digest feature's) — something like
`"[PIPES] <item name> approved for public — <catalog name>"`.

## Sending

`django.core.mail.EmailMessage` with `content_subtype = 'html'` (pure
HTML body, no plain-text alternative), `to=[request.user.email]`,
`cc=<resolved Cc list>`, `bcc=[settings.PIPES_TEAM_EMAIL]`, `from_email=None`
(falls back to `DEFAULT_FROM_EMAIL`, same as every existing email in this
codebase). If `request.user.email` is blank, skip the send entirely (do
not attempt it and let the generic exception handler swallow it silently)
and log distinguishably (e.g. `logger.warning(...)`) — mirrors the
digest feature's explicit blank-email exclusion, so a curator with no
email on file gets an identifiable log line instead of a silently-eaten
exception. Otherwise, the whole send (context building, template render,
`.send()`) is wrapped in try/except, logged via
`logging.getLogger(__name__).exception(...)` on failure, and never raises
— the approval was already saved before this runs, so a send failure
must not surface as a 500 or undo the save.

This send is synchronous and inline in the request path (this project has
no task queue), on every single "Save & Approve for Public" click — not
just an occasional admin-initiated digest. This is intentional, matching
the existing digest feature's convention and the user's explicit request;
do not change this to an async/background send without a new decision.

## New setting: `PIPES_TEAM_EMAIL`

`pipes/settings/base.py`, added next to `DEFAULT_FROM_EMAIL` (under the
existing `# SES` section):

```python
PIPES_TEAM_EMAIL = os.environ.get("PIPES_TEAM_EMAIL", "pipes@nlr.gov")
```

Add a corresponding blank-or-documented line to `.env.example` under the
same `# SES` section as `DEFAULT_FROM_EMAIL`, for discoverability. No
change needed in `production.py` unless a production-specific override is
later wanted (not requested here).

## Code placement

New module, e.g. `pipes/catalog/public_approval_email.py` (exact name left
to the builder) — a single function,
`send_public_approval_email(request, catalog, item, curation_item) -> bool`,
analogous in shape/contract to `notify.py`'s `send_notification_email` but
independent: different trigger (single-item action, not an admin-initiated
digest), different recipients (To/Cc/Bcc vs a flat To list), different
format (HTML vs plain text). Imports `_curators_for_resource` from
`pipes/catalog/notify.py` rather than duplicating it.

## What's left to the builder

- Exact HTML email template markup/styling (inline CSS, table layout) —
  functionally mirror `k-detail-table`'s section/row loop, visually
  whatever reads cleanly in an email client. A shared `{% include %}`
  partial for the section/row loop (reused by both the email template and
  the two detail-page templates) is a reasonable maintenance-burden
  reduction if it's clean to do without disturbing the existing pages;
  not reusing it (duplicating the loop) is equally acceptable — the doc
  only rules out `{% extends %}` (full page-chrome inheritance), not a
  smaller shared partial.
- Exact subject-line wording/template mechanism.
- Exact new module/file name under `pipes/catalog/`.
- Whether the Cc-set-minus-acting-curator dedup happens by `user.pk` or by
  lowercased email address (pk is simpler and consistent with the rest of
  this codebase's dedup convention in `notify.py`).
- Whether to add a test confirming `PIPES_TEAM_EMAIL`'s default value, and
  how deeply to test the HTML template's rendered content (at minimum: a
  test confirming `curation_item.approved_public=True` after a successful
  POST results in exactly one `EmailMessage` in `mail.outbox` with the
  right To/Cc/Bcc and HTML content-type; the existing rejection-path and
  plain-Save tests on `CatalogItemCurateView` should be extended to assert
  *no* email was sent).
