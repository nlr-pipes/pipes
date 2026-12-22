# Access Invitation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let an admin invite someone who has no PIPES account yet — by email, to a specific `AccessGroup` with a role, or (superuser only) with no group at all — and have that invitation resolve automatically into real group membership once the invitee registers, on either auth backend.

**Architecture:** A new `AccessInvitation` model (`pipes/access/models.py`) is fully independent of `User` until acceptance — no account is pre-created. Two new UI entry points (a group's Collaborators panel, and a superuser-only global list page) create/send/resend/revoke/edit invitations through a shared helper module. Acceptance is resolved by one shared function, called from the three places a `User` can become active across both backends. A fourth, narrow addition handles the one edge case where an invited email already matches an inactive, never-activated `User`.

**Tech Stack:** Django (views/forms/templates), existing HTMX + Alpine.js patterns from `pipes/access`, Django's `send_mail`/`EmailMessage` (console backend locally, SES in production per ADR 0002).

**Spec:** `docs/superpowers/specs/2026-11-10-access-invitation-design.md` (and `docs/ADRs/0027-access-invitation.md`) — the plan argues from these; executors should read both before starting.

## Global Constraints

- No Django `User` row is ever pre-created at invite time (spec §3, §8).
- `AccessInvitation.email` is always stored lowercased; every lookup against it (dedupe, active-user-exists check, acceptance matching) is case-insensitive (spec §4, §12/review-fix).
- Creating an invitation for an email matching an **active** `User` must fail with an error directing the admin to the existing picker (spec §5a).
- Creating an invitation for an email matching an **inactive** `User` is allowed (spec §3).
- A second invite to the same `(email, group)` while the first is `pending`/`sent` updates that row in place (role + name/org hints change; token/`sent_at`/`expires_at` untouched) rather than creating a duplicate (spec §4).
- Invitation emails never state the role (spec §2, §6).
- Sending is a separate, explicit action from creation — never automatic (spec §6).
- Invitations expire exactly 14 days after being sent/resent; expiry is computed lazily from `expires_at`, no scheduled task (spec §6).
- Role (and, from the global list, group) is editable on `pending`/`sent` invitations only (spec §6).
- Accepting one invitation applies **every** non-expired, non-revoked, unaccepted invitation for that email, not just one (spec §8).
- Bare (`group=None`) invitations may only be created from the superuser-only global list view (spec §5b, §9).
- `RegistrationForm.clean_email` is not modified (spec §3, §7a, ADR 0027 Alternatives).
- Email sending is non-blocking: a send failure is logged and never raises out of the calling view (spec §7, matching `pipes/catalog/helpers/public_approval_email.py`'s pattern).

## Review Focus

- **Inviting an email that collides case-only with an existing invitation or active user** (e.g. `Foo@x.com` invited after `foo@x.com` already has an account) — a careless implementation using `email__exact` instead of normalized-lowercase-on-write would let this slip through and create a duplicate or bypass the active-user rejection.
- **Editing a `pending`/`sent` invitation's role to remove its group, or vice versa, after it's already been invited without one** — the spec treats group+role editability as a pair (§6); an implementation that only lets role change (not group, from the global list) silently violates "can be upgraded to a group invite here, and vice versa by clearing the group" (design §5b).
- **Two different admins invite the same email to two different groups before either is accepted, then the invitee registers once** — a naive acceptance hook that only resolves the *one* invitation whose token was clicked (rather than every matching-email invitation) would under-apply access, contradicting spec §8's explicit "apply all of them."
- **An invitation that expired is accepted anyway because registration happened to complete after `expires_at` passed but the stored `status` field was never lazily flipped** — `apply_invitations_for_user` must compute effective expiry itself, not trust a possibly-stale `status` column, or an expired invite could wrongly grant access (design §8: "left as expired, not silently accepted").
- **Reusing the same (email, group) accept path for a group the invitee was manually added to in the interim** (an admin adds them directly while the invite is still pending, then they later register) — `GroupMembership` creation at acceptance must be `get_or_create`, not a blind `create`, or this raises `IntegrityError` on the `unique_together=('user','group')` constraint.

---

## File Structure

- **Modify** `pipes/access/models.py` — add `AccessInvitation`.
- **Create** `pipes/access/migrations/0003_accessinvitation.py`.
- **Create** `pipes/access/helpers/__init__.py`, `pipes/access/helpers/invitations.py` — `create_or_update_invitation`, `effective_status`, `send_invitation`, `revoke_invitation`, `update_invitation`, `apply_invitations_for_user`.
- **Create** `pipes/access/helpers/notify.py` — `send_invitation_email`.
- **Modify** `pipes/access/views/AccessGroupDetailView.py` — add invitation create/send/revoke/edit POST handlers + include invitations in `_base_ctx`.
- **Create** `pipes/access/views/AccessInvitationListView.py` — superuser-only global list + create/send/revoke/edit.
- **Modify** `pipes/access/urls.py` — new routes for group-scoped invitation actions and the global list.
- **Create** `pipes/access/templates/partials/group-invitations-panel.html` — the group panel's new "Invitations" section (parallels `group-membership-panel.html`).
- **Modify** `pipes/access/templates/access-group-detail.html` — include the new partial.
- **Create** `pipes/access/templates/access-invitation-list.html` — global list page.
- **Create** `pipes/accounts/views/InviteLandingView.py` — resolves a token into: pre-filled registration / "resend activation" screen / "already registered" message.
- **Create** `pipes/accounts/templates/invite-resend-activation.html`, `invite-already-registered.html`.
- **Modify** `pipes/accounts/views/internal/RegisterView.py` — accept an optional invite token to pre-fill the form, and extract `_send_activation_email` into a reusable form so `InviteLandingView`'s resend path can call it against an existing user.
- **Modify** `pipes/accounts/views/ActivateView.py` — call `apply_invitations_for_user` after activation.
- **Modify** `pipes/accounts/views/cognito/RegisterConfirmView.py` — call `apply_invitations_for_user` after user creation.
- **Modify** `pipes/accounts/auth.py` — `CognitoAuthBackend.authenticate`'s auto-provision branch calls `apply_invitations_for_user`.
- **Modify** `pipes/accounts/urls.py` — new route for `InviteLandingView`.
- **Create** `pipes/access/templates/access-invitation-email-subject.txt`, `access-invitation-email-body.txt`.
- **Tests:** `pipes/access/tests/test_invitation_models.py`, `pipes/access/tests/test_invitation_helpers.py`, `pipes/access/tests/test_invitation_views.py`, additions to `pipes/accounts/tests/test_accounts.py` (or a new `pipes/accounts/tests/test_invite_landing.py`).

---

## Task 1: `AccessInvitation` model + migration

**Files:**
- Modify: `pipes/access/models.py`
- Create: `pipes/access/migrations/0003_accessinvitation.py`
- Test: `pipes/access/tests/test_invitation_models.py`

**Interfaces:**
- Produces: `AccessInvitation` with fields `email` (`EmailField`, max 254), `first_name`/`last_name` (`CharField`, max 150, blank), `organization` (`CharField`, max 256, blank), `group` (nullable FK → `AccessGroup`, `on_delete=models.CASCADE`, `related_name='invitations'`), `role` (nullable FK → `AccessRole`, `on_delete=models.CASCADE`, `related_name='invitations'`), `status` (`CharField`, max 10, choices `PENDING='pending'`, `SENT='sent'`, `ACCEPTED='accepted'`, `EXPIRED='expired'`, `REVOKED='revoked'`, default `PENDING`), `token` (`CharField`, max 64, unique), `invited_by` (FK → `User`, `on_delete=models.SET_NULL`, null, `related_name='sent_invitations'`), `created_at` (`auto_now_add`), `sent_at`/`expires_at`/`accepted_at` (nullable `DateTimeField`). `Meta`: `db_table = 'pipes_access_invitations'`, `ordering = ['-created_at']`.
- Produces: `AccessInvitation.__str__` returning `f"{self.email} → {self.group.name if self.group else '(no group)'} ({self.status})"`.

- [ ] **Step 1: Write the failing test**

```python
# pipes/access/tests/test_invitation_models.py
from django.contrib.auth.models import User
from django.test import TestCase
from pipes.access.models import AccessGroup, AccessInvitation, AccessRole

class AccessInvitationModelTest(TestCase):
    def test_create_bare_invitation(self):
        inv = AccessInvitation.objects.create(email='a@x.com', token='tok1')
        self.assertEqual(inv.status, AccessInvitation.PENDING)
        self.assertIsNone(inv.group)
        self.assertIsNone(inv.role)

    def test_create_group_invitation_and_str(self):
        role = AccessRole.objects.create(name='Contributor', level=2)
        group = AccessGroup.objects.create(name='G')
        inv = AccessInvitation.objects.create(email='a@x.com', group=group, role=role, token='tok2')
        self.assertIn('a@x.com', str(inv))
        self.assertIn('G', str(inv))

    def test_token_unique(self):
        AccessInvitation.objects.create(email='a@x.com', token='dup')
        with self.assertRaises(Exception):
            AccessInvitation.objects.create(email='b@x.com', token='dup')
```

- [ ] **Step 2: Run test to verify it fails**

Run: `docker compose exec app python manage.py test pipes.access.tests.test_invitation_models --settings pipes.settings.local`
Expected: FAIL (`ImportError`/`AttributeError` — `AccessInvitation` does not exist)

- [ ] **Step 3: Implement `AccessInvitation` in `pipes/access/models.py` and generate the migration**

Add the model as specified above, with `PENDING`/`SENT`/`ACCEPTED`/`EXPIRED`/`REVOKED` as class-level string constants backing `STATUS_CHOICES`. Run `docker compose exec app python manage.py makemigrations access --settings pipes.settings.local` to generate `0003_accessinvitation.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `docker compose exec app python manage.py test pipes.access.tests.test_invitation_models --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/access/models.py pipes/access/migrations/0003_accessinvitation.py pipes/access/tests/test_invitation_models.py
git commit -m "feat: add AccessInvitation model"
```

---

## Task 2: Invitation helper module — create/update/dedupe, send/resend/revoke, lazy expiry

**Files:**
- Create: `pipes/access/helpers/__init__.py`
- Create: `pipes/access/helpers/invitations.py`
- Test: `pipes/access/tests/test_invitation_helpers.py`

**Interfaces:**
- Consumes: `AccessInvitation`, `AccessGroup`, `AccessRole` (Task 1); `django.contrib.auth.models.User`.
- Produces:
  - `create_or_update_invitation(email: str, *, group=None, role=None, invited_by, first_name='', last_name='', organization='') -> tuple[AccessInvitation | None, str | None]` — returns `(invitation, None)` on success or `(None, error_string)`. Rejects (error) if `User.objects.filter(email__iexact=email, is_active=True).exists()`. Normalizes `email` via `.lower().strip()` before every lookup/save. Looks for an existing `AccessInvitation` with `email__iexact=<normalized>`, `group=group`, `status__in=[PENDING, SENT]`; if found, updates `role`/`first_name`/`last_name`/`organization` in place and returns it; otherwise creates a new one with `token=secrets.token_urlsafe(32)`, `status=PENDING`.
  - `effective_status(invitation: AccessInvitation) -> str` — returns `EXPIRED` if `invitation.status == SENT and invitation.expires_at and invitation.expires_at < timezone.now()`, else `invitation.status`.
  - `send_invitation(invitation: AccessInvitation) -> None` — mutates and saves: new `token`, `sent_at=now()`, `expires_at=now()+timedelta(days=14)`, `status=SENT`. Does not itself send the email (that's `notify.send_invitation_email`, called by the view after this).
  - `revoke_invitation(invitation: AccessInvitation) -> None` — sets `status=REVOKED`, saves.
  - `update_invitation(invitation: AccessInvitation, *, group=None, role=None) -> str | None` — only allowed when `effective_status(invitation) in (PENDING, SENT)`; returns an error string otherwise; else updates `group`/`role` and saves, returns `None`.
  - `apply_invitations_for_user(user) -> None` — queries `AccessInvitation.objects.filter(email__iexact=user.email, accepted_at__isnull=True).exclude(status=AccessInvitation.REVOKED)`, filters to those whose `effective_status() != EXPIRED`, and for each: if `group_id` is set, `GroupMembership.objects.get_or_create(user=user, group=invitation.group, defaults={'role': invitation.role})`; always sets `accepted_at=now()`, `status=ACCEPTED`, saves.

- [ ] **Step 1: Write the failing tests**

```python
# pipes/access/tests/test_invitation_helpers.py
from datetime import timedelta
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from pipes.access.helpers.invitations import (
    create_or_update_invitation, effective_status, send_invitation,
    revoke_invitation, update_invitation, apply_invitations_for_user,
)
from pipes.access.models import AccessGroup, AccessInvitation, AccessRole, GroupMembership

class CreateOrUpdateInvitationTest(TestCase):
    def setUp(self):
        self.role = AccessRole.objects.create(name='Contributor', level=2)
        self.group = AccessGroup.objects.create(name='G')
        self.admin = User.objects.create_user(username='a', email='a@x.com', password='p')

    def test_creates_new_pending_invitation_lowercased(self):
        inv, err = create_or_update_invitation('Foo@X.com', group=self.group, role=self.role, invited_by=self.admin)
        self.assertIsNone(err)
        self.assertEqual(inv.email, 'foo@x.com')
        self.assertEqual(inv.status, AccessInvitation.PENDING)

    def test_rejects_active_user_email(self):
        User.objects.create_user(username='b', email='b@x.com', password='p', is_active=True)
        inv, err = create_or_update_invitation('B@X.com', group=self.group, role=self.role, invited_by=self.admin)
        self.assertIsNone(inv)
        self.assertIn('already', err)

    def test_allows_inactive_user_email(self):
        User.objects.create_user(username='c', email='c@x.com', password='p', is_active=False)
        inv, err = create_or_update_invitation('c@x.com', group=self.group, role=self.role, invited_by=self.admin)
        self.assertIsNone(err)
        self.assertIsNotNone(inv)

    def test_second_invite_same_email_group_updates_in_place(self):
        role2 = AccessRole.objects.create(name='Editor', level=3)
        first, _ = create_or_update_invitation('d@x.com', group=self.group, role=self.role, invited_by=self.admin)
        send_invitation(first)
        second, err = create_or_update_invitation('d@x.com', group=self.group, role=role2, invited_by=self.admin)
        self.assertIsNone(err)
        self.assertEqual(second.pk, first.pk)
        second.refresh_from_db()
        self.assertEqual(second.role, role2)
        self.assertEqual(second.status, AccessInvitation.SENT)  # untouched by role edit

class SendResendRevokeTest(TestCase):
    def setUp(self):
        self.inv = AccessInvitation.objects.create(email='a@x.com', token='t0')

    def test_send_sets_sent_status_and_expiry(self):
        send_invitation(self.inv)
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.status, AccessInvitation.SENT)
        self.assertIsNotNone(self.inv.sent_at)
        self.assertAlmostEqual(
            (self.inv.expires_at - self.inv.sent_at).total_seconds(), timedelta(days=14).total_seconds(), delta=5,
        )

    def test_effective_status_expired_when_past_expiry(self):
        send_invitation(self.inv)
        AccessInvitation.objects.filter(pk=self.inv.pk).update(expires_at=timezone.now() - timedelta(days=1))
        self.inv.refresh_from_db()
        self.assertEqual(effective_status(self.inv), AccessInvitation.EXPIRED)

    def test_resend_resets_clock_from_expired(self):
        send_invitation(self.inv)
        AccessInvitation.objects.filter(pk=self.inv.pk).update(expires_at=timezone.now() - timedelta(days=1))
        self.inv.refresh_from_db()
        old_token = self.inv.token
        send_invitation(self.inv)
        self.inv.refresh_from_db()
        self.assertEqual(effective_status(self.inv), AccessInvitation.SENT)
        self.assertNotEqual(self.inv.token, old_token)

    def test_revoke_sets_status(self):
        revoke_invitation(self.inv)
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.status, AccessInvitation.REVOKED)

