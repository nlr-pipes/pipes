# ADR 0024 — Catalog Curator Email Notification

**Date:** 2026-11-02
**Updated:** 2026-11-02, 2026-11-09, 2026-11-09, 2026-11-22, 2026-11-23, 2026-11-24, 2026-12-14, 2026-12-16
**Status:** Accepted

---

## Context

The per-catalog Manage page (`/catalogs/<pk>/manage/`, `CatalogDetailView`/`catalog-detail.html`,
ADR 0020 as amended by ADR 0021/0022/0023/0029) lets an Admin and scoped Curators see which
items still need attention, but there is no way to proactively tell a curator their items
are waiting — a curator only finds out by visiting the page. For a catalog with many
curators spread across several `CatalogGroup` sections and the Ungrouped section, an
Admin has no way to nudge a specific section's curators without emailing every curator in
the catalog.

This ADR adds a "Send curation reminder email" action **per section** (each
`CatalogGroup` and the Ungrouped Items section) on the Manage page that resolves that
section's own curators and their outstanding items and sends each one a personalized
email — scoped strictly to that one section, never catalog-wide (§6).

---

## Decision

### 1. Resolution logic lives in `pipes/notification/helpers/recipients.py`

`resolve_curator_notifications(catalog, *, scope=None)` is the
single source of truth for "who gets notified, and about what." With `scope` omitted, it
mirrors the same three-scope model used for curation permissions (ADR 0020 §1, ADR 0021
§1, ADR 0022):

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
duplicate item appear twice within one email. A recipient with zero qualifying items, a
blank email address, or a deactivated account (`User.is_active=False`) is excluded
entirely — nothing is sent and they are not counted.

Passing `scope` (a specific `CatalogGroup` or `CatalogUngroupedScope` instance) restricts
resolution to that one section only: only curators bound **directly** to that resource
(never catalog-wide curators) and only that section's own qualifying items are resolved —
the per-section "Send curation reminder email" button (§6) always uses this form, so
a group's notify action can never reach curators or items outside that group, and never
implicitly notifies a catalog-wide curator either.

### 2. Qualifying items

A non-archived per-catalog `CatalogItem` qualifies when it has a pending copy (status Curation
Required or In Curation; reason `pending`), or when it has no pending copy but the master changed
since the copy was made (`lifecycle.master_changed`; reason `master_changed`, ADR 0029 §3). A
Published item with neither does not qualify, whether or not it is Approved Public. There
is no automatic email.

### 3. Preview before send; recipient emails listed, distinct-item count shown

Each section's "Send curation reminder email" button first calls that section's own
preview view (`CatalogGroupNotifyCuratorsPreviewView`/`CatalogUngroupedNotifyCuratorsPreviewView`,
`POST /catalogs/<pk>/groups/<cgid>/notify-curators/preview/` /
`POST /catalogs/<pk>/ungrouped/notify-curators/preview/`,
`catalog_group_notify_curators_preview` / `catalog_ungrouped_notify_curators_preview`) to
return that section's resolved recipient emails and distinct pending-item count
(`{'recipients': int, 'bcc_email': str, 'recipient_emails': [str, ...], 'items': int, 'section_items': int}`,
where `bcc_email` is `settings.PIPES_TEAM_EMAIL`, blind-copied on every reminder, §4)
without sending anything. The `items` count is the number of **distinct** items across all of that
section's recipients (`{ni.item.pk for n in notifications for ni in n.items}`), not recipients × items.
`section_items` (`recipients.py:section_qualifying_count`) is the number of qualifying items
in the section whether or not anyone would be emailed, so the modal can tell "nothing needs
curation" apart from "items are waiting but no bound member has the Curator role". The confirmation modal lists every recipient's email
address as a bullet list, plus the item count in its lead sentence, so an Admin can see
exactly who is about to be emailed and how much is pending before confirming — an Admin
recognizing a stale/wrong email on the list can cancel and go fix the underlying
`GroupMembership` first. Confirming calls the matching send view
(`CatalogGroupNotifyCuratorsSendView`/`CatalogUngroupedNotifyCuratorsSendView`,
`POST /catalogs/<pk>/groups/<cgid>/notify-curators/send/` /
`POST /catalogs/<pk>/ungrouped/notify-curators/send/`,
`catalog_group_notify_curators_send` / `catalog_ungrouped_notify_curators_send`), which
sends that section's resolved notifications and redirects back to the Manage page with a
`messages`-framework banner naming the section and summarizing how many were actually sent
(pluralized correctly; "no curators ... had pending items" when there is nothing to send,
never a success banner claiming "0 curators" were emailed).

