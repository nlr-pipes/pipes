# Catalog Curator Email Notification — Design

**Date:** 2026-11-02
**Status:** Draft, pending approval

## Intent

A catalog Admin currently has no way to prompt the curators assigned to a
catalog's groups (and the catalog-wide / Ungrouped scopes) to go do their
curation work. The admin has to rely on curators checking the Curation page
(`/catalogs/<pk>/curation/`) on their own. This feature adds a one-click way
for the Admin to send each curator a personalized email listing exactly the
items in their own scope that still need attention.

## Why now

The admin asked for this directly: "I need this feature, for the catalog
admin to notify what the curators need to do." No specific incident was
cited — this is about giving the Admin an explicit nudge mechanism rather
than reacting to a particular missed batch.

## Goals

- From the Curation page, an Admin can send one email per curator, each
  scoped to only the groups/items that curator can actually act on.
- The Admin can optionally require curators to additionally flag
  already-curated-but-not-yet-approved items for "Approved for Public," via
  a checkbox that changes both which items are included and the email's
  wording.
- The Admin sees a confirmation modal with live, accurate counts
  (recipients, items, groups) before anything is sent, computed via AJAX
  so toggling the checkbox updates the preview without a full page reload.
- Sending reuses this project's existing plain-text SES email convention
  (`send_mail` + `render_to_string` template pairs), with no new
  infrastructure (no task queue, no notifications app).

## Non-goals

- No HTML/multipart email formatting — plain text only, matching every
  other email in this codebase.
- No per-recipient breakdown shown in the confirmation modal — counts only.
- No ability for the Admin to hand-pick specific groups/curators to notify
  in this iteration — it's always "everyone with a non-empty scope."
- No background task queue — sending happens synchronously in the request.
- No persistent log/history of notification sends (e.g. "last notified
  2026-10-20") — out of scope for this iteration.

## Anti-goals

- Must not email a curator who currently has zero qualifying items in
  their own scope — that would train curators to ignore the emails.
- Must not let a curator who holds multiple scopes (e.g. catalog-wide
  **and** a specific CatalogGroup) receive two separate emails — exactly
  one consolidated email per unique recipient address.
- Must not be reachable by anyone other than the catalog Admin (level 5
  on the Catalog) — this is not exposed to scoped curators themselves.

## Who can trigger it

Gated identically to this page's other Admin-only actions
(`is_admin = user.is_superuser or user_has_role_on_object(user, catalog, min_level=5)`,
computed at `pipes/catalog/views/CatalogCurationView.py:58`).
A non-admin (including a scoped Curator) never sees this card.

## UI

### Card placement

A new card in the right column of `catalog-curation.html`, directly below
the existing "Catalog-wide Collaborators" card. The right column always
renders for any viewer who can see the page — non-admin curators see a
different, always-rendered read-only "Catalog-wide Curators" card in that
same position (`{% else %}` branch, ~line 130). The new card therefore
needs its own explicit `{% if is_admin %}` guard; it must not rely on
column position alone. Card contents:

- Heading: "Notify Curators"
- One or two sentences of plain-language explanation, approximately:
  "Sends each curator with assigned items an email listing what they still
  need to curate. Each curator only sees their own groups and items."
- A checkbox: **"Require curators to mark items as Approved for Public"**
  — unchecked by default.
- Button: **"Notify Curators via Email"**

### Confirm modal flow

1. Admin optionally toggles the checkbox.
2. Admin clicks "Notify Curators via Email."
3. JS fires an AJAX request (new endpoint, see below) passing the current
   checkbox state, computing live counts without sending anything.
4. A Bootstrap modal opens showing the computed summary, e.g.:

   > This will email **5 curators** about **12 items** across **3
   > groups**.

   (The groups count includes the Ungrouped-Items section as one group
   whenever it has at least one qualifying item, matching how the
   Curation page itself always renders Ungrouped Items as a peer section
   alongside real `CatalogGroup`s — my call, not specified by the
   requester.)
   >
   > *(when checkbox is checked, append:)* Includes a note asking
   > curators to also mark qualifying curated items as Approved for
   > Public.

   with **Confirm** and **Cancel** buttons.
5. **Cancel** closes the modal, no request sent, back to the curation
   page unchanged.
6. **Confirm** POSTs to the send endpoint (same checkbox state). On
   success, the modal closes and the page reloads/redirects back to
   `/catalogs/<pk>/curation/` with a Django `messages` banner: e.g.
   *"Emails sent to 5 curators."* (If the computed recipient count is
   zero, Confirm is disabled/hidden and the modal just states nothing is
   pending.)

Two endpoints needed:
- `POST /catalogs/<pk>/notify-curators/preview/` → JSON `{recipients, items, groups}` for the modal, given `approval_required` bool.
- `POST /catalogs/<pk>/notify-curators/send/` → performs the send, redirects with a messages banner.

Both Admin-gated the same way as the rest of this page's POST views.

## Recipient & item resolution

For a given catalog, build curator scope membership as:

- **Catalog-wide curators**: existing logic at
  `CatalogCurationView.py:143-149` — `GroupMembership` rows with
  `role__name='Curator'` in groups bound to the Catalog via
  `GroupResourceBinding`.
- **Per-CatalogGroup curators**: same pattern, scoped to each
  `CatalogGroup`'s own `GroupResourceBinding`s (currently only inlined
  inside `collaborators_context()` per `pipes/access/utils.py:186-194`
  when building one group's roster — needs generalizing into a reusable
  helper, see Implementation Notes).
