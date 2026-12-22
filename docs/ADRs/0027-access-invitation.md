# ADR 0027 — Access Invitation

**Date:** 2026-11-10
**Updated:** 2026-11-10, 2026-11-24, 2026-12-16, 2026-12-21
**Status:** Accepted

---

## Context

Adding a user to an `AccessGroup` requires that user to already have an
active PIPES account. `AccessGroupDetailView.post_add_member` resolves the
target user via `UserSearchView`, which only searches `is_active=True`
users, and errors ("Invalid user or role") if no match exists. There is no
way to grant access, or even start the process of getting someone onto the
platform, when the person hasn't registered yet.

This is a recurring real-world gap: project and catalog admins routinely
need to bring in a collaborator — internal staff or an external partner —
who has never logged into PIPES. Today that requires an out-of-band
"go register, then I'll add you" handoff with no record of who was invited,
for what access, or whether they ever completed it.

PIPES supports two independent auth backends (`InternalAuthBackend` and
`CognitoAuthBackend`, selected via `PIPES_AUTH_BACKEND`, see ADR 0002), with
materially different registration flows: the internal backend creates an
`is_active=False` Django `User` immediately and activates it via an emailed
link; Cognito defers Django `User` creation until email confirmation
(`CognitoRegisterConfirmView`) or auto-provisions one on first successful
login if the person registered in Cognito directly. Any invitation design
has to resolve correctly against both.

---

## Decision

### 1. A new `AccessInvitation` model, independent of `User` until acceptance

`AccessInvitation` (`pipes/access/models.py`) records an invitation by
email: `email` (always stored lowercased), optional `first_name`/
`last_name`/`organization` (pre-fill hints, not authoritative — the invitee
can change them during registration), optional `group` FK + `role` FK (a
`group=None` invitation is a bare "come register for PIPES" invite, with no
role), `status` (`pending`/`sent`/`accepted`/`expired`/`revoked`, defined by
`InvitationStatus` (`models.TextChoices`) in `pipes/access/models.py`; the
field takes the `InvitationStatus.get_choices` callable, so the migration
stores a reference, not the list, and editing a status needs no migration),
`token`
(a random opaque string, `secrets.token_urlsafe`), `invited_by`,
`created_at`/`sent_at`/`expires_at`/`accepted_at`.

**No Django `User` row is pre-created at invite time.** This deliberately
avoids colliding with the internal backend's existing `is_active=False` +
activation-link pattern for self-registration, which already uses
inactivity to mean something else ("registered, awaiting email
verification"). `AccessInvitation` stays a fully separate record until the
invitee completes registration through the existing flow for whichever
backend is active; resolution happens by matching email afterward (§4).

### 2. Three creation entry points, with different authorization scopes

- **A group's Collaborators panel** (`AccessGroupDetailView`,
  `access-group-detail.html`) gets a new "Invitations" section beside
  the existing active-user picker (`group-membership-panel.html`,
  `post_add_member`), unchanged. An admin (`level >= 5` on that group, the
  same gate `post_add_member` already uses) who can't find an active user
  by email can invite that email instead, with a required role.
- **A Catalog/CatalogGroup/CatalogUngroupedScope's Collaborators panel**
  (the catalog Manage page, `catalog-detail.html`, rendered via
  `partials/curation-section-access.html`) gets the same "Invitations"
  section, rendered inline beneath each bound group's membership table —
  reusing `partials/group-membership-panel.html`'s invitation block, since
  that catalog-side panel already includes that same partial for member
  management. Unlike the plain group panel, this entry point is gated on
  **catalog resource-admin** (`min_level=5` on the Catalog, or the parent
  Catalog for a CatalogGroup/CatalogUngroupedScope) — not group-internal
  Admin — matching the existing `CatalogCollaboratorMemberView`/
  `CatalogGroupCollaboratorMemberView`/`CatalogUngroupedCollaboratorMemberView`
  permission model (ADR 0021): a Catalog Admin can invite into any group
  bound to that catalog, even one they don't themselves belong to, subject
  to the same `user_is_admin_on_every_binding` escalation guard those views
  already enforce. New sibling views —
  `CatalogCollaboratorInvitationView`/`CatalogGroupCollaboratorInvitationView`/
  `CatalogUngroupedCollaboratorInvitationView` — provide
  create/send/revoke/update actions mirroring their `*MemberView`
  counterparts' structure exactly, delegating to the same
  `pipes/access/helpers/invitations.py` functions used everywhere else.
- **A new global Invitation List view** (`AccessInvitationListView`,
  `/access/invitations/`) is **superuser-only**. It lists every invitation
  in the system and is the only place a **bare** (no-group) invitation can
  be created, via a "+ Invite User" button — reflecting that "give someone
  a PIPES account with no specific resource access" is a platform-level
  decision, not a resource-admin one.