class UpdateInvitationTest(TestCase):
    def setUp(self):
        self.role = AccessRole.objects.create(name='Contributor', level=2)
        self.group = AccessGroup.objects.create(name='G')
        self.inv = AccessInvitation.objects.create(email='a@x.com', token='t1', group=self.group, role=self.role)

    def test_edit_role_while_pending(self):
        role2 = AccessRole.objects.create(name='Editor', level=3)
        err = update_invitation(self.inv, group=self.group, role=role2)
        self.assertIsNone(err)
        self.inv.refresh_from_db()
        self.assertEqual(self.inv.role, role2)

    def test_edit_rejected_once_accepted(self):
        self.inv.status = AccessInvitation.ACCEPTED
        self.inv.save()
        err = update_invitation(self.inv, group=self.group, role=self.role)
        self.assertIsNotNone(err)

class ApplyInvitationsForUserTest(TestCase):
    def setUp(self):
        self.role = AccessRole.objects.create(name='Contributor', level=2)
        self.group_a = AccessGroup.objects.create(name='A')
        self.group_b = AccessGroup.objects.create(name='B')

    def test_applies_all_matching_invitations(self):
        AccessInvitation.objects.create(email='a@x.com', token='t1', group=self.group_a, role=self.role, status=AccessInvitation.SENT)
        AccessInvitation.objects.create(email='A@X.com', token='t2', group=self.group_b, role=self.role, status=AccessInvitation.SENT)
        user = User.objects.create_user(username='a', email='a@x.com', password='p', is_active=True)
        apply_invitations_for_user(user)
        self.assertTrue(GroupMembership.objects.filter(user=user, group=self.group_a).exists())
        self.assertTrue(GroupMembership.objects.filter(user=user, group=self.group_b).exists())
        self.assertEqual(
            AccessInvitation.objects.filter(email__iexact='a@x.com').count(),
            AccessInvitation.objects.filter(email__iexact='a@x.com', status=AccessInvitation.ACCEPTED).count(),
        )

    def test_bare_invitation_accepted_with_no_membership_side_effect(self):
        AccessInvitation.objects.create(email='a@x.com', token='t3', status=AccessInvitation.SENT)
        user = User.objects.create_user(username='a', email='a@x.com', password='p', is_active=True)
        apply_invitations_for_user(user)
        self.assertEqual(GroupMembership.objects.filter(user=user).count(), 0)

    def test_expired_invitation_left_expired_not_accepted(self):
        inv = AccessInvitation.objects.create(
            email='a@x.com', token='t4', group=self.group_a, role=self.role,
            status=AccessInvitation.SENT, expires_at=timezone.now() - timedelta(days=1),
        )
        user = User.objects.create_user(username='a', email='a@x.com', password='p', is_active=True)
        apply_invitations_for_user(user)
        self.assertFalse(GroupMembership.objects.filter(user=user, group=self.group_a).exists())
        inv.refresh_from_db()
        self.assertNotEqual(inv.status, AccessInvitation.ACCEPTED)

    def test_existing_membership_not_duplicated(self):
        GroupMembership.objects.create(
            user=User.objects.create_user(username='a', email='a@x.com', password='p', is_active=True),
            group=self.group_a, role=self.role,
        )
        AccessInvitation.objects.create(email='a@x.com', token='t5', group=self.group_a, role=self.role, status=AccessInvitation.SENT)
        user = User.objects.get(email='a@x.com')
        apply_invitations_for_user(user)  # must not raise IntegrityError
        self.assertEqual(GroupMembership.objects.filter(user=user, group=self.group_a).count(), 1)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.access.tests.test_invitation_helpers --settings pipes.settings.local`
Expected: FAIL (`ModuleNotFoundError: pipes.access.helpers`)

- [ ] **Step 3: Implement `pipes/access/helpers/invitations.py`**

Implement each function per the Interfaces block above. Use `secrets.token_urlsafe(32)` for tokens and `django.utils.timezone.now()`/`timedelta(days=14)` for expiry math.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.access.tests.test_invitation_helpers --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/access/helpers/ pipes/access/tests/test_invitation_helpers.py
git commit -m "feat: add AccessInvitation helper functions"
```

