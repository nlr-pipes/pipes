# Catalog Intake Notifications Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add four catalog-lifecycle emails (submitted, curation requested, added by admin, approved for public to contacts) and reorganise the `notification` app by event.

**Architecture:** `pipes/notification/helpers/` becomes one package per event (`intake`, `approval`, `curation`, `invitation`) plus `shared/` (fail-safe sender, curator lookup, address handling, item contacts, item links) and `backends/`. Existing views stay where they are and call the senders after the change has committed. A shared `item_contacts(metadata)` implements the owner → team contact → author cascade.

**Tech Stack:** Django, `django.core.mail.EmailMessage`, Django test runner in docker compose.

**Spec:** `docs/superpowers/specs/2026-12-18-catalog-intake-notifications-design.md` (read it with this plan; ADR 0042 is the base this extends).

## Global Constraints

- ADR first: Task 1 writes ADR 0043 before any code (CLAUDE.md §4).
- CLAUDE.md §8: helper modules live under `pipes/notification/helpers/`; every new directory has an `__init__.py`.
- Layout (approach C) exactly: `helpers/shared/`, `helpers/intake/`, `helpers/approval/`, `helpers/curation/`, `helpers/invitation/`, `helpers/backends/`; templates in `templates/notification/<event>/`; `tests/` mirrors `helpers/`.
- Contacts: first tier with at least one valid address, tiers not combined: `metadata['owner']['email']` (dict form only), then `metadata['teams'][*]['contact']`, then `metadata['authors'][*]['email']`. A string is split on `;` and `,`; each part is stripped and kept only if Django `validate_email` passes and it has no whitespace or control character. No schema change, no migration.
- Emails 1 to 3 read `item.pending_metadata`; email 4 reads `item.live_metadata`.
- One message per recipient; no BCC; every send through `fail_safe` (returns False, logs, never raises); views send after the transaction has committed, from final saved rows.
- Acting user is excluded from email 3 and (as a curator) from email 2; addresses are de-duplicated case-insensitively.
- Email 4 to contacts only when the item newly becomes public (`approved_public` false before, true after, including auto-applied pre-approval); today's To/Cc approval email is unchanged and still sent on every approval or curation that leaves the item public.
- Tests run only via `docker compose exec app python manage.py test <labels> --settings pipes.settings.local`. Cognito tests in `pipes.accounts` fail on a missing env var; ignore them.
- Docs updated in the same change: CLAUDE.md tree, `docs/claude/02-project-structures.md`, ADR 0042 (layout), ADR 0043, ADR table, ADRs 0023/0024/0027 paths.

## Review Focus

- `a@x.org; b@x.org` yields both addresses; `Name <a@x.org>`, `mailto:a@x.org` and a value with a newline yield none and fall through to the next tier (Task 2).
- A person who is submitter, curator and author gets exactly one email per event (Tasks 3, 4).
- A bulk add where one item fails sends no email at all (Task 4).
- Re-curating an already-public item sends the approver/curator email but nothing to contacts; the first approval sends contacts one message each, and a contact who is also the approver or a Cc'd curator gets no extra copy (Task 5).
- A submitter with a blank email still gets their other emails sent, a deactivated curator gets nothing, and a catalog with no group notifies catalog-wide curators only (Task 3).

---

### Task 1: ADR 0043

**Files:**
- Create: `docs/ADRs/0043-catalog-intake-notifications.md`
- Modify: `docs/claude/04-adrs-table.md`

- [ ] **Step 1: Write ADR 0043** (Status Proposed, dated 2026-12-18, current-system wording per CLAUDE.md §5): the four emails with trigger and recipients, the contacts cascade and address validation, the common rules (one message per recipient, de-duplication, acting-user exclusions, after-commit sending, no BCC), the "newly public" rule for contacts, and the event-grouped layout. Copy the values from the spec.
- [ ] **Step 2: Add the 0043 row** to `docs/claude/04-adrs-table.md`.
- [ ] **Step 3: Commit** `docs(notification): add ADR 0043 catalog intake notifications`.

---

### Task 2: Re-organise into event packages (pure move, no behaviour change)

