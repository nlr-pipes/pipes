# Notification preview and recipient control Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every email-sending button gets a two-step modal (form, then a server-built email preview with recipient checkboxes), controlled by `PIPES_NOTIFICATION_CONTROLLED`, so dev and stage never email people unintentionally.

**Architecture:** Each sender is split into a pure `build_*` function returning `EmailPlan`s and one shared `send_plans(plans, selection)` that applies the mode and the posted selection. A preview endpoint (a `preview=1` POST on the action URL) renders the step-2 fragment from the same plans, never writing. Confirm posts the real action with the ticked addresses; the server rebuilds the plans and enforces the rules.

**Tech Stack:** Django, Bootstrap 5 modal, Alpine.js, HTMX, `django.core.mail`.

**Spec:** `docs/superpowers/specs/2026-12-21-notification-preview-and-recipients-design.md` (calls in its §6a)

## Global Constraints

- Settings: `PIPES_ENVIRONMENT` (`local|dev|stage|prod`), `PIPES_NOTIFICATION_CONTROLLED` (`true|false`, case-insensitive, unset or unreadable = `true`), read in `pipes/settings/base.py`.
- `false` mode: server ignores the posted selection and uses the full plan; every box is ticked and disabled. `true` mode: only posted addresses that are in the rebuilt plan are used; others are dropped silently.
- Test settings run `PIPES_NOTIFICATION_CONTROLLED=False` (existing tests assume everyone is emailed); new tests use `override_settings(PIPES_NOTIFICATION_CONTROLLED=True)`.
- No Bcc. Recipients are matched by lower-case address. Failed sends are logged, never block the action (`fail_safe`). No addresses the plan did not offer.
- Preview endpoints check the same permission as the action and never write.
- Helper modules go in `pipes/notification/helpers/`; confirmations are centered Bootstrap modals; square corners; no `confirm()`.
- Run tests: `docker compose exec app python manage.py test <labels> --settings pipes.settings.local`. ADR 0044 is written before code; update ADRs 0023, 0024, 0027, 0042, 0043, CLAUDE.md and `docs/claude/02-project-structures.md`, `04-adrs-table.md` as each task lands. Do not write the production host or CNAME in docs.
- Commits end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

- A hand-built POST in `true` mode with an address not in the plan: that address is never emailed.
- A POST in `false` mode with an empty or partial selection: the full plan is sent.
- Preview shows exactly the subject, To and Cc that the confirm sends (same plan).
- `true` mode with every box unticked: the action still succeeds (items added, item published, invitation created) and no email is sent.
- Preview requests by a user without the action's permission get 403 and write nothing (no `CatalogItem`, no approval, no invitation token).

---

### Task 1: ADR 0044, settings and the shared plan module

**Files:**
- Create: `docs/ADRs/0044-notification-preview-and-recipient-control.md`
- Modify: `pipes/settings/base.py`, `docs/claude/04-adrs-table.md`, `CLAUDE.md` (notification tree entry), `docs/claude/02-project-structures.md` (notification entry), `deployment/secrets.md` (env var reference)
- Create: `pipes/notification/helpers/plan.py`, `pipes/notification/templates/notification/preview/_preview.html`, `pipes/notification/templatetags/preview_tags.py` only if needed
- Test: `pipes/notification/tests/test_plan.py`, `pipes/notification/tests/test_settings.py`