All four views are Admin-only (`user_has_role_on_object(user, catalog, min_level=5)` or
superuser) — only an Admin can trigger a section's notification sweep, even though an
individual curator's own section-scoped permissions are what determines which items that
curator is told about. There is no catalog-wide "notify every curator in one click" action
— notifying must be done section by section, so an Admin can't accidentally email curators
outside the section they intended to nudge.

### 4. Email content

`send_notification_email(request, catalog, notification)` (`pipes/notification/helpers/curation.py`, ADR 0042) renders
`notification/emails/curation-reminder-subject.txt` and `notification/emails/curation-reminder-body.txt`
(plain text, not HTML) and sends one `EmailMessage` per recipient: `to` is the curator's
email, `bcc` is `settings.PIPES_TEAM_EMAIL` (env `PIPES_TEAM_EMAIL`, default
`pipes@nlr.gov`, the same address the public-approval email blind-copies; left out when
empty), and the sender is `DEFAULT_FROM_EMAIL`. The team therefore gets one copy per curator
emailed. The subject is `[PIPES] Curation reminder: <catalog name>`, collapsed to one line
so a newline in a catalog name can never break the header. Both templates wrap
their content in `{% autoescape off %}...{% endautoescape %}` — Django's `render_to_string`
autoescapes by default, which is correct for HTML output but wrong for a plain-text email
body (an item or catalog name containing `&`, `<`, `>`, `"`, or `'` must render literally,
not as an HTML entity).

A recipient's items are grouped into sections by label (`CatalogGroup.name` or "Ungrouped
Items") and ordered deterministically: `CatalogGroup`s first, in the catalog's own display
order (`order`, `name` — the same ordering `CatalogDetailView` uses for the page itself),
then "Ungrouped Items" always last. Items within a section are sorted alphabetically by
display name, resolved from the copy a curator sees (pending, else live): `metadata.display_name` → `metadata.name` → `entity.name`. Each item line includes its
kind label (`get_kind_label`), a `Status:` line as the Manage page shows it (`display_status`,
plus ", pending update: <status>" when a curated version has an update under review, ADR 0029
§2), an "Update available to pull in" line when the master changed, and an absolute URL
(`request.build_absolute_uri`, `https` in production through `SECURE_PROXY_SSL_HEADER`) to its
item page (`mycatalog_model_detail` / `mycatalog_dataset_detail`). The body closes with who
sent the reminder (the Admin's full name, else email) and why the recipient got it (they
hold the Curator role on these sections), then "— PIPES".

`send_notification_email`'s try/except wraps the entire function body — context building
(`get_kind_label`, `reverse`, `build_absolute_uri`), both template renders, and
the send itself — not just the send call. Any unexpected failure anywhere in this
function is caught, logged, and returns `False` rather than propagating and corrupting the
send view's success count; a single recipient's failure must never abort notifying the
rest of the catalog's curators.

### 5. Frontend: preview-then-confirm, CSRF via the DOM not the cookie