**Files (use `git mv`; fix imports, patch targets and template names):**
- `helpers/sender.py` → `helpers/shared/sender.py`; `curators_for_resource` leaves `helpers/recipients.py` for new `helpers/shared/curators.py`
- `helpers/recipients.py` → `helpers/curation/recipients.py`; `helpers/curation.py` → `helpers/curation/reminder.py`
- `helpers/public_approval.py` → `helpers/approval/public_approval.py`
- `helpers/invitation.py` → `helpers/invitation/access_invitation.py`
- `helpers/eml_backend.py` → `helpers/backends/eml.py`; update `EMAIL_BACKEND` in `pipes/settings/local.py`
- Templates: `emails/curation-reminder-{subject,body}.txt` → `curation/reminder-{subject,body}.txt`; `emails/public-approval.html` → `approval/public-approval.html`; `emails/invitation-{subject,body}.txt` → `invitation/access-invitation-{subject,body}.txt` (all under `templates/notification/`)
- Tests: `test_sender.py` → `tests/shared/test_sender.py`; `test_recipients.py`, `test_curation_reminder.py` → `tests/curation/test_recipients.py`, `tests/curation/test_reminder.py`; `test_public_approval.py` → `tests/approval/`; `test_invitation_email.py` → `tests/invitation/test_access_invitation.py`; `test_eml_backend.py` → `tests/backends/test_eml.py`; `test_email_tags.py` stays
- Import sites: the six catalog views and three access views listed by `grep -rln "pipes.notification" pipes`, plus `pipes/catalog/tests/test_catalog_item_action_view.py` (patch target)

**Interfaces:**
- Produces: `pipes.notification.helpers.shared.sender.fail_safe`, `pipes.notification.helpers.shared.curators.curators_for_resource(resource) -> list[User]`, `...curation.recipients.{resolve_curator_notifications, section_qualifying_count, section_count, CuratorNotification, NotifyItem, UNGROUPED_SECTION_LABEL}`, `...curation.reminder.send_notification_email`, `...approval.public_approval.send_public_approval_email`, `...invitation.access_invitation.send_invitation_email`, `...backends.eml.EmlFileEmailBackend`. Names and behaviour are unchanged.

- [ ] **Step 1: Move the tests first** and re-point their imports and `patch(...)` targets to the new module paths (including `LOGGER` and `BACKEND` constants in the eml test).
- [ ] **Step 2: Run** `... test pipes.notification --settings pipes.settings.local`. Expected: FAIL (ImportError).
- [ ] **Step 3: Move the modules and templates** per the list, create the `__init__.py` files, update every import and template name; no logic change.
- [ ] **Step 4: Grep** `grep -rn "helpers\.\(sender\|recipients\|curation\|public_approval\|invitation\|eml_backend\)\b\|notification/emails" pipes docs CLAUDE.md README.md`. Expected: only ADR prose still to be rewritten in Task 7.
- [ ] **Step 5: Run** `... test pipes.notification pipes.access pipes.catalog --settings pipes.settings.local` (about 7 minutes). Expected: PASS.
- [ ] **Step 6: Commit** `refactor(notification): group helpers, templates and tests by event`.

---

### Task 3: Shared addresses, contacts and item links

**Files:**
- Create: `helpers/shared/addresses.py`, `helpers/shared/item_contacts.py`, `helpers/shared/items.py`
- Test: `tests/shared/test_addresses.py`, `tests/shared/test_item_contacts.py`, `tests/shared/test_items.py`

**Interfaces:**
- Produces: `valid_emails(value: object) -> list[str]` (lower-case; a non-str or empty value gives `[]`); `unique_addresses(*address_lists: Iterable[str], exclude: Iterable[str] = ()) -> list[str]` (first occurrence order, case-insensitive, blanks dropped); `item_contacts(metadata: dict | None) -> list[str]`; `item_detail_url(request, item) -> str` (absolute; `mycatalog_model_detail` for `catalog_model`, else `mycatalog_dataset_detail`, `kwargs={'pk': item.pk}`); `item_display_name(item) -> str` (pending metadata when the item has a pending copy, else live; `display_name` → `name` → `entity.name`).

