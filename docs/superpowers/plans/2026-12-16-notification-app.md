# Notification App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Collect the email-sending helpers and email templates of `access` and `catalog` into a new `pipes.notification` app, with no change in any email's behavior.

**Architecture:** `pipes/notification/helpers/` holds one module per concern (recipients, curation reminder, public approval, invitation, shared fail-safe wrapper). Views stay in `catalog`/`access` and import from `notification.helpers`; `notification` imports models/helpers from `access`, `catalog`, `family` and nothing imports back at module level. Moves use `git mv` so history follows.

**Tech Stack:** Django, `django.core.mail` (`EmailMessage`, `send_mail`), Django test runner in docker compose.

**Spec:** `docs/superpowers/specs/2026-12-16-notification-app-design.md`

## Global Constraints

- `AccessInvitation` model, its table `pipes_access_invitations`, and `pipes/access/helpers/invitations.py` stay in `access`; no migrations anywhere (the new app has no models).
- Views, URL names and UI partials do not move; only imports in them change.
- Helper modules live in `pipes/notification/helpers/` (CLAUDE.md §8); email templates live in `pipes/notification/templates/notification/emails/`.
- Every sender stays "never raises, returns bool, logs the exception"; recipients, subject, body, BCC (`settings.PIPES_TEAM_EMAIL`, skipped when empty) and the invitation email's no-role-in-context rule are unchanged.
- Run tests only via `docker compose exec app python manage.py test <paths> --settings pipes.settings.local`; no other virtualenv.
- Docs updated in the same change: CLAUDE.md tree, `docs/claude/02-project-structures.md`, ADRs 0023, 0024, 0027 (`**Updated:**` line; current-state wording, no change-history language).

## Review Focus

- A curator (or CC recipient) with a blank email is skipped, and the acting user is not CC'd on the public-approval email: pinned by the moved approval tests (Task 3).
- A deactivated curator is never emailed: pinned by the moved recipients tests (Task 2).
- Empty `PIPES_TEAM_EMAIL` means no BCC and the reminder still sends: add a test (Task 2).
- A newline in the curation subject must not break the send (subject collapsed to one line): add a test (Task 2).
- A send failure inside any of the three senders returns `False` and never propagates to the view: `fail_safe` test (Task 1) plus the three moved failure tests.

---

### Task 1: App scaffold and `fail_safe` wrapper

**Files:**
- Create: `pipes/notification/__init__.py`, `pipes/notification/apps.py`, `pipes/notification/helpers/__init__.py`, `pipes/notification/helpers/sender.py`, `pipes/notification/tests/__init__.py`, `pipes/notification/tests/test_sender.py`
- Modify: `pipes/settings/base.py` (add `"pipes.notification"` to `INSTALLED_APPS`, alphabetical, after `"pipes.domain"`/`"pipes.family"` group as fits)

**Interfaces:**
- Produces: `fail_safe(describe: Callable[..., str]) -> Callable` in `pipes/notification/helpers/sender.py`. A decorator for a function returning `bool`: calls through; on any exception logs `logger.exception('Failed to send %s', describe(*args, **kwargs))` (if `describe` itself raises, log a generic message) and returns `False`. Never raises.

- [ ] **Step 1: Write failing tests** in `test_sender.py` (`SimpleTestCase`): `test_returns_wrapped_value` (wrapped fn returning `True` → `True`); `test_exception_returns_false` (fn raises `RuntimeError` → `False`, no raise); `test_logs_description` (`assertLogs` contains the string from `describe`); `test_describe_failure_still_returns_false` (describe raises → `False`).
- [ ] **Step 2: Run** `docker compose exec app python manage.py test pipes.notification --settings pipes.settings.local`. Expected: FAIL (module missing / app not installed).
- [ ] **Step 3: Create the app** (`AppConfig` named `pipes.notification`, `default_auto_field` as other apps do), register it in `INSTALLED_APPS`, implement `fail_safe` with `functools.wraps`.
- [ ] **Step 4: Run** the same command. Expected: PASS; also `manage.py check --settings pipes.settings.local` is clean.
- [ ] **Step 5: Commit** `feat(notification): add notification app with fail_safe sender wrapper`.

---

### Task 2: Recipients and curation reminder

**Files:**
- Create (via `git mv`): `pipes/catalog/helpers/notify.py` → split into `pipes/notification/helpers/recipients.py` and `pipes/notification/helpers/curation.py`
- Move templates: `pipes/catalog/templates/catalog-curation-notify-email-subject.txt` → `pipes/notification/templates/notification/emails/curation-reminder-subject.txt`; `...-body.txt` → `.../curation-reminder-body.txt`
- Move test: `pipes/catalog/tests/test_catalog_notify_curators.py` → `pipes/notification/tests/test_curation_reminder.py`
- Modify imports in: `pipes/catalog/views/CatalogGroupNotifyCuratorsPreviewView.py`, `CatalogGroupNotifyCuratorsSendView.py`, `CatalogUngroupedNotifyCuratorsPreviewView.py`, `CatalogUngroupedNotifyCuratorsSendView.py`, `pipes/catalog/helpers/utils.py` (if it references notify; it appeared in the grep), `pipes/catalog/views/CatalogDetailView.py` (same)