---

## Task 3: Invitation email sender

**Files:**
- Create: `pipes/access/helpers/notify.py`
- Create: `pipes/access/templates/access-invitation-email-subject.txt`
- Create: `pipes/access/templates/access-invitation-email-body.txt`
- Test: add to `pipes/access/tests/test_invitation_helpers.py`

**Interfaces:**
- Consumes: `AccessInvitation` (Task 1).
- Produces: `send_invitation_email(request, invitation: AccessInvitation) -> bool` — builds the invite URL as `request.build_absolute_uri(reverse('account_invite_landing', kwargs={'token': invitation.token}))`, renders the subject/body templates with context `{'invitation': invitation, 'invite_url': invite_url, 'group_name': invitation.group.name if invitation.group else None, 'inviter_name': invitation.invited_by.get_full_name() or invitation.invited_by.email if invitation.invited_by else 'A PIPES admin'}`, sends via `send_mail`, returns `True` on success; wrapped in try/except logging the exception and returning `False` on any failure, per `public_approval_email.py`'s pattern. Never includes role in the template context.

- [ ] **Step 1: Write the failing test**

```python
# append to pipes/access/tests/test_invitation_helpers.py
from unittest.mock import patch
from django.core import mail
from django.test import RequestFactory
from pipes.access.helpers.notify import send_invitation_email

class SendInvitationEmailTest(TestCase):
    def setUp(self):
        self.inv = AccessInvitation.objects.create(email='a@x.com', token='tok-email')
        self.factory = RequestFactory()

    def test_sends_email_with_link_no_role_mentioned(self):
        request = self.factory.get('/')
        result = send_invitation_email(request, self.inv)
        self.assertTrue(result)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('tok-email', mail.outbox[0].body)

    @patch('pipes.access.helpers.notify.send_mail', side_effect=Exception('boom'))
    def test_returns_false_on_send_failure(self, _mock):
        result = send_invitation_email(self.factory.get('/'), self.inv)
        self.assertFalse(result)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `docker compose exec app python manage.py test pipes.access.tests.test_invitation_helpers.SendInvitationEmailTest --settings pipes.settings.local`
Expected: FAIL (`ModuleNotFoundError: pipes.access.helpers.notify`, and `account_invite_landing` URL not yet defined)

- [ ] **Step 3: Implement `pipes/access/helpers/notify.py` and the two templates; add a placeholder `account_invite_landing` URL**

Add a temporary placeholder route for `account_invite_landing` in `pipes/accounts/urls.py` pointing at Django's generic `TemplateView` (replaced for real in Task 7) so `reverse()` resolves — or, simpler, add the real `InviteLandingView` route here directly since Task 7 will only need to implement the view class itself, not the URL wiring. Prefer the latter: add `path('account/invite/<str:token>/', InviteLandingView.as_view(), name='account_invite_landing')` now with a minimal `InviteLandingView` stub (`TemplateView` rendering a blank template), to be fleshed out in Task 7.

- [ ] **Step 4: Run test to verify it passes**

Run: `docker compose exec app python manage.py test pipes.access.tests.test_invitation_helpers.SendInvitationEmailTest --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/access/helpers/notify.py pipes/access/templates/access-invitation-email-*.txt pipes/accounts/urls.py pipes/accounts/views/InviteLandingView.py pipes/access/tests/test_invitation_helpers.py
git commit -m "feat: add invitation email sender"
```

---

## Task 4: Group Collaborators panel — "Invitations" section (create/send/resend/revoke/edit)

**Files:**
- Modify: `pipes/access/views/AccessGroupDetailView.py`
- Modify: `pipes/access/urls.py`
- Create: `pipes/access/templates/partials/group-invitations-panel.html`
- Modify: `pipes/access/templates/access-group-detail.html`
- Test: `pipes/access/tests/test_invitation_views.py`

**Interfaces:**
- Consumes: `create_or_update_invitation`, `send_invitation`, `revoke_invitation`, `update_invitation` (Task 2); `AccessGroupDetailView._get_group_and_level`, `_base_ctx` (existing, `pipes/access/views/AccessGroupDetailView.py`).
- Produces: `AccessGroupDetailView.post_invite`, `.post_invite_send`, `.post_invite_revoke`, `.post_invite_update` methods, each `(request, pk, invitation_pk=None)`, gated on `level >= 5`, mirroring `post_add_member`'s structure (re-render `access-group-members-partial.html`-equivalent or full detail page depending on `HX-Request`). `_base_ctx` additionally includes `invitations = group.invitations.select_related('role', 'invited_by').order_by('-created_at')` and `invite_roles = roles` (reuse the existing `roles` queryset).
- New URL names: `access_group_invite_create`, `access_group_invite_send`, `access_group_invite_revoke`, `access_group_invite_update` (each with `<int:pk>` for the group and, except `_create`, `<int:invitation_pk>`), following the same router-function wrapping pattern already used for `_add_member`/`_remove_member` in `pipes/access/urls.py`.

- [ ] **Step 1: Write the failing tests**

```python
# pipes/access/tests/test_invitation_views.py
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from pipes.access.models import AccessGroup, AccessInvitation, AccessRole, GroupMembership

