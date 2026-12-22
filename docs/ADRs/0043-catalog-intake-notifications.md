# ADR 0043 — Catalog Intake Notifications

**Date:** 2026-12-18
**Updated:** 2026-12-21, 2026-12-22
**Status:** Accepted

---

## Context

A catalog item passes through several hands: a user submits a master to a catalog, curators curate it,
a catalog admin may add other people's masters, and an approver releases it to the public (ADR 0023,
ADR 0029, ADR 0039). Only the public-approval email exists, and it reaches the approver and the
curators. The people the item is about (its owner, authors and team contacts) and the submitter are
not told. The `notification` app (ADR 0042) holds the emails; it needs a layout that stays readable as
it grows from three emails to seven.

## Decision

> ADR 0044: the senders below are split into `build_*` plan builders and one shared `send_plans`; which recipients are emailed follows `PIPES_ENVIRONMENT` and the acting user (everyone in prod, a superuser's ticks elsewhere, nobody otherwise). The default recipients described here are what the plan offers (all of them in prod).

### 1. Four emails

| # | Event and trigger | Recipients |
|---|-------------------|------------|
| 1 | A user submits a master to a catalog (`CatalogMasterSubmitToCatalogView`, after `lifecycle.add_to_catalog`) | one message to the submitter with the item's contacts in Cc (the contacts are the To line when the submitter has no email address); the body lists who is CCed |
| 2 | Same trigger: curation requested | one message to all the active curators of the catalog and of the item's group (when set; an ungrouped item: the ungrouped section), without the submitter |
| 3 | A catalog admin adds masters (`CatalogItemAddView`) | one email per added item, To all of that item's contacts together; contacts of different items never share an email, and a person who is a contact of two items gets two emails; the acting admin is not a recipient but is Cc'd on every email, and the body says so; the Add Items side panel adds in one step with a note that the contacts will be notified; a superuser sees a "Notification controls" block with a box per contact (ADR 0044), and outside prod a non-superuser adds the items without any email |
| 4 | Approval for public (`approve_public`, or `curate` that sets or keeps the item public) | one message: To the item's contacts, only when the item newly becomes public, else To the approver; Cc the approver (when there are contacts), the submitter (newly public only), the other catalog admins and the curators of the catalog and of the item's section (group, or the ungrouped section) |

A newly public item is one whose `approved_public` was false before the action and true after,
including a submitter's pre-approval applied automatically at curation (ADR 0039). A later
curation of an item that is already public emails the approver, the admins and the curators, never the contacts.

### 2. The item's contacts

`item_contacts(metadata)` returns the lower-case addresses of the first tier that has a valid one;
tiers are not combined:

1. `metadata['owner']['email']`, read when `owner` is a dict (no family schema defines `owner`);
2. `metadata['teams'][*]['contact']`;
3. `metadata['authors'][*]['email']`.

A string value is split on `;` and `,`. A part is kept only when Django's `validate_email` accepts it
and it contains no whitespace or control character, so display-name forms, `mailto:` and values with
a newline are rejected, which also keeps header injection out. A tier without a valid address falls
through to the next. Emails 1 to 3 read the item's `pending_metadata` (a new item has no live copy);
email 4 reads `live_metadata`. The contacts are people the item names, not PIPES users, so their
addresses are used as given.

### 3. Rules common to the four

- One message per recipient, except the added-items email (3), which is one per item To all of its contacts, the submission email (1), which is To the submitter and Cc the contacts, the approval email (4), which is To the contacts (or, with none, the approver) and Cc the approver, the submitter, the admins and the curators, and the curation request (2): it is a single message with every curator in the To line and named in the body, so each curator knows who else was asked and that someone else may take it. No email is blind-copied. The added-items email (3) is one message per item to that item's contacts and Cc's the acting admin so they hold a copy.
- Addresses are de-duplicated case-insensitively across roles: a person who is the submitter, a
  curator and an author receives one email per event. The acting user is not a recipient of an email
  about their own action unless it is addressed to them by role (the submitter receives email 1; the
  admin who adds items receives no email about it; a submitter who is also a curator receives email 1 only).
- Curators are emailed only while active and with an email address (ADR 0042 §3).
- Every message is sent through `fail_safe` and never blocks or rolls back the action. A view sends
  after the transaction has committed, from the final saved rows: in the admin bulk add, after the
  group is set, and only when every add succeeded.
- Emails 1 to 3 carry a short summary and links; contacts may have no PIPES account, so the text says
  a login is needed to follow the links.

### 4. Layout: one package per event

```
pipes/notification/helpers/
  sender.py (fail_safe), curators.py, addresses.py, item_contacts.py, items.py   # shared modules
  intake/       submitted.py (1), curation_requested.py (2), added_by_admin.py (3)
  approval/     public_approval.py (4, and the approver and curator email)
  curation/     recipients.py, reminder.py (the section reminder, ADR 0024)
  invitation/   access_invitation.py (ADR 0027)
templates/notification/<event>/…     tests/ mirrors helpers/
```

Code used by more than one event is a module directly in `helpers/`; everything else stays in its event package.
Templates are named `<email>-subject.txt`, `<email>-body.txt` or `<email>.html` under the event's
folder.

## Consequences

- A new notification is one module in its event package plus its templates and a call from the view
  that triggers it.
- The submitter, the item's contacts and the curators now hear about the item's entry into a catalog;
  the contacts also hear when it is released to the public.
- A contact address that is wrong (a mistyped `teams[].contact`) is skipped silently; the email falls
  through to the next tier or goes to nobody.

## Related

ADR 0023 (public approval), ADR 0024 (curator reminder), ADR 0027 (access invitation), ADR 0029
(catalog item workflow), ADR 0039 (self-submission), ADR 0042 (notification app).