**Interfaces:**
- Produces in `recipients.py`: `NotifyItem`, `CuratorNotification` (dataclasses, unchanged), `curators_for_resource(resource)` (public rename of `_curators_for_resource`), `resolve_curator_notifications(catalog, *, scope=None)`, `section_qualifying_count(catalog, scope) -> int`, `section_count(notifications) -> int`, with the private `_qualifying_items` staying in this module.
- Produces in `curation.py`: `send_notification_email(request, catalog, notification) -> bool`, built with `@fail_safe` from Task 1; item/status/sender-name/section-context helpers (`_item_display_name`, `_status_text`, `_sender_name`, `_build_sections_context`) live here.
- Consumes: `fail_safe` (Task 1).

- [ ] **Step 1: Move and re-point the existing tests** (`git mv`), changing imports to `pipes.notification.helpers.recipients` / `.curation` and the patch target to `pipes.notification.helpers.curation.EmailMessage.send`. Add two tests to `test_curation_reminder.py`: `test_no_bcc_when_team_email_empty` (`override_settings(PIPES_TEAM_EMAIL='')` → `mail.outbox[0].bcc == []`, send returns `True`) and `test_subject_is_one_line` (a catalog name containing `\n` → subject has no newline, send returns `True`).
- [ ] **Step 2: Run** `... test pipes.notification --settings pipes.settings.local`. Expected: FAIL (ImportError on the new modules).
- [ ] **Step 3: Split `notify.py`** with `git mv` then edit: resolution code (lines ~30–157 and the two count functions) to `recipients.py`; email-building and `send_notification_email` to `curation.py`. Rename `_curators_for_resource` → `curators_for_resource`. Replace the try/except block with `@fail_safe(lambda request, catalog, notification: f'curation notification email (user={notification.user_id}, catalog={catalog.pk})')`. Template names become `notification/emails/curation-reminder-subject.txt` and `...-body.txt`. Keep the subject one-line collapse and the BCC rule exactly.
- [ ] **Step 4: Update the four views' imports** (and the two stale comments `helpers/notify.py:send_notification_email` in the Preview views to name `notification/helpers/curation.py`). Remove nothing else from the views.
- [ ] **Step 5: Run** `... test pipes.notification pipes.catalog --settings pipes.settings.local`. Expected: PASS (the catalog suite includes the Manage-page notify view tests).
- [ ] **Step 6: Commit** `refactor(notification): move curator recipients and curation reminder email`.

---

### Task 3: Public approval email

**Files:**
- Create (via `git mv`): `pipes/catalog/helpers/public_approval_email.py` → `pipes/notification/helpers/public_approval.py`
- Move template: `pipes/catalog/templates/catalog-item-public-approval-email.html` → `pipes/notification/templates/notification/emails/public-approval.html`
- Move test: `pipes/catalog/tests/test_catalog_item_public_approval_email.py` → `pipes/notification/tests/test_public_approval.py`
- Modify: `pipes/catalog/views/CatalogItemActionView.py` (import at line ~19), `pipes/catalog/tests/test_catalog_item_action_view.py` (patch target at line ~464)

**Interfaces:**
- Consumes: `curators_for_resource` (Task 2), `fail_safe` (Task 1).
- Produces: `send_public_approval_email(request, item) -> bool` in `pipes/notification/helpers/public_approval.py` (name and behavior unchanged, including the skip-and-`False` when the acting user has no email).

- [ ] **Step 1: Move the test** and re-point its import and its patch target to `pipes.notification.helpers.public_approval.EmailMessage.send`; update the patch string in `test_catalog_item_action_view.py` the same way.
- [ ] **Step 2: Run** `... test pipes.notification.tests.test_public_approval --settings pipes.settings.local`. Expected: FAIL (ImportError).
- [ ] **Step 3: `git mv` the module and template**, import `curators_for_resource` from `recipients`, point `render_to_string` at `notification/emails/public-approval.html`, apply `@fail_safe(lambda request, item: f'public-approval email (item={item.pk})')` while keeping the early "user has no email" skip (log a warning, return `False`) outside the failure path.
- [ ] **Step 4: Update the `CatalogItemActionView` import.**
- [ ] **Step 5: Run** `... test pipes.notification pipes.catalog --settings pipes.settings.local`. Expected: PASS.
- [ ] **Step 6: Commit** `refactor(notification): move public approval email`.

---

### Task 4: Invitation email and `mark_invitation_sent` rename