**Interfaces:**
- Produces in `plan.py`:
  - `@dataclass class RecipientGroup: key: str; label: str; addresses: list[str]; fixed: bool = False; default_ticked: bool = False` (`fixed` = always sent, shown ticked and disabled in both modes).
  - `@dataclass class EmailPlan: key: str; subject: str; body: str; html: bool; to: list[RecipientGroup]; cc: list[RecipientGroup]; preview_body: bool = True; per_recipient: bool = False` (`per_recipient`: one message per To address, as Add Items and the reminder do).
  - `def controlled() -> bool` (reads `settings.PIPES_NOTIFICATION_CONTROLLED`).
  - `def parse_selection(post) -> set[str]` (lower-cased values of `post.getlist('recipients')`).
  - `def resolve(plan, selection) -> tuple[list[str], list[str]]` returning the final (to, cc) addresses: `fixed` groups always; in `false` mode every group; in `true` mode a non-fixed group's address only if in `selection`. Addresses deduplicated case-insensitively, To winning over Cc.
  - `def send_plans(plans, selection) -> list[str]` sends each plan with `EmailMessage` (`content_subtype='html'` if `plan.html`; one message per To address when `per_recipient`, Cc on each), skipping a plan with an empty To (a Cc-only result is promoted to To, as today), `fail_safe` per message, returns the lower-cased addresses actually emailed.
  - `def ticked(group) -> bool` (template helper: `fixed` or `not controlled()` or `default_ticked`).
- Produces: partial `notification/preview/_preview.html`, context `{plans, environment, controlled}`: renders Subject, To and Cc rows with checkboxes named `recipients` (value = address; `disabled` when `fixed` or not controlled; `checked` per `ticked`), the body in an `<iframe srcdoc>` for `html` plans or a `<pre>` for text, `preview_body=False` plans only list recipients, and a label showing `PIPES_ENVIRONMENT`. A disabled checkbox is not posted, which is why the server re-adds `fixed` groups itself.

- [ ] **Step 1: Write the ADR** (`0044`, status Accepted, 2026-12-21): the settings table, the two-step modal, the server rules, per-button table, calls from spec §6a. Add the row to `04-adrs-table.md`, and the two variables to `deployment/secrets.md` (prod `false`, dev/stage `true`).
- [ ] **Step 2: Write failing tests**
  - `test_settings.py`: `controlled()` is True for `PIPES_NOTIFICATION_CONTROLLED` of `True`, `'true'` and unset; False for `False`. Parse function in `base.py` is `_env_bool_default_true(name)`; test it with `'FALSE'`, `'false'`, `'0'`, `'garbage'` (garbage and unset give True).
  - `test_plan.py`: `resolve` in false mode ignores an empty selection and returns all addresses; in true mode returns only fixed groups plus selected, ignores a selected address not in the plan, matches case-insensitively, drops a Cc address already in To. `send_plans` with a locmem outbox: html subtype, `per_recipient` makes one message per To with the Cc on each, Cc-only promoted to To, empty plan sends nothing, returns the emailed addresses, a backend exception returns `[]` without raising. Template test: the rendered preview has `disabled` on every `recipients` input in false mode, none disabled-but-unfixed in true mode, an unticked box for a `default_ticked=False` group, and the environment label.
- [ ] **Step 3: Run to verify failure**: `pipes.notification.tests.test_plan pipes.notification.tests.test_settings`. Expected: ImportError / FAIL.
- [ ] **Step 4: Implement** `settings` (`PIPES_ENVIRONMENT = os.environ.get('PIPES_ENVIRONMENT', 'local')`, `PIPES_NOTIFICATION_CONTROLLED`), `plan.py`, the preview partial. Set `PIPES_NOTIFICATION_CONTROLLED = False` in the test branch of `pipes/settings/local.py` (the `"test" in sys.argv` block). Expose `controlled` and `environment` through the plan helper, not a context processor.
- [ ] **Step 5: Run to verify pass**, then `pipes.notification`. Expected: OK.
- [ ] **Step 6: Update CLAUDE.md and `02-project-structures.md`** (`plan.py`, preview partial, the two settings), commit `feat(notification): email plans, recipient selection and the notification settings`.

### Task 2: Publish to Catalog preview (pilot)