def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role

class GroupInvitationViewTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.contrib_role = make_role('Contributor', 2)
        self.admin = User.objects.create_user(username='admin', email='admin@x.com', password='p')
        self.group = AccessGroup.objects.create(name='G')
        GroupMembership.objects.create(user=self.admin, group=self.group, role=self.admin_role)
        self.client.force_login(self.admin)

    def test_non_admin_cannot_invite(self):
        viewer = User.objects.create_user(username='v', email='v@x.com', password='p')
        GroupMembership.objects.create(user=viewer, group=self.group, role=make_role('Viewer', 1))
        self.client.force_login(viewer)
        resp = self.client.post(
            reverse('access_group_invite_create', args=[self.group.pk]),
            {'email': 'new@x.com', 'role_id': self.contrib_role.pk},
        )
        self.assertEqual(resp.status_code, 403)

    def test_admin_creates_invitation(self):
        resp = self.client.post(
            reverse('access_group_invite_create', args=[self.group.pk]),
            {'email': 'new@x.com', 'role_id': self.contrib_role.pk},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(AccessInvitation.objects.filter(email='new@x.com', group=self.group).exists())

    def test_invite_active_user_email_rejected(self):
        User.objects.create_user(username='x', email='x@x.com', password='p', is_active=True)
        resp = self.client.post(
            reverse('access_group_invite_create', args=[self.group.pk]),
            {'email': 'x@x.com', 'role_id': self.contrib_role.pk},
        )
        self.assertContains(resp, 'already', status_code=200)
        self.assertFalse(AccessInvitation.objects.filter(email='x@x.com').exists())

    def test_send_then_revoke(self):
        inv = AccessInvitation.objects.create(email='new@x.com', token='tk', group=self.group, role=self.contrib_role)
        self.client.post(reverse('access_group_invite_send', args=[self.group.pk, inv.pk]))
        inv.refresh_from_db()
        self.assertEqual(inv.status, AccessInvitation.SENT)
        self.client.post(reverse('access_group_invite_revoke', args=[self.group.pk, inv.pk]))
        inv.refresh_from_db()
        self.assertEqual(inv.status, AccessInvitation.REVOKED)

    def test_update_role(self):
        inv = AccessInvitation.objects.create(email='new@x.com', token='tk2', group=self.group, role=self.contrib_role)
        editor_role = make_role('Editor', 3)
        self.client.post(
            reverse('access_group_invite_update', args=[self.group.pk, inv.pk]),
            {'role_id': editor_role.pk},
        )
        inv.refresh_from_db()
        self.assertEqual(inv.role, editor_role)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.access.tests.test_invitation_views --settings pipes.settings.local`
Expected: FAIL (`NoReverseMatch` for the new URL names)

- [ ] **Step 3: Implement the view methods, URLs, and templates**

Add the four methods to `AccessGroupDetailView`, wire URLs in `pipes/access/urls.py` following the existing `_add_member`/`_remove_member` wrapper-function pattern, add `group-invitations-panel.html` modeled on `group-membership-panel.html`'s table+form structure (columns: Email, Name/Org hint, Role (editable select when `pending`/`sent`), Status, Sent/Expires, action buttons: Send/Resend, Revoke), and include it in `access-group-detail.html` below the existing membership panel.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.access.tests.test_invitation_views --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/access/views/AccessGroupDetailView.py pipes/access/urls.py pipes/access/templates/partials/group-invitations-panel.html pipes/access/templates/access-group-detail.html pipes/access/tests/test_invitation_views.py
git commit -m "feat: add group Collaborators panel Invitations section"
```

---

## Task 5: Global superuser-only Invitation List view

**Files:**
- Create: `pipes/access/views/AccessInvitationListView.py`
- Modify: `pipes/access/urls.py`
- Create: `pipes/access/templates/access-invitation-list.html`
- Test: add to `pipes/access/tests/test_invitation_views.py`

**Interfaces:**
- Consumes: `create_or_update_invitation`, `send_invitation`, `revoke_invitation`, `update_invitation` (Task 2).
- Produces: `AccessInvitationListView` (`LoginRequiredMixin`, `View`), gated on `request.user.is_superuser` (403 otherwise). `get` lists all `AccessInvitation.objects.select_related('group', 'role', 'invited_by').order_by('-created_at')`. `post_invite` creates a (optionally bare) invitation — `group_id` from POST is optional; when present, `role_id` is required. `post_invite_send`/`post_invite_revoke`/`post_invite_update` mirror Task 4's group-scoped versions but operate on any invitation by its own pk, and `post_invite_update` additionally accepts `group_id` (including empty string → `None`, to clear the group).
- New URL names: `access_invitation_list`, `access_invitation_create`, `access_invitation_send`, `access_invitation_revoke`, `access_invitation_update`, all under `access/invitations/...`.

- [ ] **Step 1: Write the failing tests**

```python
# append to pipes/access/tests/test_invitation_views.py
class GlobalInvitationListViewTest(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(username='su', email='su@x.com', password='p')
        self.plain_admin = User.objects.create_user(username='admin', email='admin@x.com', password='p')
        self.role = make_role('Contributor', 2)
        self.group = AccessGroup.objects.create(name='G')

    def test_non_superuser_forbidden(self):
        self.client.force_login(self.plain_admin)
        self.assertEqual(self.client.get(reverse('access_invitation_list')).status_code, 403)

    def test_superuser_can_create_bare_invitation(self):
        self.client.force_login(self.superuser)
        resp = self.client.post(reverse('access_invitation_create'), {'email': 'bare@x.com'})
        self.assertEqual(resp.status_code, 302)
        inv = AccessInvitation.objects.get(email='bare@x.com')
        self.assertIsNone(inv.group)

    def test_superuser_can_upgrade_bare_to_group_invitation(self):
        inv = AccessInvitation.objects.create(email='bare2@x.com', token='tkb')
        self.client.force_login(self.superuser)
        self.client.post(
            reverse('access_invitation_update', args=[inv.pk]),
            {'group_id': self.group.pk, 'role_id': self.role.pk},
        )
        inv.refresh_from_db()
        self.assertEqual(inv.group, self.group)
        self.assertEqual(inv.role, self.role)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.access.tests.test_invitation_views.GlobalInvitationListViewTest --settings pipes.settings.local`
Expected: FAIL (`NoReverseMatch`)

- [ ] **Step 3: Implement `AccessInvitationListView`, URLs, and `access-invitation-list.html`**

Template lists every invitation with status badges, group/role (or "—"), invited_by, timestamps, and inline Send/Resend/Revoke/Edit forms; a "+ Invite User" form at the top with an optional group `<select>` (all groups — safe here since the whole page is superuser-gated) and a role `<select>` shown/required only once a group is chosen.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.access.tests.test_invitation_views.GlobalInvitationListViewTest --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/access/views/AccessInvitationListView.py pipes/access/urls.py pipes/access/templates/access-invitation-list.html pipes/access/tests/test_invitation_views.py
git commit -m "feat: add global superuser invitation list view"
```

---

## Task 6: Acceptance hooks — internal `ActivateView`, Cognito confirm, Cognito auto-provision

**Files:**
- Modify: `pipes/accounts/views/ActivateView.py`
- Modify: `pipes/accounts/views/cognito/RegisterConfirmView.py`
- Modify: `pipes/accounts/auth.py`
- Test: add to `pipes/accounts/tests/test_accounts.py`

**Interfaces:**
- Consumes: `apply_invitations_for_user(user)` (Task 2).

- [ ] **Step 1: Write the failing tests**

```python
# append to pipes/accounts/tests/test_accounts.py
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from pipes.access.models import AccessGroup, AccessInvitation, AccessRole, GroupMembership

class ActivateViewInvitationTest(TestCase):
    def test_activation_applies_pending_invitation(self):
        role = AccessRole.objects.create(name='Contributor', level=2)
        group = AccessGroup.objects.create(name='G')
        user = User.objects.create_user(
            username='inv@x.com', email='inv@x.com', password='pw', is_active=False,
        )
        AccessInvitation.objects.create(email='inv@x.com', token='tk', group=group, role=role, status=AccessInvitation.SENT)
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = account_activation_token.make_token(user)
        self.client.get(reverse('account_activate', args=[uid, token]))
        self.assertTrue(GroupMembership.objects.filter(user=user, group=group).exists())
```

Add an analogous test for `CognitoRegisterConfirmView.form_valid` (mock `confirm_sign_up`/`admin_get_user` as the existing Cognito tests do) and for `CognitoAuthBackend.authenticate`'s auto-provision branch (mock `initiate_auth` to succeed, assert the auto-provisioned user gets matching invitations applied).

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.accounts.tests.test_accounts --settings pipes.settings.local`
Expected: FAIL (membership not created — hook not yet wired)

- [ ] **Step 3: Add the `apply_invitations_for_user(user)` call to all three sites**

In `ActivateView.get`, immediately after `user.save()`. In `CognitoRegisterConfirmView.form_valid`, immediately after the `with transaction.atomic():` block (outside it, since invitation resolution is not required to be atomic with user creation — a partial failure there shouldn't roll back a successfully created account). In `CognitoAuthBackend.authenticate`, immediately after `user.save()` in the auto-provision `except` branch.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.accounts.tests.test_accounts --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/accounts/views/ActivateView.py pipes/accounts/views/cognito/RegisterConfirmView.py pipes/accounts/auth.py pipes/accounts/tests/test_accounts.py
git commit -m "feat: resolve pending invitations on account activation"
```

---

## Task 7: Invite-landing route — pre-filled registration, resend-activation, already-registered

**Files:**
- Create: `pipes/accounts/views/InviteLandingView.py` (replacing Task 3's stub)
- Modify: `pipes/accounts/views/internal/RegisterView.py` — extract activation-email sending into a reusable module-level function
- Create: `pipes/accounts/templates/invite-resend-activation.html`
- Create: `pipes/accounts/templates/invite-already-registered.html`
- Modify: `pipes/accounts/templates/register.html` — accept pre-fill context
- Test: `pipes/accounts/tests/test_invite_landing.py`

**Interfaces:**
- Consumes: `AccessInvitation` (Task 1), `effective_status` (Task 2).
- Produces:
  - `send_activation_email(request, user) -> None` in `pipes/accounts/views/internal/RegisterView.py`, extracted from `RegisterView._send_activation_email` (same logic, now a free function taking `user` so it can be reused against an existing inactive user, not just one just created by `form.save()`). `RegisterView._send_activation_email` becomes a thin call to it.
  - `InviteLandingView(View)` at `GET /account/invite/<str:token>/`: looks up `AccessInvitation.objects.filter(token=token).first()`. If missing, or `effective_status(invitation) in (EXPIRED, REVOKED, ACCEPTED)`, render `activation-invalid.html` (reuse the existing template) with an invitation-specific message. Otherwise: if `User.objects.filter(email__iexact=invitation.email, is_active=True).exists()`, render `invite-already-registered.html`. Elif a matching **inactive** `User` exists, render `invite-resend-activation.html` (GET) and, on `POST`, call `send_activation_email(request, that_user)` then re-render with a "check your email" confirmation. Else, redirect to `account_register` with the invitation's `email`/`first_name`/`last_name`/`organization` passed via session key `_invite_prefill` (mirroring the existing `_cognito_pending_registration` session-stash pattern) for `RegisterView`/`CognitoRegisterView` to read and pre-fill.
  - `RegisterView.get_context_data`/`get_initial` reads `_invite_prefill` from session (if present) to pre-fill `email` (rendered read-only in the template) and `first_name`/`last_name`/`organization`.

- [ ] **Step 1: Write the failing tests**

```python
# pipes/accounts/tests/test_invite_landing.py
from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from pipes.access.models import AccessInvitation

class InviteLandingViewTest(TestCase):
    def test_unknown_token_shows_invalid(self):
        resp = self.client.get(reverse('account_invite_landing', args=['nope']))
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'activation-invalid.html')

    def test_no_existing_user_redirects_to_register_with_prefill(self):
        AccessInvitation.objects.create(email='new@x.com', first_name='Jo', token='tok1')
        resp = self.client.get(reverse('account_invite_landing', args=['tok1']))
        self.assertRedirects(resp, reverse('account_register'))
        self.assertEqual(self.client.session['_invite_prefill']['email'], 'new@x.com')

    def test_active_user_shows_already_registered(self):
        User.objects.create_user(username='x', email='x@x.com', password='p', is_active=True)
        AccessInvitation.objects.create(email='x@x.com', token='tok2')
        resp = self.client.get(reverse('account_invite_landing', args=['tok2']))
        self.assertTemplateUsed(resp, 'invite-already-registered.html')

    def test_inactive_user_shows_resend_screen_and_resends_on_post(self):
        User.objects.create_user(username='y', email='y@x.com', password='p', is_active=False)
        AccessInvitation.objects.create(email='y@x.com', token='tok3')
        resp = self.client.get(reverse('account_invite_landing', args=['tok3']))
        self.assertTemplateUsed(resp, 'invite-resend-activation.html')
        resp2 = self.client.post(reverse('account_invite_landing', args=['tok3']))
        self.assertEqual(len(mail.outbox), 1)

    def test_revoked_invitation_shows_invalid(self):
        AccessInvitation.objects.create(email='z@x.com', token='tok4', status=AccessInvitation.REVOKED)
        resp = self.client.get(reverse('account_invite_landing', args=['tok4']))
        self.assertTemplateUsed(resp, 'activation-invalid.html')
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.accounts.tests.test_invite_landing --settings pipes.settings.local`
Expected: FAIL (stub view from Task 3 doesn't implement this behavior)

- [ ] **Step 3: Implement `InviteLandingView`, `send_activation_email`, and the two new templates**

Replace the Task 3 stub. Extract `RegisterView._send_activation_email`'s body into module-level `send_activation_email(request, user)`; `RegisterView._send_activation_email` calls it with `self.request, user`. Update `RegisterView` to read `_invite_prefill` from session (pop it on successful `form_valid`, same as the Cognito pending-registration pattern) and pass it as `initial` to the form.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.accounts.tests.test_invite_landing --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/accounts/views/InviteLandingView.py pipes/accounts/views/internal/RegisterView.py pipes/accounts/templates/invite-*.html pipes/accounts/templates/register.html pipes/accounts/tests/test_invite_landing.py
git commit -m "feat: add invite-landing route with resend-activation and prefill"
```

---

## Task 8: ADR table / docs cross-check and full-suite verification

**Files:**
- Modify (if needed): `docs/claude/02-project-structures.md` — add a short `access`/`accounts` mention of `AccessInvitation` per CLAUDE.md §5.
- No new tests — this task runs the full suite and fixes any regressions.

- [ ] **Step 1: Run the full test suite**

Run: `docker compose exec app python manage.py test pipes.access pipes.accounts --settings pipes.settings.local`
Expected: PASS, no regressions in existing `AccessGroupDetailView`/`UserSearchView`/registration/activation tests.

- [ ] **Step 2: Add a short `AccessInvitation` mention to `docs/claude/02-project-structures.md`'s `access`/`accounts` bullet, per CLAUDE.md §5's "update CLAUDE.md in the same PR" rule**

One or two sentences: what it is, where the two create entry points live, and a pointer to ADR 0027 — matching the terse style already used for other sub-features in that section.

- [ ] **Step 3: Run the full suite once more**

Run: `docker compose exec app python manage.py test pipes.access pipes.accounts --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add docs/claude/02-project-structures.md
git commit -m "docs: document AccessInvitation in project modules"
```

---

## Self-Review Notes

- **Spec coverage:** §3/§4 (model, no pre-created User) → Task 1; §4 (dedupe/case-insensitive) + §6 (send/resend/revoke/edit/lazy-expiry) → Task 2; §7 (email, never mentions role) → Task 3; §5a (group panel entry point) → Task 4; §5b/§9 (superuser-only global list, bare invites) → Task 5; §8 (acceptance fan-out, all three backend hooks) → Task 6; §7a (inactive-user collision, resend-activation) → Task 7; CLAUDE.md §5 doc-maintenance requirement → Task 8. ADR 0027 is already written and does not need its own task.
- **Review Focus coverage:** case-only email collisions → Task 2's `test_creates_new_pending_invitation_lowercased`/`test_rejects_active_user_email`; group+role joint editability → Task 5's `test_superuser_can_upgrade_bare_to_group_invitation`; multi-invitation fan-out → Task 2's `test_applies_all_matching_invitations`; stale-status-vs-lazy-expiry → Task 2's `test_expired_invitation_left_expired_not_accepted`; `get_or_create` non-duplication → Task 2's `test_existing_membership_not_duplicated`.
- **Type/name consistency:** `AccessInvitation.PENDING`/`SENT`/`ACCEPTED`/`EXPIRED`/`REVOKED` constants (Task 1) are referenced identically in Tasks 2, 4, 5, 6, 7's tests. `create_or_update_invitation`/`send_invitation`/`revoke_invitation`/`update_invitation`/`effective_status`/`apply_invitations_for_user` signatures defined once in Task 2 and consumed unchanged by Tasks 4-7.