`pipes/catalog/static/js/notify-curators.js` drives every "Send curation reminder
email" button on `catalog-detail.html` (one per `CatalogGroup` plus Ungrouped
Items) through a single shared modal (`#notifyGroupCuratorsModal`), using event
delegation on `.notify-group-curators-btn` rather than one listener per button: click a
section's button → fetch that button's own `data-preview-url` → show the confirmation
modal (titled "Send curation reminder email — <name>"), body built from `recipient_emails`,
`items` and `section_items`: with recipients, "This emails a reminder to the curators of
'<name>' about N item(s) waiting for curation:" followed by a bullet list of addresses, then
"Each email lists the items and links straight to them.", plus "The PIPES team (<bcc_email>)
gets a blind copy of each." when `bcc_email` is set; with no recipients but
`section_items > 0`, a statement that N item(s) need curation but no member of the section's
access groups has the Curator role (Send Reminder disabled); with neither, "Nothing in '<name>'
needs curation right now" (Send Reminder disabled). Each value is HTML-escaped via a throwaway
`<div>.textContent`, not interpolated raw, since an email address or group name is
attacker-/user-influenced content being written into `innerHTML`) → Confirm builds and
submits a plain POST `<form>` to that same
button's `data-send-url` (not another fetch), so the normal page redirect + `messages`
banner flow applies. The clicked button is remembered (`pendingBtn`) so Confirm always
targets the section the modal is currently describing, even with many buttons sharing one
modal.

The CSRF token is read from a hidden `{% csrf_token %}` input already present on the page
(`catalog-detail.html`), via `document.querySelector('[name=csrfmiddlewaretoken]').value`
— not from the `csrftoken` cookie via `document.cookie` regex matching. Production sets
`CSRF_COOKIE_HTTPONLY = True` (`pipes/settings/production.py`), so the cookie is never
visible to JavaScript there; the token must come from a form field instead. The same token
value is used both for the preview fetch's `X-CSRFToken` header and for the
dynamically-built send `<form>`'s hidden `csrfmiddlewaretoken` input.

The preview fetch checks `response.ok` and, on failure, opens the modal with an inline
error ("Could not load the reminder preview.") and Send Reminder disabled, rather than
failing silently or using a browser `alert()`, and the Confirm button disables itself as the first
action in its click handler to prevent a double-click from submitting the send form twice
(and sending duplicate emails).

### 6. Button placement: inside each section, never catalog-wide

Each `CatalogGroup`'s card in the "Grouped Items" section, and the "Ungrouped Items" card,
render their own "Send curation reminder email" button (admin-only,
`.notify-group-curators-btn`, `data-preview-url`/`data-send-url`/`data-group-name`
pointing at that section's own URLs) directly below that section's collaborator/access
panel. There is no catalog-wide notify button anywhere on the page.

The button's context comes from one helper, `pipes/catalog/helpers/utils.py:section_notify_context(catalog, catalog_group=None)`
(preview URL, send URL, section name). `CatalogDetailView` uses it for the full page, and the
HTMX re-renders of a section's access panel use it too
(`render_catalog_group_collaborators` with the inline template, and
`render_catalog_ungrouped_collaborators`, both passing it as `render_collaborators_partial`'s
`extra_context`). So creating, attaching or detaching an access group, editing its members or
sending invitations keeps the button in the panel without a page reload.

---

## Consequences

- An Admin can nudge a specific section's curators without emailing every curator in the
  catalog — notifying is scoped by construction, not by an admin remembering to filter.
- Curators are notified strictly within their own granted scope — the email content
  mirrors the same three-scope permission model already governing what they're allowed to
  curate, so there is no information leak about items outside a curator's own section(s).
- There is no catalog-wide "notify everyone" action — a catalog-wide curator (who would
  previously have appeared in every section's sweep plus a combined one) is only reached
  by *directly* notifying them via a `GroupResourceBinding` on the `Catalog` itself; a
  per-`CatalogGroup`/per-Ungrouped-section send with `scope` set never resolves catalog-wide
  curators, since `curators_for_resource(scope)` only looks at bindings on `scope` itself.
- This ADR introduces no new permission model and no change to the underlying
  scope-resolution rules (`user_can_curate`/`user_can_curate_group`/
  `user_can_curate_ungrouped`) — it is purely a notification/reporting layer on top of the
  existing curation scopes.
- `CatalogGroup.name` collisions across sections (two different groups sharing a display
  name) are not addressed by this ADR's section-label grouping or ordering and are left
  for a future change if they become a real problem.