**Files:**
- Modify: `pipes/notification/helpers/intake/submitted.py`, `pipes/notification/helpers/intake/curation_requested.py` (split into `build_submitted_plan(request, item) -> EmailPlan | None` and `build_curation_requested_plan(request, item) -> EmailPlan | None`; keep the rendering code; remove the old `send_*` functions and their `_send`)
- Modify: `pipes/catalog/views/CatalogMasterSubmitToCatalogView.py`, `pipes/catalog/templates/catalog-master-detail.html`
- Create: `pipes/catalog/templates/partials/notification-preview-modal-step.html` only if the shared partial from Task 1 needs a catalog wrapper; `pipes/catalog/static/js/email-preview.js` (shared step-2 behaviour: the Back and Confirm buttons, below)
- Test: update `pipes/notification/tests/intake/test_submitted.py`, `test_curation_requested.py`; `pipes/catalog/tests/test_catalog_submit_notifications.py`, `test_catalog_master_submit_view.py`

**Interfaces:**
- Consumes: Task 1's `EmailPlan`, `RecipientGroup`, `send_plans`, `parse_selection`, `_preview.html`.
- Produces:
  - Plan groups: submission plan `to=[RecipientGroup('submitter', 'You', [submitter], fixed=True)]` (when the submitter has no email: To is the contacts group, not fixed, ticked in no mode); `cc=[RecipientGroup('contacts', 'Item contacts', contacts)]`. Curation plan `to=[RecipientGroup('curator:<lower-email>', '<name>', [email]) per curator]`, `preview_body=False`.
  - The view handles `POST ... preview=1`: performs the same permission, catalog, group and disclaimer checks as the action, then returns the rendered `_preview.html` (HTTP 200, no `add_to_catalog`). An invalid form returns the same redirect-with-message behaviour as today.
  - The real POST: builds both plans after `add_to_catalog`, calls `send_plans([submitted, curation], parse_selection(request.POST))`, and the success message appends "Emailed: a, b." or "No email was sent." from the returned addresses.
  - `email-preview.js`: for a form with `data-email-preview`, step-1 submit is intercepted, the form is posted by `fetch` with `preview=1` and the CSRF token taken from `[name=csrfmiddlewaretoken]` in the form, the fragment replaces `.email-preview-step`, Back restores step 1 with its values (both steps live in the same `<form>`, step 1 hidden not removed), Confirm submits the form natively with the ticked `recipients` boxes (and without `preview`).

- [ ] **Step 1: Write failing tests**
  - Builder tests: submission plan has the submitter fixed in To and contacts as an unticked Cc group; no submitter email promotes contacts to To; curation plan lists curators with the submitter excluded and an ungrouped item uses ungrouped-scope curators; returns `None` when there is nobody.
  - View tests: preview POST returns 200, contains the subject, the submitter, each contact and curator address, the environment label, creates no `CatalogItem` and sends no mail; preview by a user who may not edit the master gets 403 and creates nothing; invalid group in preview returns 404 like the action.
  - Mode tests with `override_settings`: false mode and a POST with no `recipients` sends the confirmation (submitter + Cc contacts) and the curation request to all curators (the current behaviour, kept); true mode with no `recipients` sends only the confirmation To the submitter, no Cc, no curation request; true mode with `recipients` of one curator and one contact sends the Cc and the request to that one curator only; true mode with a posted address not in the plan sends nothing to it; success message lists the emailed addresses; a CSRF-enforcing client can post the preview (`Client(enforce_csrf_checks=True)`).