- **Ungrouped-scope curators**: same pattern against the catalog's
  `CatalogUngroupedScope` row (if one exists; if none exists yet, there
  are no ungrouped-scope curators to resolve, independent of
  `user_can_curate_ungrouped`'s lazy-creation behavior on GET).

For each curator (by `User`), the set of **qualifying items** is the union
of:

- Catalog-wide curator → every item in the catalog (all groups + ungrouped) matching the status filter below.
- Group-scoped curator → only items in that specific `CatalogGroup` (via `CatalogGroup.items` M2M) matching the status filter.
- Ungrouped-scope curator → only items with no `CatalogGroup` membership in this catalog, matching the status filter.

**Status filter** (per `CatalogCurationItem.status`):
- Always include `uncurated` and `in_curation`.
- If the "Require Approved for Public" checkbox is checked, additionally
  include items with `status='curated' AND approved_public=False`.

A curator whose resulting qualifying-item set is empty is dropped from
the recipient list entirely (no email sent). A resolved curator whose
`User.email` is blank (e.g. a service account, per ADR 0018) is also
dropped from both the preview count and the send — service accounts
aren't real inboxes, so sending to or counting them would be meaningless
noise, not an error worth surfacing to the Admin.

**Dedup:** build a single `dict[user_id → {user, items_by_section}]`
across all three scope types before rendering/sending, so a person
holding multiple scopes still gets exactly one entry, with their
qualifying items merged and deduped by item id.

## Email content

Follows the existing plain-text template-pair convention (see
`pipes/accounts/templates/activation-email-subject.txt` /
`activation-email-body.txt`): new files
`catalog-curation-notify-email-subject.txt` and
`catalog-curation-notify-email-body.txt` under `pipes/catalog/templates/`
(the catalog app's own templates directory — not `pipes/access/templates/`,
which is where the unrelated `partials/curation-section-access.html`
inline-access partial lives), rendered via `render_to_string` and sent with
`django.core.mail.send_mail`, looped synchronously once per recipient
(no task queue — matches every other email path in this codebase).

Body is organized **by section** (mirrors the Curation page's own
layout): one heading per `CatalogGroup` the curator can act on (plus an
"Ungrouped Items" heading when applicable), with that section's
qualifying items listed underneath as plain lines:

```
<Item name> [<kind label>] — status: <status>
  Curate: <full absolute URL to catalog_item_curate>
```

`<kind label>` is the family-aware label (e.g. IFAC's "Tool" for
`catalog_model`), resolved via `get_kind_label(family, kind)`
(`pipes/family/utils.py`) rather than the raw `item.entity.kind` slug —
every other UI surface in this codebase renders kind through that
dict/helper, and a plain-text email built outside request context has to
call it explicitly since there's no context processor here.

Item URL is built via `reverse('catalog_item_curate', args=[catalog.pk, item.pk])` wrapped in `request.build_absolute_uri(...)` (per `pipes/catalog/urls.py:136`).

When the checkbox was checked, the body includes an additional note
(e.g. near the top or bottom) explaining that qualifying items should
also be marked "Approved for Public" where appropriate, and that doing so
requires the status to be Curated plus both terms-agreement checkboxes on
the item's curate page (per ADR 0023's actual save rule).

