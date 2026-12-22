# ADR 0023 — Public Approval Flag with Terms Agreement Gate

**Date:** 2026-11-02
**Updated:** 2026-11-02, 2026-11-02, 2026-11-02, 2026-11-02, 2026-11-09, 2026-11-10, 2026-11-22, 2026-12-01 (×2), 2026-12-14, 2026-12-16, 2026-12-18, 2026-12-21, 2026-12-21, 2026-12-22
**Status:** Accepted

---

## Context

A curated version is released to logged-in viewers who can see its catalog. Making it visible to
anonymous internet visitors is a separate, deliberate act that requires agreement to the
Publication Disclaimers, which state what an uploader represents and warrants about User Data: the right to share it,
that it contains no CUI, PII, export controlled data or restricted commercial data sets, and the license to host, display
and distribute Public User Data (`publication-disclaimers.html`, served at `/publication-disclaimers/`, a footer-linked
standalone page, `pipes/home`). The system records who approved an item for
public and when.

---

## Decision

### 1. `approved_public`: a boolean flag on the catalog item

Each per-catalog `CatalogItem` carries `approved_public` (default `False`) plus
`published_by`/`published_at`. The flag is per `(catalog, entity)` and applies to that row's live
copy only: approving X in Catalog A does not make it public in Catalog B (ADR 0029 §1–§2). It is
orthogonal to `status`, not a fourth status value.

### 2. Invariant: `approved_public=True` implies `status='published'`

`lifecycle.set_approved_public` (`pipes/catalog/helpers/lifecycle.py`) refuses unless
`status='published'`. Every transition out of that state clears the flag:

- **Withdraw curation** (Published → In Curation) clears `approved_public`,
  `published_by` and `published_at`.
- **Curate** (In Curation → Published) on an item that is already `approved_public`
  keeps the flag only when the same POST re-agrees to the Publication Disclaimers; otherwise the
  flag is cleared and the new version is released to logged-in viewers only.
- **Clear public** (`clear_approved_public`) turns the flag off on its own.

Each clear appends a History line (ADR 0029 §6).

### 3. Publication Disclaimers agreement

Agreement is a POST-only checkbox, `agree_publication_disclaimer`, never persisted. The
`approve_public` action requires `status='published'` AND the checkbox, else the action is
refused with "Agree to the Publication Disclaimers to approve this item for public." and nothing is
saved. The checkbox must be checked fresh on every approval, even by the same curator for the
same item — ADR 0039 defines one narrow, content-fingerprint-tied exception to this. The only
durable trace is `published_by`/`published_at`. The checkbox's label links to the Publication
Disclaimers page (`{% url 'publication_disclaimers' %}`, `target="_blank"`); there is no click
tracking.

### 4. UI

The Approve Public control lives in the live-actions block of the catalog item page
(`partials/catalog-item-live-actions.html`), shown to a Curator at the item's scope when the
item is Published and not yet public. It posts to `CatalogItemActionView`
(`catalog_item_action`, `action=approve_public`). A "Clear public" action posts
`action=clear_public`. Blocked actions render disabled with a reason (ADR 0029 §9). After a
successful action the view redirects back to the item page with a Django `messages` banner.

### 5. Badges

`approved_public` is shown as an "Approved Public" badge beside the status
badge, never as a status.

---

## Consequences

- Setting `approved_public` requires the same Curator grant as any other action on
  `CatalogItemActionView` (ADR 0020 §1–§2).
- Anonymous visibility requires `approved_public=True` on a live copy in a public catalog
  (ADR 0025, ADR 0029 §8).
- The only other model field behind approval is `published_by`/`published_at`; there are no
  terms-agreement fields.

---

## Addendum: Public-approval confirmation email

A successful `approve_public` action, or a `curate` action that keeps an already-public item
public, sends a confirmation email: `pipes/notification/helpers/approval/public_approval.py:
build_public_approval_plan(request, item, *, notify_contacts=False)` (ADR 0042, ADR 0044) builds it and
`pipes/notification/helpers/plan.py:send_plans` sends it, called from `CatalogItemActionView.post()` after the
transition succeeded (never on a rejected attempt). Before the action, the button's `preview=1` POST
returns the same email as step 2 of a large centered modal (`notification/approval/_approval_preview.html`: a recipients column with To and Cc sections and, beside it, the To and Cc lines that follow the ticked boxes, the subject and the email as the recipient sees it) and writes nothing; the real POST carries the ticked
`recipients`.

**Recipients (one message):**
- **To:** when the item newly becomes public (`approve_public`, or a `curate` that sets
  `approved_public`, including a pre-approval applied at curation, and it was not public before),
  each contact of the live copy (`owner.email`, else `teams[].contact`, else `authors[].email`;
  ADR 0043), one box per address. Re-curating an item that was already public has no To contacts.
  With no contacts, the To line is the acting user (`request.user`, "You", the approver).
- **Cc:** the acting user when there are contacts, the submitter (`CatalogItem.created_by`, active
  account, only when the item newly becomes public), the other **catalog admins** (users holding the
  Admin role on the catalog or on the item's own section: its `group`, or the ungrouped section,
  `CatalogUngroupedScope`, ADR 0022) and the **curators** of the same scopes who are not admins.
  Uses `pipes/notification/helpers/curators.py:holders_for_resource`/`curators_for_resource`/
  `admins_for_resource`. A user with no email, a deactivated one, or an address already listed
  is left out.
- **Bcc:** none.
- It is always one message with one To line and one Cc line, never a copy per person. When no To
  address is chosen (for example the contacts are left unticked), the chosen Cc addresses become the
  To line (`send_plans`); with no recipient at all, nothing is sent and the sender returns `False`.
- A superuser outside prod ticks the boxes (the approver starts ticked, everything else unticked);
  in prod every box is ticked and locked (ADR 0044).

**Body:** an HTML email (`notification/approval/public-approval.html`) built from the same
`build_metadata_sections(item.live_metadata, schema_class)` data the public detail page renders, with
values rendered by `email_tags.email_value` (inline styles and tables, one font family, 12px text),
with links to the catalog's browse page and the item's page
(`request.build_absolute_uri(reverse(...))`).

**Fire-and-log, never raises.** The whole body is wrapped in `try`/`except Exception`, logging
and returning `False` on any failure, so a send failure never blocks the transition, the success
banner or the redirect.

**Subject-line sanitization.** The subject embeds the item's display name (`metadata.display_name`
→ `metadata.name` → `entity.name`), with whitespace collapsed via `' '.join(item_name.split())` so
embedded newlines cannot raise `BadHeaderError`. The HTML body uses the unsanitized name.


## Addendum: verification checkbox

Every place that asks for the Publication Disclaimers agreement (Approve for Public Release, keeping an item public at curation, confirming changes to a pre-approved item, and the public pre-approval on Publish to Catalog) also shows a second checkbox, `verified_org_license`: "I have verified that this resource (model, tool, dataset, etc.) has obtained approval from the organization and has the proper license in place to make it public." It replaces the former warning text. The server counts the agreement as given only when both boxes are posted; the buttons that need it stay disabled until both are ticked.
