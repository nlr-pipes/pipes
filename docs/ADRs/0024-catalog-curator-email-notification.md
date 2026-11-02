# ADR 0024 — Catalog Curator Email Notification

**Date:** 2026-11-02
**Updated:** 2026-11-02
**Status:** Accepted

---

## Context

The per-catalog Curation page (`/catalogs/<pk>/curation/`, `CatalogCurationView` /
`catalog-curation.html`, ADR 0020 as amended by ADR 0021/0022/0023) lets an Admin and
scoped Curators see which items still need attention, but there is no way to proactively
tell a curator their items are waiting — a curator only finds out by visiting the page.
For a catalog with many curators spread across several `CatalogGroup` sections and the
Ungrouped section, an Admin has no way to nudge everyone at once without manually tracking
who is responsible for what.

This ADR adds a one-click "Notify Curators via Email" action to the Curation page that
resolves every curator's own outstanding items (respecting the same three-scope model as
curation permissions themselves) and sends each one a personalized email.

---

## Decision

### 1. Resolution logic lives in `pipes/catalog/notify.py`

`resolve_curator_notifications(catalog, require_public_approval)` is the single source of
truth for "who gets notified, and about what." It mirrors the same three-scope model used
for curation permissions (ADR 0020 §1, ADR 0021 §1, ADR 0022):