Subject line: something like `"[PIPES] Curation needed: <Catalog name>"`,
rendered via `render_to_string` + `.strip()` (Django disallows newlines in
subjects, matching the existing pattern).

**Partial-failure handling:** wrap each recipient's `send_mail` call in
its own try/except — one bad address or a transient SES error must not
abort the whole loop or leave the Admin unsure how many actually went
out. Track successes and failures separately; the post-send `messages`
banner reports actually-succeeded count (e.g. "Emails sent to 4 of 5
curators." if one failed), not attempted count. Any failures are logged
server-side (standard `logging`, matching this project's general error
handling) for later investigation — no new "notification history" model
is introduced for this (stays within the Non-goals).

## Implementation notes (left to the builder, called out explicitly)

- **New reusable helper needed**: none of `user_can_curate`,
  `user_can_curate_group`, `user_can_curate_ungrouped` list *all* curators
  at a scope — they only check one user. A new function, something like
  `pipes/catalog/utils.py:get_curators_for_scope(resource)` (accepting a
  `Catalog`, `CatalogGroup`, or `CatalogUngroupedScope` instance), should
  factor out the `GroupResourceBinding` → `GroupMembership` query
  currently duplicated at `CatalogCurationView.py:143-149` and
  `pipes/access/utils.py:186-194`, returning a `QuerySet[User]` or list.
  Use it for both this feature and (optionally, as drive-by cleanup) the
  two existing call sites — but cleanup of the existing call sites is the
  builder's call, not required.
- **Item name/kind**: via `item.item.entity.name` / `item.item.entity.kind`
  off each `CatalogCurationItem` (per `pipes/catalog/models.py` —
  `CatalogItem.entity` FK).
- Building the "items in this CatalogGroup" set: `CatalogGroup.items` is a
  M2M to `CatalogItem` (not a FK on the item) — ungrouped items are
  computed as "not in any group's M2M," same approach
  `CatalogCurationView.get()` already uses (lines 112-138).
- The AJAX preview endpoint and the send endpoint should share the same
  underlying resolution function (recipients + items-by-section, given
  `approval_required: bool`) so the modal's counts can never drift from
  what actually gets sent.
- No new model/migration is needed — this feature reads existing data
  only (no "notification sent" log is in scope per Non-goals).

## What's left to the builder

- Exact endpoint URL names/paths (suggested above, not mandated).
- Whether the preview/send endpoints are plain Django views or small DRF
  views — follow whatever's more consistent with this page's existing
  HTMX/plain-POST patterns.
- Exact modal markup/JS wiring (Bootstrap modal + fetch, consistent with
  the rest of `catalog-curation.html`'s existing HTMX usage elsewhere on
  the page).
- Exact subject/body copy wording (kept to the structure described above).
- Whether `get_curators_for_scope` also replaces the two existing inlined
  call sites, or is additive-only.
