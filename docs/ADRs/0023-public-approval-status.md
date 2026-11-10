# ADR 0023 — Public Approval Flag with Terms Agreement Gate

**Date:** 2026-11-02
**Updated:** 2026-11-02, 2026-11-02, 2026-11-02, 2026-11-02, 2026-11-09, 2026-11-10
**Status:** Accepted

---

## Context

`CatalogCurationItem.status` (ADR 0020) has three values — `uncurated`, `in_curation`,
`curated` — and `curated` is the terminal state a curator reaches when an item is ready.
There is no way to record "this item is not just curated, but a curator has reviewed and
formally approved it for public exposure, having agreed to the Publication Disclaimer that
governs public data/AI-assistant use" (`publication-disclaimer.html`, a footer-linked
standalone page, `pipes/home`).

Without a dedicated record, "approved for public" has no record: no way to show which
items a curator has specifically signed off on for public visibility (as opposed to merely
`curated`), and no record of who agreed to the governing terms, or when.

---

## Decision

### 1. `approved_public`: a boolean flag, not a status value

`CatalogItem` carries a boolean field, `approved_public` (default `False`), plus
`published_by`/`published_at` — global to the item, not per-catalog, since an item
approved for public is public regardless of which catalog it's viewed through (unlike
curation `status`, which stays on `CatalogCurationItem` and is per-catalog). Public
approval is an orthogonal property, not a fourth rung on the status ladder: an item is
either `curated` (in a given catalog) or not, and *separately* either approved for public
or not. A fourth status value was considered and rejected — it would have meant
`approved_public` items silently dropping out of any `status == 'curated'` check elsewhere
in the app (there is more than one such check, per ADR 0020 §4), each of which would need
to learn about a second "curated" value.

### 2. Invariant: `approved_public=True` implies `status='curated'`, always

The view enforces, on every save, that `approved_public` can only be persisted as `True`
when the status being saved **in that same POST** is `curated`. There is no code path that
sets `approved_public=True` while `status` is anything else — not at creation, not via a
stale/forged form field, not by leaving a previously-approved item's flag untouched while
changing its status elsewhere.

**Reverting status away from `curated` auto-clears `approved_public`.** If a curator moves
status from `curated` to `in_curation` (or `uncurated`), the save always writes
`approved_public=False` for that request, regardless of what the submitted
`approved_public` checkbox said — a stale "approved" checkbox left checked from a previous
page load can never smuggle the flag through a status change it doesn't apply to. This
keeps the invariant unconditionally true without needing a second validation path or a
blocked/rejected save: the *common* case (changing status for an unrelated reason) never
has to think about the public-approval flag at all.

### 3. Publication Disclaimer agreement is mandatory and re-checked every time

There is no model field backing agreement — the gate is a plain POST-only checkbox,
`agree_publication_disclaimer`, checked by `CatalogItemCurateView.post()` and never
persisted. Setting `approved_public=True` requires, in that same POST: `status='curated'`
AND `agree_publication_disclaimer == '1'`. If a curator confirms the publish action (§4)
while either `status='curated'` isn't the submitted status or the disclaimer checkbox
isn't checked, the **entire save is rejected** (no save at all, re-rendered with an error:
"You must agree to the Publication Disclaimer before approving for public.") — distinct
from the status-revert case above, where the save always proceeds and simply writes
`approved_public=False`. The two behaviors differ because they answer different questions:
"the curator asked for public approval but didn't complete the disclaimer gate" is an
error to surface (reject the submission), while "the curator is doing an unrelated status
change and a stale `approved_public` field is still present in the request" is not
(silently correct it). In practice the disabled-button/confirm-modal flow (§4) keeps a
curator from reaching the first case through the UI at all, but the server-side rejection
is what actually enforces it.

There is no carry-over of a prior agreement: the checkbox must be checked fresh on every
submission that requests `approved_public=True` (even by the same curator, even for the
same item in the same catalog) — by product decision. Since agreement isn't persisted on
any model, there's nothing to re-clear on a later save either; the only durable trace of
an approval is `CatalogItem.published_by`/`published_at`, stamped by whichever user's POST
actually set `approved_public=True`.

**Enforcement is link-based, not click-tracked.** The checkbox's label links to the
Publication Disclaimer page (`{% url 'publication_disclaimer' %}`, `target="_blank"`) so a
curator can open and read it before checking the box. There is no session-tracked "the
curator actually opened this link" gate — the checkbox itself, checked at submission time,
is the enforcement mechanism, with `published_by`/`published_at` as the audit trail of who
actually triggered the approval and when. A stricter, click-tracked gate was considered and
rejected as unnecessary ceremony for an internal curator workflow.

### 4. Dedicated page section with a disclaimer checkbox and a confirm modal, below Save