- [ ] **Step 2: Run to verify failure.** Expected: ImportError / FAIL.
- [ ] **Step 3: Split the two senders into builders** and update their tests to assert on plans; the rendered subject and body must be byte-identical to today's (reuse the existing assertions).
- [ ] **Step 4: Implement the view** (`preview` branch before `add_to_catalog`, plans built from a transient item is not possible, so the preview builds plans from the item context the real action would create: add `build_*_plan` an optional `preview_item` argument is NOT used; instead construct an unsaved `CatalogItem(catalog=..., entity=..., group=..., pending_metadata=entity current metadata, pre_approved_public=..., created_by=request.user)` and build plans from it. The item link in the body is shown as `(link appears once the item exists)` when the item has no pk; render this through the template context flag `item_url=None`).
- [ ] **Step 5: Implement the modal**: a second `.email-preview-step` container in `submit-to-catalog-modal`, button text "Review email" on step 1 (disabled rule unchanged) and "Submit for Publication to Catalog" on Confirm, `email-preview.js` included once in `base.html`'s catalog pages block or the master template.
- [ ] **Step 6: Run to verify pass**: the intake notification tests, `pipes.catalog.tests.test_catalog_master_submit_view pipes.catalog.tests.test_catalog_submit_notifications pipes.catalog.tests.test_catalog_pre_approval_curation`. Expected: OK.
- [ ] **Step 7: Update docs** (ADRs 0039, 0043, 0044, CLAUDE.md, `02-project-structures.md`) and commit `feat(notification): preview and choose recipients when publishing to a catalog`.

### Task 3: Add selected items

**Files:**
- Modify: `pipes/notification/helpers/intake/added_by_admin.py` (`build_added_by_admin_plans(request, catalog, items) -> list[EmailPlan]`, one plan per contact with `per_recipient=False`, To group key `contact:<email>` label with item count, Cc `RecipientGroup('admin', 'You', [admin], fixed=True)`; remove `send_added_by_admin_emails`)
- Modify: `pipes/catalog/views/CatalogItemAddView.py`, `pipes/catalog/templates/catalog-detail.html` (offcanvas: rename button to "Add selected items", remove "Add without notifying" and the `notify` input, add the step-2 container with a "Preview as" `<select>` switching which plan is shown; all plans are rendered in the fragment, Alpine shows the chosen one)
- Test: `pipes/notification/tests/intake/test_added_by_admin.py`, `pipes/catalog/tests/test_catalog_item_add_notifications.py`, `test_catalog_item_add_remove_views.py`

**Interfaces:**
- Consumes: Task 1 plan API and `email-preview.js`; Task 2's `preview=1` convention.
- Produces: `preview=1` on `catalog_item_add` returns the fragment built from the masters picked (no `CatalogItem` created; same Admin permission and same refusals for a retired or invisible master). The real POST adds items first, builds the plans from the added items, `send_plans(plans, selection)`. With no contacts at all, preview says "These items have no contacts. They will be added without email." and Confirm just adds.

- [ ] **Step 1: Write failing tests**: plan per contact with item count and admin fixed in Cc; the admin's own address excluded from To; preview returns every contact's digest and adds nothing; non-admin preview 403; false mode sends all digests (existing tests pass with no `notify` key); true mode with no selection adds items and sends nothing; true mode selecting one contact sends only that digest with the admin Cc'd; `notify=0` is ignored (no such control remains, a posted `notify=0` in false mode still sends).
- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement builder, view and panel changes.**
- [ ] **Step 4: Run to verify pass**: `pipes.notification.tests.intake pipes.catalog.tests.test_catalog_item_add_notifications pipes.catalog.tests.test_catalog_item_add_remove_views`.
- [ ] **Step 5: Update docs** (ADRs 0043, 0044, CLAUDE.md, `02-project-structures.md` Add Items description: no "Add without notifying") and commit `feat(notification): choose which contacts an Add Items digest goes to`.

### Task 4: Approve for Public Release and Publish Curated Version