- [ ] **Step 1: Write failing tests.** `test_addresses.py`: `test_splits_on_semicolon_and_comma` (`'a@x.org; b@x.org,c@x.org'` → three), `test_rejects_display_name_mailto_whitespace_and_newline` (`'Name <a@x.org>'`, `'mailto:a@x.org'`, `'a b@x.org'`, `'a@x.org\nBcc: z@x.org'` → `[]`), `test_non_string_gives_empty`, `test_unique_is_case_insensitive_and_excludes`. `test_item_contacts.py`: owner wins over teams and authors; owner not a dict is ignored; teams used when owner missing or has no valid email; authors used last; tiers are not combined; invalid `teams[].contact` falls through to authors; `None` and `{}` give `[]`; result is de-duplicated. `test_items.py`: URL name per kind, display-name fallbacks.
- [ ] **Step 2: Run** `... test pipes.notification.tests.shared --settings pipes.settings.local`. Expected: FAIL (modules missing).
- [ ] **Step 3: Implement the five functions** with the signatures above; `valid_emails` uses `django.core.validators.validate_email`.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(notification): shared address, contact and item-link helpers`.

---

### Task 4: Intake emails 1 and 2 (submission)

**Files:**
- Create: `helpers/intake/submitted.py`, `helpers/intake/curation_requested.py`, templates `templates/notification/intake/submitted-{subject,body}.txt` and `curation-requested-{subject,body}.txt`
- Modify: `pipes/catalog/views/CatalogMasterSubmitToCatalogView.py` (keep the item returned by `lifecycle.add_to_catalog`; call both senders after it succeeds)
- Test: `tests/intake/test_submitted.py`, `tests/intake/test_curation_requested.py`, `pipes/catalog/tests/test_catalog_submit_notifications.py`

**Interfaces:**
- Consumes: `fail_safe`, `curators_for_resource`, `unique_addresses`, `item_contacts`, `item_detail_url`, `item_display_name` (Tasks 2, 3).
- Produces: `send_submitted_emails(request, item) -> int` and `send_curation_requested_emails(request, item) -> int`, each returning the number of messages sent. Submitted: one message to each of the submitter (`request.user.email`, skipped if blank) and `item_contacts(item.pending_metadata)`, de-duplicated; subject names the item and catalog; body gives item, kind, catalog, group, whether pre-approved for public (`item.pre_approved_public`), the link, and that a PIPES login is needed. Curation requested: one message per active curator with an email of the catalog and of `item.group` (when set), de-duplicated, excluding the submitter's address; body gives item, catalog, group, submitter name, link.

- [ ] **Step 1: Write failing tests** for the senders (`test_submitted_goes_to_submitter_and_contacts_one_message_each`, `test_person_who_is_submitter_and_author_gets_one_email`, `test_blank_submitter_email_still_notifies_contacts`, `test_mentions_pre_approval`, `test_curation_requested_goes_to_catalog_and_group_curators`, `test_no_group_notifies_catalog_curators_only`, `test_submitter_who_is_curator_is_excluded`, `test_deactivated_and_blank_email_curators_skipped`, `test_send_failure_returns_fewer_and_never_raises`) and for the view (`test_submit_view_sends_both_emails_and_still_redirects`, `test_failed_submit_sends_nothing`, `test_email_failure_does_not_block_submission`).
- [ ] **Step 2: Run** `... test pipes.notification.tests.intake pipes.catalog.tests.test_catalog_submit_notifications --settings pipes.settings.local`. Expected: FAIL.
- [ ] **Step 3: Implement the senders and templates**, one `@fail_safe` inner function per message so one failure does not stop the rest; wire the view after `add_to_catalog` returns and before the success message.
- [ ] **Step 4: Run** the same command plus `pipes.catalog.tests` submit/master tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat(notification): email submitter, contacts and curators on submission to a catalog`.

---

### Task 5: Intake email 3 (added by admin, digest)

**Files:**
- Create: `helpers/intake/added_by_admin.py`, templates `templates/notification/intake/added-by-admin-{subject,body}.txt`
- Modify: `pipes/catalog/views/CatalogItemAddView.py` (collect the items; send after the `transaction.atomic()` block, on the success path only, after the group is set)
- Test: `tests/intake/test_added_by_admin.py`, `pipes/catalog/tests/test_catalog_item_add_notifications.py`