Creating an invitation for an email that already matches an **active**
`User` is rejected — the admin is directed to the existing active-user
picker instead. An email matching an existing **inactive** `User` (someone
who self-registered via the internal backend but never completed
activation) is allowed to be invited; see §5 for how that case resolves at
acceptance time.

Inviting the same email to the same group a second time, while the first
invitation is still `pending`/`sent`, updates that existing row (role and
name/org hints change in place; token, `sent_at`, `expires_at` are left
alone) rather than creating a duplicate — matching lookups are case-
insensitive, since `email` is normalized to lowercase on every write.

### 3. Sending is a separate, explicit action; invitations expire in 14 days

Creating an invitation never sends email automatically. A separate "Send"
action generates the token, sets `expires_at = now + 14 days`, and emails
the invitee a registration link; status moves `pending → sent`. "Resend" is
the same action and behaves identically regardless of starting status
(`sent` or `expired`): it always regenerates the token and resets the
14-day clock from now, moving (or keeping) status at `sent` — so only the
most recently emailed link for an invitation is ever valid. Expiry is
computed lazily from `expires_at` wherever an invitation's effective status
is needed — no scheduled task flips the stored `status` on a timer.

Role (and, from the global list, group) can be edited on any
`pending`/`sent` invitation. The invitation email itself never states the
role, since it can still change after sending.

An admin can revoke a `pending`/`sent` invitation (`status → revoked`); a
revoked token no longer resolves to anything.

### 4. Acceptance fans out across every pending invitation for that email

When a `User` row for an invited email actually becomes active — whichever
backend produced it — a single helper, `apply_invitations_for_user(user)`
(`pipes/access/helpers/invitations.py`), finds every non-expired,
non-revoked, unaccepted `AccessInvitation` matching that email
case-insensitively, creates the corresponding `GroupMembership` for each one
that has a group (`get_or_create`, so a membership added manually in the
interim is left alone rather than duplicated), and marks each invitation
`accepted`. A bare invitation is simply marked accepted with no membership
side effect. If the same email was invited to multiple groups before ever
registering, completing registration once applies all of them.

This helper is called from three places, one per way a `User` can become
active:

- `ActivateView.get`, right after `user.is_active = True; user.save()`
  (internal backend, self-registration completing).
- `CognitoRegisterConfirmView.form_valid`, right after the `User` is
  created inside its `transaction.atomic()` block (Cognito backend,
  confirmation completing).
- `CognitoAuthBackend.authenticate`'s auto-provision branch, right after a
  first-login-with-no-prior-row `User` is created (Cognito backend, direct
  Cognito-pool signup outside PIPES).

### 5. Invited email already matches an inactive `User` (internal backend)

`RegistrationForm.clean_email` unconditionally rejects registration for any
existing `User` row, active or not. So an invitee who previously
self-registered via the internal backend but never clicked their original
activation link cannot simply be routed into the normal pre-filled
registration form — they'd immediately hit "An account with this email
address already exists," with no way forward. (This case is specific to the
internal backend: Cognito's own `UsernameExistsException` plus
`CognitoAuthBackend`'s auto-provisioning means there's no equivalent
Django-side inactive row to collide with there.)

The invite-landing route checks for this case before rendering the
registration form: if the invited email matches an existing **inactive**
`User`, it instead renders a narrow "resend activation" screen (no fields —
the email is fixed) that re-sends that user's original activation email
(reusing `RegisterView`'s existing activation-email logic against the
existing row, not creating a new one). If the email matches an **active**
`User` (possible if the account became active after the invite was sent,
even though creation-time already rejects this case), the landing page
says "You already have a PIPES account — please log in" instead. If no
`User` exists at all, the ordinary pre-filled registration form is used.

This is deliberately additive — a new, narrowly-scoped action — rather than
changing `RegistrationForm.clean_email` itself, since that check is relied
on everywhere else to prevent duplicate accounts.

### 6. Role-level authorization summary

| Action | Who |
|---|---|
| Invite to a specific group, from that group's own Collaborators panel | Resource-admin on that group (`level >= 5`) |
| Invite into a group bound to a Catalog/CatalogGroup/CatalogUngroupedScope, from the catalog Manage page | Catalog resource-admin (`level >= 5` on the Catalog, or its parent for a CatalogGroup/CatalogUngroupedScope) — not group-internal Admin, matching ADR 0021's existing member-management gate |
| Invite with no group (bare) | Superuser only |
| View a group's own invitations | Anyone who can view the group's Collaborators panel today |
| Send / resend / revoke / edit role on a group invitation | Same admin scope as creating it for that entry point |
| View / send / resend / revoke / edit (incl. attach/change group) on any invitation | Superuser, via the global list |
| Accept (register) | The invitee, via the emailed link — no auth required, matching today's open registration |

---

## Alternatives Considered

- **Pre-create an inactive `User` at invite time** — rejected; it would
  collide with the internal backend's existing use of `is_active=False` to
  mean "registered, awaiting activation," creating two different reasons
  for the same flag and ambiguity about which flow owns activating it.