- **Per-`CatalogGroup` curators** — notified only about that group's own qualifying items.
- **Ungrouped-scope curators** (a Curator bound to the catalog's `CatalogUngroupedScope`
  row, ADR 0022) — notified only about items in no `CatalogGroup`. Qualifying ungrouped
  items are always computed directly (catalog's qualifying items minus any grouped item),
  independent of whether a `CatalogUngroupedScope` row has ever been persisted for that
  catalog — a lazily-created scope row is not a precondition for the ungrouped items
  themselves to exist or be notifiable, only for an ungrouped-scoped curator group to bind
  to it.
- **Catalog-wide curators** — notified about every qualifying item across every section,
  tagged with that item's own `CatalogGroup` name (or "Ungrouped Items") as its section
  label.

A user who qualifies through more than one scope (e.g. a catalog-wide Curator who is also
a `CatalogGroup`-scoped Curator) receives exactly **one** consolidated, deduplicated
email — `resolve_curator_notifications` merges all three scopes per user (`_add()`'s
per-user `seen` set keyed by item id) rather than sending multiple emails or letting a
duplicate item appear twice within one email. A recipient with zero qualifying items, or a
blank email address, is excluded entirely — nothing is sent and they are not counted.

### 2. Status filter: qualifying = not fully done

An item "qualifies" for notification when its `CatalogCurationItem.status` is
`uncurated` or `in_curation`. When the Admin checks "Require curators to mark items as
Approved for Public" on the Curation page, a `curated`-but-not-yet-`approved_public` item
(ADR 0023) also qualifies — it's `curated` but not yet done in the fuller sense the Admin
is asking curators to complete. A `curated` item that is already `approved_public=True` is
never included, with or without that checkbox.

### 3. Preview before send; distinct-item counts

"Notify Curators via Email" first calls `CatalogNotifyCuratorsPreviewView`
(`POST /catalogs/<pk>/notify-curators/preview/`, `catalog_notify_curators_preview`) to
return recipient/item/group counts without sending anything, shown in a confirmation
modal. The `items` count is the number of **distinct** items across all recipients
(`{ni.curation_item.item_id for n in notifications for ni in n.items}`), not
recipients × items — two curators both seeing the same six items is reported as "6 items,"
not "12 items." Confirming calls `CatalogNotifyCuratorsSendView`
(`POST /catalogs/<pk>/notify-curators/send/`, `catalog_notify_curators_send`), which sends
each resolved notification's email and redirects back to the Curation page with a
`messages`-framework banner summarizing how many were actually sent (pluralized
correctly; "no curators had pending items" when there is nothing to send, never a success
banner claiming "0 curators" were emailed).

Both views are Admin-only (`user_has_role_on_object(user, catalog, min_level=5)` or
superuser) — only an Admin can trigger a notification sweep across every section, even
though an individual curator's own section-scoped permissions are what determines which
items that curator is told about.

### 4. Email content

`send_notification_email(request, catalog, notification, require_public_approval)` renders
`catalog-curation-notify-email-subject.txt` and `catalog-curation-notify-email-body.txt`
(plain text, not HTML) and sends via `django.core.mail.send_mail`. Both templates wrap
their content in `{% autoescape off %}...{% endautoescape %}` — Django's `render_to_string`
autoescapes by default, which is correct for HTML output but wrong for a plain-text email
body (an item or catalog name containing `&`, `<`, `>`, `"`, or `'` must render literally,
not as an HTML entity).

A recipient's items are grouped into sections by label (`CatalogGroup.name` or "Ungrouped
Items") and ordered deterministically: `CatalogGroup`s first, in the catalog's own display
order (`order`, `name` — the same ordering `CatalogCurationView` uses for the page itself),
then "Ungrouped Items" always last. Items within a section are sorted alphabetically by
display name, resolved the same way the Curation page template resolves it
(`metadata.display_name` → `metadata.name` → `entity.name`). Each item line includes its
kind label (`get_kind_label`), current status label, and an absolute URL
(`request.build_absolute_uri`) to its `catalog_item_curate` page.

`send_notification_email`'s try/except wraps the entire function body — context building
(`get_kind_label`, `reverse`, `build_absolute_uri`), both template renders, and
`send_mail` itself — not just the `send_mail` call. Any unexpected failure anywhere in this
function is caught, logged, and returns `False` rather than propagating and corrupting the
send view's success count; a single recipient's failure must never abort notifying the
rest of the catalog's curators.

### 5. Frontend: preview-then-confirm, CSRF via the DOM not the cookie

`pipes/catalog/static/js/notify-curators.js` drives the "Notify Curators via Email" button
on `catalog-curation.html`: click → fetch the preview endpoint → show a confirmation modal
with the resolved counts → Confirm builds and submits a plain POST `<form>` to the send
endpoint (not another fetch), so the normal page redirect + `messages` banner flow applies.

The CSRF token is read from a hidden `{% csrf_token %}` input rendered inside the Notify
Curators card (`catalog-curation.html`), via
`document.querySelector('[name=csrfmiddlewaretoken]').value` — the same pattern
`catalog-detail.html` already uses for its own fetch calls — not from the `csrftoken`
cookie via `document.cookie` regex matching. Production sets `CSRF_COOKIE_HTTPONLY = True`
(`pipes/settings/production.py`), so the cookie is never visible to JavaScript there; the
token must come from a form field instead. The same token value is used both for the
preview fetch's `X-CSRFToken` header and for the dynamically-built send `<form>`'s hidden
`csrfmiddlewaretoken` input.

The preview fetch checks `response.ok` and falls back to a user-facing `alert()` on
failure rather than failing silently, and the Confirm button disables itself as the first
action in its click handler to prevent a double-click from submitting the send form twice
(and sending duplicate emails).

---

## Consequences

- An Admin can nudge every curator across every section of a catalog in one action,
  without needing to know in advance who is responsible for which section.
- Curators are notified strictly within their own granted scope — the email content
  mirrors the same three-scope permission model already governing what they're allowed to
  curate, so there is no information leak about items outside a curator's own section(s).
- A catalog-wide curator's email is a strict superset of what any scoped curator sees for
  that catalog, consistent with catalog-wide being a strict superset of the other two
  scopes everywhere else in the curation permission model.
- This ADR introduces no new permission model and no change to `resolve_curator_notifications`'s
  underlying scope-resolution rules (`user_can_curate`/`user_can_curate_group`/
  `user_can_curate_ungrouped`) — it is purely a notification/reporting layer on top of the
  existing curation scopes.
- `CatalogGroup.name` collisions across sections (two different groups sharing a display
  name) are not addressed by this ADR's section-label grouping or ordering and are left
  for a future change if they become a real problem.