**Interfaces:**
- Consumes: Task 3 helpers.
- Produces: `send_added_by_admin_emails(request, catalog, items: Sequence[CatalogItem]) -> int`. Groups items by contact address (`item_contacts(item.pending_metadata)`), drops the acting user's address, and sends one message per address listing that address's items (name, kind, group, link), ordered by address.

- [ ] **Step 1: Write failing tests**: `test_one_digest_per_contact_listing_their_items`, `test_two_items_same_owner_one_email`, `test_item_with_no_contacts_sends_nothing`, `test_acting_admin_excluded_even_if_contact`, `test_view_sends_after_commit_with_group_set`, `test_failed_bulk_add_sends_nothing` (one id already in the catalog → `TransitionError`, rollback, empty outbox).
- [ ] **Step 2: Run** `... test pipes.notification.tests.intake.test_added_by_admin pipes.catalog.tests.test_catalog_item_add_notifications --settings pipes.settings.local`. Expected: FAIL.
- [ ] **Step 3: Implement** the sender and template, and wire the view's `else:` branch.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(notification): digest email to item contacts when an admin adds items to a catalog`.

---

### Task 6: Approval email to contacts (email 4)

**Files:**
- Modify: `helpers/approval/public_approval.py`, `pipes/catalog/views/CatalogItemActionView.py` (capture `was_public = item.approved_public` before `_apply`; pass `notify_contacts=result.approved_public and not was_public`)
- Test: `tests/approval/test_public_approval.py`, `pipes/catalog/tests/test_catalog_item_action_view.py`

**Interfaces:**
- Produces: `send_public_approval_email(request, item, *, notify_contacts: bool = False) -> bool` (the return value is that of the existing To/Cc message). With `notify_contacts`, each address of `item_contacts(item.live_metadata)` that is not the acting user, the To address or a Cc address receives its own copy of the same HTML body; each copy is a separate `@fail_safe` send.

- [ ] **Step 1: Write failing tests**: `test_contacts_get_one_copy_each_when_flag_set`, `test_no_contact_copies_without_flag`, `test_contact_who_is_approver_or_cc_gets_no_extra_copy`, `test_contact_copy_failure_does_not_change_return_value`; view tests `test_first_approval_notifies_contacts`, `test_recuration_of_public_item_does_not_notify_contacts_but_still_emails_approver`, `test_auto_applied_pre_approval_at_curation_notifies_contacts`.
- [ ] **Step 2: Run** `... test pipes.notification.tests.approval pipes.catalog.tests.test_catalog_item_action_view --settings pipes.settings.local`. Expected: FAIL.
- [ ] **Step 3: Implement** the flag and the view change; do not alter the existing To/Cc logic.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(notification): email item contacts when an item newly becomes public`.

---

### Task 7: Documentation and final verification

**Files:**
- Modify: `CLAUDE.md` (notification tree), `docs/claude/02-project-structures.md` (`notification` entry and the catalog public-approval and notification paragraphs), ADR 0042 (§2 layout, §5 backend path), ADRs 0023, 0024, 0027 (module paths, template names, `**Updated:**`), ADR 0043 (Status Accepted), `README.md` if it names the backend path

- [ ] **Step 1: Update every path and name** to the event layout; state facts, no change-history wording.
- [ ] **Step 2: Verify** `grep -rn "helpers/\(sender\|recipients\|curation\|public_approval\|invitation\|eml_backend\)\.py\|notification/emails\|helpers\.eml_backend" CLAUDE.md README.md docs/ADRs docs/claude deployment`. Expected: no matches.
- [ ] **Step 3: Run** `... test pipes.notification pipes.access pipes.catalog --settings pipes.settings.local`. Expected: PASS.
- [ ] **Step 4: Commit** `docs(notification): document the event-grouped notification app`.

## Self-review

- Spec coverage: four emails (Tasks 4 to 6), contacts rule and validation (Task 3), common rules (Tasks 3 to 6), newly-public rule (Task 6), layout C (Task 2), ADR before code (Task 1), docs (Task 7). No schema change anywhere.
- Signatures are named identically across tasks (`item_contacts`, `unique_addresses`, `item_detail_url`, `fail_safe`, the four `send_*` functions).
- Proportion: tasks carry names, signatures and test lists, not bodies.