The curate page (`catalog-item-curate.html`) has a card, "Approve for Public", positioned
*below* the main "Save" button (not above it, and not inside the Curation Status/Curator
Note cards) — approving for public is presented as a distinct, deliberate next step a
curator takes only after an ordinary save, not a checkbox that rides along with every
save. It:

- Shows the current approval state (who approved, when) if the item is currently
  `approved_public`.
- Shows a warning banner (above the disclaimer checkbox) reminding the curator to confirm
  organizational approval and proper licensing before approving for public — a reminder
  only, not a server-enforced precondition (there is no field backing it).
- Renders one checkbox, "I agree to the Publication Disclaimer," with an inline link to
  the disclaimer page, wired via Alpine.js (`x-data`/`x-model="agreedPublic"`).
- Renders an "Approved for Public" button (`type="button"`, not a submit) whose
  `x-bind:disabled="!agreedPublic"` keeps it inert until the checkbox is checked. Clicking
  it opens a confirmation modal (`#approvePublicModal`, Bootstrap) rather than submitting
  immediately — the modal's body names the item and warns that confirming makes it visible
  to anonymous internet visitors. The modal's own "Confirm" button is the actual submit
  (`type="submit" name="approved_public" value="1" form="curate-form"`, pointing by `form`
  attribute at the page's main `<form id="curate-form">` since the modal markup itself sits
  outside that form in the DOM) — clicking it also saves the rest of the page's pending
  edits (status/note/metadata), same as any other submit of that form.
- The "Approved for Public" button being disabled until the checkbox is checked, and the
  confirm modal step itself, are both UX convenience only; the server-side validation in
  `CatalogItemCurateView.post()` (§2, §3) is the actual enforcement, since client-side gating
  is trivially bypassable from devtools.

This keeps "pick one of three ordinary curation states" visually and functionally separate
from "the gated act of approving an item for public exposure," without needing a fourth,
differently-behaved status value a curator could select without ever seeing the disclaimer.

### 4b. Post-save navigation differs by which button was used