**Files:**
- Modify: `pipes/notification/helpers/approval/public_approval.py` (`build_public_approval_plan(request, item, *, notify_contacts) -> EmailPlan | None`: To `approver` group (the clicker, `default_ticked=True`) and one group per other curator; Cc `submitter` and `contacts` groups only when `notify_contacts`; remove `send_public_approval_email`)
- Modify: `pipes/catalog/helpers/lifecycle.py` (add `will_be_public(item, *, agree, version_name=None) -> bool`, pure, used by `curate` and by the preview), `pipes/catalog/views/CatalogItemActionView.py`, templates `partials/curation-public-approval.html`, `partials/catalog-item-live-actions.html` (`#approve-public-modal`), `partials/catalog-item-pending-block.html`, `partials/curation-stepper.html`
- Test: `pipes/notification/tests/approval/test_public_approval.py`, `pipes/catalog/tests/test_catalog_item_public_approval.py`, `test_catalog_pre_approval_curation.py`, new `test_lifecycle_will_be_public.py`

**Interfaces:**
- Consumes: Task 1 and Task 2 APIs. `item` for the plan is the saved item for the real action; for the preview, an in-memory copy of the row with `approved_public=True` (live copy for approve; pending metadata promoted for curate, no save).
- Produces: `action=approve_public` and `action=curate` accept `preview=1`: same `user_can_curate_item` check, same disclaimer and verification rules, validation errors come back as today, then the fragment (for `curate`, only when `will_be_public` is true; otherwise the response is `204` and the page then posts the real action directly). The real action calls `send_plans([plan], parse_selection(POST))` where it called `send_public_approval_email`, with `notify_contacts=result.approved_public and not was_public`. `will_be_public` returns true for: an already-public item whose same POST re-agrees to both boxes, or a pre-approval whose fingerprint is unchanged (reuse `pre_approval_unchanged`).

- [ ] **Step 1: Write failing tests**: `will_be_public` truth table (re-agree true; public without re-agree false; pre-approved unchanged true; pre-approved changed fingerprint false; private item false) and parity (`curate` ends public exactly when it says true); plan has approver ticked by default, other curators unticked, contacts and submitter only when newly public, a curator without email excluded; approve preview returns the email with the item's live metadata and writes nothing (`approved_public` still false); preview refused without both checkboxes; non-curator 403; false mode sends one message to approver and curators with the Cc (current behaviour); true mode with no selection approves and sends nothing; true mode with the approver ticked sends only to them; curate preview returns 204 for a private result and the fragment for a public one.
- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement.** The existing `#approve-public-modal` becomes the two-step modal (step 2 replaces the "this becomes public" confirm body and keeps its consequences text above the preview); the Publish Curated Version button's script posts `preview=1`, opens step 2 on 200 and submits directly on 204.
- [ ] **Step 4: Run to verify pass**: `pipes.notification.tests.approval pipes.catalog.tests.test_catalog_item_public_approval pipes.catalog.tests.test_catalog_pre_approval_curation pipes.catalog.tests.test_lifecycle_will_be_public`, then `pipes.catalog` in full.
- [ ] **Step 5: Update docs** (ADRs 0023, 0029, 0039, 0044, CLAUDE.md, `02-project-structures.md`) and commit `feat(notification): preview and choose recipients for public approval and publish`.

### Task 5: Curation reminder

**Files:**
- Modify: `pipes/notification/helpers/curation/reminder.py` (`build_reminder_plans(request, catalog, notifications) -> list[EmailPlan]`, one plan per curator, To group `curator:<email>`; remove `send_notification_email`), `pipes/catalog/views/CatalogGroupNotifyCuratorsPreviewView.py`, `CatalogGroupNotifyCuratorsSendView.py`, `CatalogUngroupedNotifyCuratorsPreviewView.py`, `CatalogUngroupedNotifyCuratorsSendView.py`, the reminder modal in `catalog-detail.html`
- Test: `pipes/notification/tests/curation/test_reminder.py`, the existing catalog tests for those views