**Files:**
- Create (via `git mv`): `pipes/access/helpers/notify.py` → `pipes/notification/helpers/invitation.py`
- Move templates: `pipes/access/templates/access-invitation-email-subject.txt` → `pipes/notification/templates/notification/emails/invitation-subject.txt`; `access-invitation-email-body.txt` → `.../invitation-body.txt`
- Modify: `pipes/access/helpers/invitations.py` (rename `send_invitation` → `mark_invitation_sent`; docstring keeps "Does not send email"), `pipes/access/tests/test_invitation_helpers.py` (rename uses; email tests move to `pipes/notification/tests/test_invitation_email.py`, patch target `pipes.notification.helpers.invitation.send_mail`), views importing either name: `pipes/access/views/AccessGroupDetailView.py`, `pipes/access/views/AccessInvitationListView.py`, `pipes/catalog/views/CatalogCollaboratorInvitationView.py`, `CatalogGroupCollaboratorInvitationView.py`, `CatalogUngroupedCollaboratorInvitationView.py`; check `pipes/access/tests/test_invitation_views.py` and `pipes/access/templates` for the old names.

**Interfaces:**
- Consumes: `fail_safe` (Task 1).
- Produces: `send_invitation_email(request, invitation) -> bool` in `pipes/notification/helpers/invitation.py` (unchanged behavior, context never contains the role); `mark_invitation_sent(invitation) -> str | None` in `pipes/access/helpers/invitations.py` (same semantics as the old `send_invitation`).

- [ ] **Step 1: Update tests first**: rename calls to `mark_invitation_sent`, move the two email tests (success, and failure with `send_mail` patched to raise) to the new test module with new import paths, and add `test_context_has_no_role` (rendered body for an invitation with a role does not contain the role name).
- [ ] **Step 2: Run** `... test pipes.access pipes.notification --settings pipes.settings.local`. Expected: FAIL (ImportError / NameError).
- [ ] **Step 3: Rename the function** and `git mv` the sender and templates; apply `@fail_safe(lambda request, invitation: f'invitation email (invitation={invitation.pk}, email={invitation.email})')`; template names become `notification/emails/invitation-subject.txt` and `invitation-body.txt`.
- [ ] **Step 4: Update the five views' imports and call sites.** Then `grep -rn "send_invitation\b\|access.helpers.notify\|access-invitation-email" pipes docs CLAUDE.md` must return nothing outside historical ADR prose you are rewriting in Task 5.
- [ ] **Step 5: Run** `... test pipes.access pipes.accounts pipes.catalog pipes.notification --settings pipes.settings.local`. Expected: PASS (`accounts` exercises `apply_invitations_for_user`).
- [ ] **Step 6: Commit** `refactor(notification): move invitation email, rename send_invitation to mark_invitation_sent`.

---

### Task 5: Documentation

**Files:**
- Modify: `CLAUDE.md` (project-structure tree: add `notification/` entry with `helpers/`, `templates/notification/emails/`, `tests/`; remove `notify.py, public_approval_email.py` from the catalog helpers line; remove `access/helpers` notify mention if present), `docs/claude/02-project-structures.md` (catalog public-approval and curator-notification paragraphs, access invitations paragraph, and a new `notification` key-domain-app entry), `docs/ADRs/0023-public-approval-status.md`, `0024-catalog-curator-email-notification.md`, `0027-access-invitation.md`, `docs/claude/04-adrs-table.md` (add the ADR 0042 row, `docs/ADRs/0042-notification-app.md`, already written; update any topic line that mentions old paths), and `CLAUDE.md` §4 includes that table via the file above.

- [ ] **Step 1: Update every path/name** in those files to the new modules (`pipes/notification/helpers/{recipients,curation,public_approval,invitation,sender}.py`, `curators_for_resource`, `mark_invitation_sent`), state facts in present tense, and set each touched ADR's `**Updated:**` date to 2026-12-16.
- [ ] **Step 2: Verify** with `grep -rn "catalog/helpers/notify\|public_approval_email\|access/helpers/notify\|_curators_for_resource\|send_invitation\b" CLAUDE.md docs/ADRs docs/claude`. Expected: no matches.
- [ ] **Step 3: Run the full affected suite** `... test pipes.notification pipes.access pipes.accounts pipes.catalog --settings pipes.settings.local`. Expected: PASS.
- [ ] **Step 4: Commit** `docs(notification): document the notification app`.

---

### Task 6 (not in the approved spec; confirm before doing): activation email

`pipes/accounts/views/internal/RegisterView.py` builds and sends the account-activation email inline (`activation-email-subject.txt`/`-body.txt`, `send_mail`). If wanted, move that block into `pipes/notification/helpers/account.py` as `send_activation_email(request, user) -> bool`, move the two templates, and add a test. Password reset uses Django's own `PasswordResetView` template settings and stays. Skip this task unless the user approves it.

## Self-review

- Spec coverage: app + registration (T1), recipients/curation/approval/invitation moves (T2–T4), `sender.py` (T1, used T2–T4), `mark_invitation_sent` rename (T4), template moves (T2–T4), docs/ADRs (T5), dependency direction (Global Constraints; T4 Step 5 runs `accounts`).
- Signature consistency: `fail_safe`, `curators_for_resource`, `send_notification_email`, `send_public_approval_email`, `send_invitation_email`, `mark_invitation_sent` are named identically wherever used.