A plain "Save" redirects back to the **same** curate page (`catalog_item_curate`, same
`catalog_pk`/`pk`) with a success message ("Your changes were saved successfully.") via
Django's `messages` framework — a curator editing metadata or nudging status typically
wants to keep working on the same item, not get bounced to the catalog's curation list
after every save. Confirming the "Approve for Public" modal redirects to the catalog's
Manage page (`catalog_detail`) instead, with a distinct message ("...approved for
public.") — public
approval is normally the *last* action taken on an item during a curation pass, so landing
back on the list to move to the next item is the more useful default. Both messages render
through the already-global `{% if messages %}` block in `base.html` (ADR-independent,
pre-existing) — no new rendering mechanism was introduced.

### 5. Status/approval badges stay independent

Status badges (`curated`=green `#7DA544`, `in_curation`=blue `#0079C2`, `uncurated`=grey
`#626D72`) are unchanged from ADR 0020/0022 — `approved_public` is never one of their
branches, since it isn't a status value. Where a page already renders a per-item
`curation_item`, an independent purple (`#8E44AD`) "Approved for Public" badge is
appended alongside the status badge when `curation_item.approved_public` is true.
Catalog-agnostic or admin-only surfaces that only have a bare per-item status string, not
the full `curation_item` row, are unaffected by this ADR — adding the approval badge there
would require passing the flag through those views' existing per-item status lookups,
which is left to a future change if that visibility becomes useful.

---

## Consequences

- Migration (`pipes/catalog/migrations/0009_move_approved_public_to_catalog_item.py`) adds
  `approved_public`/`published_by`/`published_at` to `CatalogItem` and drops the earlier
  `approved_public` plus the four terms-agreement fields from `CatalogCurationItem`
  (carrying forward any already-approved item's data before dropping them). `Status`
  itself is unchanged (still exactly three values).
- `CatalogItemCurateView.post()` always validates `status` against the unchanged
  three-value `Status` set; a request for `approved_public=True` is honored only when that
  validated status is `curated` and the `agree_publication_disclaimer` checkbox is
  present, otherwise the whole save is rejected (error, nothing persisted). Any other save
  (including one where `approved_public` isn't requested, or is requested alongside a
  non-`curated` status) always persists `approved_public=False` plus clears
  `published_by`/`published_at` on `CatalogItem` for that request — this is what
  auto-clears a previously-approved item the instant its status changes in *this* catalog.
- `CatalogItemCurateView`'s `status_choices` context value is the plain, unfiltered
  `CatalogCurationItem.Status.choices` — unchanged from ADR 0020/0021/0022.
- No change to curation permission scoping (ADR 0020 §1/§2b, ADR 0021 §1) — setting
  `approved_public` requires the same Curator grant as any other save on
  `CatalogItemCurateView`; this ADR does not introduce a stricter or different role for the
  public-approval action.
- No change to visibility filtering (ADR 0020 §4) — `get_visible_catalog_items`'s
  `curated_only=True` path is unaffected by this ADR, since `status` itself is unchanged;
  whether `approved_public` items should be treated differently from any other `curated`
  item for public-visibility purposes is explicitly **not** decided here and is deferred to
  a future ADR if/when that distinction becomes load-bearing.
- `CatalogItemCurateView.post()` redirects to different destinations depending on which
  action was submitted: a plain Save redirects back to `catalog_item_curate` (the same
  page) with a "saved successfully" message; a confirmed public approval redirects to the
  catalog's Manage page (`catalog_detail`) with an "approved for public" message. Both use
  Django's `messages` framework, rendered by the pre-existing global block in
  `base.html` — no new mechanism.
- The page header's former "← Back to Curation" outline link is now a filled blue
  (`#0079C2`) "Manage" button, matching the page's other primary actions rather than
  reading as a secondary/muted affordance.

---

## Addendum: Public-approval confirmation email

A successful save that sets `approved_public=True` triggers a confirmation email —
`pipes/catalog/helpers/public_approval_email.py:send_public_approval_email(request,
catalog, item, curation_item)`, called from `CatalogItemCurateView.post()` immediately
after the `CatalogItem` save, only on the branch where `approved_public` is actually
`True` for that request (never on a plain Save, never on a rejected approval attempt).

**Recipients:**
- **To:** the acting curator (`request.user`) — the email is a receipt for the action they
  just took.
- **Cc:** every other curator who can see this item, deduplicated by user and with the
  acting curator excluded — the union of catalog-wide curators (`_curators_for_resource
  (catalog)`) and the curators of every `CatalogGroup` (within this catalog) the item
  belongs to. This reuses `pipes/catalog/notify.py:_curators_for_resource`, the same
  per-scope curator lookup ADR 0024's notification feature uses, rather than a second
  implementation.
- **Bcc:** `settings.PIPES_TEAM_EMAIL` (new setting, default `pipes@nlr.gov`, overridable via
  the `PIPES_TEAM_EMAIL` env var) — the PIPES team gets a copy of every public approval
  without being a visible recipient.

**Body:** an HTML email (`catalog-item-public-approval-email.html`) built from the exact
same `build_metadata_sections(item.entity_version.metadata, schema_class)` data the public
detail page (`catalog-model-detail.html`/`catalog-dataset-detail.html`) renders — no
additional fields beyond what's already shown publicly, since the whole point of the email
is "here is a record of what is now public." It links out to the catalog's browse page and
the item's own detail page (both built via `request.build_absolute_uri(reverse(...))` so
links work outside the request's host assumptions).

**Fire-and-log, never raises.** `send_public_approval_email` wraps its entire body (schema
resolution, rendering, recipient resolution, and the actual `EmailMessage.send()` call) in a
single `try`/`except Exception`, logging and returning `False` on any failure — a send
failure (or a user with no email) never raises back into `CatalogItemCurateView.post()`, so
it can never block the save that already succeeded, the `messages.success()` banner, or the
redirect to `catalog_detail`. The acting curator seeing "approved for public" and landing
back on the catalog's Manage page is true regardless of whether the email actually went out;
the only user-visible trace of a failure is the log line.

**Subject-line sanitization.** The subject embeds the item's display name
(`_item_display_name`, same resolution order as `notify.py`'s own helper:
`metadata.display_name` → `metadata.name` → `entity.name`). Email header values can't
contain raw `\r`/`\n` — Django's header validation raises `BadHeaderError` if they do, which
the `try`/`except` above would otherwise swallow silently (no crash, but also no email, with
nothing surfacing the cause). The subject-line name is sanitized via
`' '.join(item_name.split())` (collapses any whitespace, including embedded newlines, to
single spaces) before being interpolated into the subject; the HTML body uses the
unsanitized name as-is, since newlines in rendered HTML text are harmless.

## Addendum: single Publication Disclaimer checkbox, confirm-modal flow

The earlier two-checkbox terms-agreement model (`database_terms_agreed`/
`assistant_terms_agreed`, their `_by` attribution FKs, and the reload-persistence behavior
once described here) no longer exists — both fields were dropped from
`CatalogCurationItem` when `approved_public` moved to `CatalogItem` (§1, migration 0009).
The approval gate is now the single, never-persisted `agree_publication_disclaimer`
checkbox described in §3/§4; it always starts unchecked on page load (there is no saved
state to reflect, since agreement isn't a stored field), and clicking the "Approved for
Public" button once it's checked opens a confirmation modal rather than submitting
directly — see §4 for the current flow.