- **Send the invitation email immediately on creation** — rejected per
  explicit product direction; sending is a deliberate, separate action so
  an admin can review/correct an invitation (especially its role) before
  it goes out.
- **Let a valid invite token bypass `RegistrationForm.clean_email`'s
  existing-user check**, updating the existing inactive `User` row in place
  instead of adding a new "resend activation" action — considered for §5;
  rejected because it modifies a shared, security-relevant validation path
  used by every registration (not just invited ones), whereas the chosen
  approach is purely additive and narrowly scoped to the one case that
  needs it.
- **Configurable/admin-chosen expiration window** — rejected; a fixed
  14-day window is simpler and sufficient; nothing here precludes revisiting
  this later.
- **DB-level unique constraint for "one pending invitation per (email,
  group)"** — rejected; not expressible as a plain `unique_together` across
  a nullable FK and five statuses. Enforced instead by the create/update
  helper doing a lookup-then-upsert.

---

## Consequences

- New model `AccessInvitation` in `pipes/access/models.py` + migration.
- New `pipes/access/helpers/invitations.py`
  (`create_or_update_invitation`, `effective_status`,
  `mark_invitation_sent`, `apply_invitations_for_user`) and
  `pipes/notification/helpers/invitation/access_invitation.py` (`build_invitation_plan`, ADR 0042, ADR 0044), following the module-naming convention in
  CLAUDE.md §8.
- `AccessGroupDetailView` gains invitation create/send/resend/revoke/edit
  actions and a new "Invitations" section in its Collaborators panel
  template, gated identically to the existing member-add action.
- `pipes/access/utils.py`'s `collaborators_context`/`render_collaborators_partial`
  gain optional `invite_create_url_name`/`invite_send_url_name`/
  `invite_revoke_url_name`/`invite_update_url_name` parameters — each bound
  group's `AccessInvitation`s are attached to its `GroupResourceBinding` row
  (`.invitations`, each annotated with `.effective_status` and the
  per-action URLs) only when at least one of these is supplied, so the
  Entity/ConfigRecord simple attach/detach panel (which never passes them)
  is unaffected.
- New catalog-side views `CatalogCollaboratorInvitationView`,
  `CatalogGroupCollaboratorInvitationView`,
  `CatalogUngroupedCollaboratorInvitationView` (`pipes/catalog/views/`) and
  12 new URL patterns (`catalogs/<pk>/access/<gid>/invitations/...` and the
  CatalogGroup/Ungrouped equivalents), all POST-only
  (`@require_POST`), mirroring the existing `*CollaboratorMemberView`
  family's structure and gating.
- `CatalogDetailView.get` and `pipes/catalog/helpers/utils.py`'s
  `render_catalog_collaborators`/`render_catalog_group_collaborators`/
  `render_catalog_ungrouped_collaborators` pass the new invite URL names
  through to `collaborators_context`/`render_collaborators_partial`.
- `partials/group-membership-panel.html` gains an inline "Invitations"
  sub-section (table + create form), rendered only when an `invitations`
  context variable is supplied — present for the plain group panel, the
  catalog-side panels (via `partials/curation-section-access.html`'s
  include), and absent everywhere else.
- New `AccessInvitationListView` (`/access/invitations/`), superuser-gated,
  with its own template; no `myproject_`/`mycatalog_` URL variants, since
  it is a single global, superuser-only page.
- New invite-acceptance landing route that pre-fills the existing
  registration form(s) for a valid token, and — for the one case described
  in §5 — renders a new "resend activation" screen instead.
- `ActivateView.get` and `CognitoRegisterConfirmView.form_valid` each gain a
  call to `apply_invitations_for_user(user)`; `CognitoAuthBackend
  .authenticate`'s auto-provision branch gains the same call.
- `RegistrationForm.clean_email` is **not** modified by this ADR.
- New invitation email templates (subject/body), following the existing
  `activation-email-*` naming convention.

## Sending and previewing an invitation (ADR 0044)

Creating an invitation sends nothing; the Send and Resend buttons do. Every Send button (the access group
page, the three catalog Collaborators panels, the superuser invitations list) first opens the shared
`#email-preview-modal` (`notification/preview/_modal.html`, driven by `notification/static/js/email-preview.js`):
the button's `preview=1` POST goes to the same send URL and the same permission check, and answers with the
invitation as it would be sent (the invitee box ticked by default; the link is a placeholder because the
token is only made on send; 204 when the invitation can no longer be sent). Confirm posts the real send.
`access/helpers/invitations.py:deliver_invitation` marks the invitation sent (new token, 14-day expiry, status
SENT) and emails the invitee by the rule of ADR 0044 (always in prod; elsewhere only when a superuser ticks the invitee).
When the invitee box is unticked the invitation still exists and the success notice says "No email was sent"
and gives the invite link to pass on by hand. The panels show that notice (`notice` in the collaborators panel
context, `invite_notice` on the group page) or a flash message on the list page.