**Interfaces:**
- Consumes: Task 1 plan API; `resolve_curator_notifications` unchanged.
- Produces: the existing Preview views return the `_preview.html` fragment (every curator's full body, "Preview as" dropdown) plus today's "items waiting but no member holds the Curator role" message when `section_items` > 0 and no curator; the Send views take `recipients`, call `send_plans`, and report who was emailed. Same admin-only permission.

- [ ] **Step 1: Write failing tests**: plans one per curator with their items in the body; preview HTML contains the item names and a curator's address; the no-curator message is kept; false mode sends to every curator; true mode with none ticked sends nothing and says so; non-admin 403 on both views.
- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement** builder, the four views and the modal (Alpine "Preview as" dropdown, boxes, Send button text "Send selected").
- [ ] **Step 4: Run to verify pass**: `pipes.notification.tests.curation` and the catalog notify-view tests (`pipes.catalog.tests -k` is unavailable; run `pipes.catalog` in full).
- [ ] **Step 5: Update docs** (ADRs 0024, 0044, CLAUDE.md, `02-project-structures.md`) and commit `feat(notification): preview the curation reminder and choose its curators`.

### Task 6: Invitations (all entry points)

**Files:**
- Modify: `pipes/notification/helpers/invitation/access_invitation.py` (`build_invitation_plan(request, invitation) -> EmailPlan`, To `invitee` group, `default_ticked=True`; keep `send_invitation_email(request, invitation, selection)` as a thin wrapper over `send_plans` returning bool), the five views (`CatalogCollaboratorInvitationView`, `CatalogGroupCollaboratorInvitationView`, `CatalogUngroupedCollaboratorInvitationView`, `access/views/AccessGroupDetailView.py`, `access/views/AccessInvitationListView.py`), their invite forms/templates (shared `partials/group-membership-panel.html` and the superuser list)
- Test: `pipes/notification/tests/invitation/test_access_invitation.py`, the five views' existing tests

**Interfaces:**
- Consumes: Task 1 plan API; `mark_invitation_sent(invitation)` (makes token, 14-day expiry, sends nothing).
- Produces: `preview=1` on each invite POST runs the same permission and validation (address, role, duplicate rules) and returns the fragment for the invitation as it would be created, with the link shown as `<invite link is created on confirm>` (no token exists yet; no row written). The real POST creates the invitation and calls `mark_invitation_sent`; if the invitee address is in the selection (always in false mode) it sends the email; otherwise it adds a success message containing the invite link (`account_invite_landing` absolute URL) and "No email was sent."

- [ ] **Step 1: Write failing tests**: plan has the invitee ticked by default and the role is never in the body; preview creates no `AccessInvitation` and returns the subject and invitee address, 403 for a user without the entry point's permission (one test per entry point); false mode sends the email (existing tests keep passing); true mode with the invitee ticked sends; true mode unticked creates the invitation, sends nothing, and the message contains the link with the stored token; a posted address other than the invitee is ignored.
- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement** the builder, a shared view helper `pipes/access/helpers/invitations.py:deliver_invitation(request, invitation) -> str | None` (calls `mark_invitation_sent`, selection logic, returns the message to show) used by all five views, and the preview branch and modal step in each form.
- [ ] **Step 4: Run to verify pass**: `pipes.notification pipes.access pipes.catalog`. Expected: all OK except the known independent `pipes.accounts` Cognito failures (not run here).
- [ ] **Step 5: Update docs** (ADRs 0027, 0042, 0044, CLAUDE.md, `02-project-structures.md`) and commit `feat(notification): preview and choose recipients for access invitations`.

### Task 7: Whole-branch gate

- [ ] **Step 1:** Run `docker compose exec app python manage.py test pipes.notification pipes.access pipes.catalog --settings pipes.settings.local`. Expected: OK.
- [ ] **Step 2:** Grep that no caller of the removed `send_submitted_emails`, `send_curation_requested_emails`, `send_added_by_admin_emails`, `send_public_approval_email`, `send_notification_email` remains and that "Add without notifying" appears nowhere in code or docs.
- [ ] **Step 3:** Manual check in the local app with `PIPES_NOTIFICATION_CONTROLLED=true` then `false`: each of the six buttons shows step 2, boxes behave per mode, `local-emails/` holds only what was ticked.
