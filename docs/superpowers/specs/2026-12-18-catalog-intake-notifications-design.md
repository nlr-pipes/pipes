# Catalog intake notifications — design

**Status:** builder check done; awaiting your approval. Size: project (four new emails plus a re-organisation of the `notification` app).

## Intent
People with a stake in a catalog item should hear about its life in a catalog: the submitter and the item's contacts when it is submitted, the curators when curation is requested, the contacts when an admin adds it, and the contacts when it is approved for public release. Today only the approval email exists, and it reaches only the approver and the curators. The `notification` app (ADR 0042) should stay easy to read and review as it grows from three to seven emails.

## Goals
- Four new or extended emails (below), each sent after the triggering change has committed, never blocking it.
- One shared, tested rule for "the item's contacts".
- The `notification` app grouped by event (approach C), with one place for code shared between events.

## Non-goals / anti-goals
- No schema change: no `owner` field is added to any family; no migration.
- No in-app notifications, no preferences or opt-out, no email on any other lifecycle step (start curation, withdraw, pull in, archive, restore).
- Failure of any send must never fail or roll back the action; an email must never go to an address that is not a valid email address.
- No BCC on any email (ADR 0042 §3).

## The four emails
| # | Event (trigger) | Recipients | Content |
|---|---|---|---|
| 1 | A user submits a master to a catalog (`CatalogMasterSubmitToCatalogView`, after `lifecycle.add_to_catalog`) | the submitter + the item's contacts | Submission confirmation: item, catalog, group (if any), whether pre-approved for public, link to the item |
| 2 | Same trigger | catalog-wide curators + curators of the item's group (if any); minus the submitter | Curation request: item, catalog, group, submitter, link to the item |
| 3 | A catalog admin adds masters (`CatalogItemAddView`) | the contacts of each added item; one digest per recipient | "These items were added to <catalog>": list of that recipient's items with links |
| 4 | Approval for public (`approve_public`, or `curate` that keeps/sets public; today's `send_public_approval_email`) | today's To (approver) and Cc (other curators), unchanged and still sent on every such action; plus the item's contacts **only when the item newly becomes public** (`approved_public` false before, true after; this includes a submitter's pre-approval applied automatically at curation, ADR 0039) | Today's email body |

## The item's contacts (shared rule)
`item_contacts(metadata) -> list[str]` returns de-duplicated lower-case addresses from the **first tier that yields at least one valid address**; tiers are not combined:
1. `metadata['owner']['email']` if present (read only; no schema defines `owner` today)
2. `metadata['teams'][*]['contact']`
3. `metadata['authors'][*]['email']`

A value that is not a valid email address is skipped (GSC `teams[].contact` is an unvalidated string). *Builder-check calls:* a string value is split on `;` and `,`, each part is stripped and accepted only if Django's `validate_email` passes and it contains no whitespace or control character (so `Name <a@x>` and `mailto:` forms are rejected, which also blocks header injection); a value with no valid part falls through to the next tier; a non-dict `owner` is ignored. The tier order is the same for every family; a missing field yields no addresses. Emails 1 to 3 read the item's `pending_metadata` (a new item has no live copy); email 4 reads `live_metadata`.

## Rules common to all four
- One message per recipient: no recipient sees another's address. (Email 4's existing message keeps its To and Cc; each contact receives its own separate copy.)
- The acting user is never a recipient of an email about their own action when that email is not addressed to them by role: the admin who adds items (email 3) gets no digest even if they are a contact; a submitter who is also a curator gets email 1 only (email 2 omits them).
- Recipients are de-duplicated by lower-case address across all roles; a person who is the actor, a curator and a contact gets one email per event (the actor's own message wins).
- Curators are emailed only while active and with an address (ADR 0042 §3). A blank actor email skips only the actor's message.
- Each send goes through `fail_safe` (returns False, logs, never raises). Views send after the transaction has committed, from the final saved rows: in the admin bulk add this is after the `transaction.atomic()` block and after the group is set.
- Emails 1 to 3 carry a short summary and links, not the metadata dump; contacts may not have PIPES accounts, so the text says links need a PIPES login.

## Approaches
- **A. Flat `helpers/`:** add four modules beside the existing ones. Rejected: eleven mixed modules.
- **B. Group by role** (`recipients/`, `emails/`, `backends/`): a clean list, but one event spans three folders.
- **C. Group by event (chosen by the user):** one package per event plus `shared/`.

## Layout (approach C)
```
pipes/notification/
  helpers/
    shared/         sender.py (fail_safe), curators.py (curators_for_resource), item_contacts.py
    intake/         submitted.py (1), curation_requested.py (2), added_by_admin.py (3)
    approval/       public_approval.py (4; extended)
    curation/       reminder.py, recipients.py (today's section reminder and its resolution)
    invitation/     invitation.py
    backends/       eml.py (local .eml backend)
  templatetags/     email_tags.py
  templates/notification/<event>/<email>-subject.txt, <email>-body.(txt|html)
  tests/            mirrors helpers/
```
Event-specific code stays in its package; only code used by more than one event is in `shared/`. Existing modules move here (imports, `EMAIL_BACKEND` path, templates, tests). The `.eml` backend and `email_tags` keep their behavior.

## Decisions taken by the user
Digest per recipient for email 3. Contacts get email 4 only when the item newly becomes public (option A). Contacts rule as above, no schema change. Layout C.

## Calls I made (builder check; correct me if wrong)
- Contact value parsing and the actor exclusions above.
- The admin bulk add is all-or-nothing today, so a failed add sends no email.
- No BCC and no compatibility shims for the moved modules; no deployment doc references the `EMAIL_BACKEND` path.

## Left to the builder
Wording of subjects and bodies (plain-text for 1 to 3; HTML for 4 as today, using `email_value`). The names of the public functions in the new modules, following `send_<x>_email(request, ...) -> bool`. How the views hand the final item(s) to the senders. Whether the bulk add sends emails inline or collected after the commit (it must be after). ADR 0043 records the recipient rule and the layout before any code is written; ADR 0042, CLAUDE.md, `02-project-structures.md` and the ADR table are updated to the new paths.
