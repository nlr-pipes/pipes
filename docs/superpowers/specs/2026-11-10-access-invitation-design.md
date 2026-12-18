# Access Invitation — Design

**Date:** 2026-11-10
**Status:** Draft (pre-plan design, for ADR + implementation plan)

---

## 1. Intent and why

Adding a user to an `AccessGroup` today only works if that user already has an
active PIPES account — `AccessGroupDetailView.post_add_member` looks the user
up by `pk` from a picker (`UserSearchView`) that only searches
`is_active=True` users, and simply errors ("Invalid user or role") if no match
exists. There is no way today to grant someone access, or even get them
started registering, if they haven't created a PIPES account yet.

This is a real, recurring gap: project/catalog admins routinely want to bring
in a collaborator (internal staff or an external partner) who has never
logged into PIPES. Today that requires an out-of-band "go register, then
I'll add you" handoff, with no record of who was invited, for what, or
whether they ever completed it.

This design introduces **`AccessInvitation`**: a durable, admin-visible
record of "this email was invited, for this role, in this group (or no group
at all), and here's its status" — resolved automatically into a real
`GroupMembership` once the invited person registers, regardless of which of
PIPES' two auth backends (Django-internal or Cognito) is active.

## 2. Goals

- An admin managing a group's Collaborators panel can invite someone by email
  when the existing user picker finds no active account.
- An invitation optionally carries first/last name and organization as
  pre-fill hints (not authoritative — the invitee can override during their
  own registration).
- An invitation can also be created with **no group** — a bare "come
  register for PIPES" invite. This bare case is superuser-only, reached from
  a new global, superuser-only invitation list view.
- Sending the actual invitation email is an explicit, separate action (a
  button), not automatic on creation.
- Invitations expire 14 days after being sent; expired invitations can be
  resent (which resets the clock).
- An invited email can be invited to multiple groups before ever
  registering; completing registration applies **all** of them.
- Role (and group, while unaccepted) can be edited on a pending/sent
  invitation up until it's accepted.
- The invitation email itself never mentions role, since role can still
  change after sending.
- Superusers get a global list view of all invitations (status, group/role,
  who invited, timestamps) with send/resend/revoke/edit actions.

## 3. Non-goals / anti-goals

- No pre-created inactive `User` row at invite time. `AccessInvitation` is
  fully independent of the `User` model until the invitee actually completes
  registration through the existing internal or Cognito flow.
- Not building a general-purpose "bulk invite" / CSV import flow — one
  invitation at a time, from the two entry points described above.
- Not changing anything about how an **existing active user** gets added to
  a group — that path (`UserSearchView` + `post_add_member`) is untouched;
  invitations only kick in when that path finds no active match.
- Not touching Cognito's own self-registration UX (`CognitoRegisterView`/
  `RegisterConfirmView` forms, confirmation-code flow) beyond adding the
  invitation-resolution hook described in §6.
- No change to `ADR 0021`'s unified Collaborators panel mechanics for
  groups-as-collaborators (attach/create group, roster editing) — the new
  "Invitations" section sits beside that, not inside it.
- It would fail validation to invite an email that already matches an
  **active** `User` — the admin is told to use the normal picker instead.
  (An email matching an *inactive* `User`, e.g. one that self-registered via
  the internal backend but never clicked their activation link, is treated
  the same as "no account yet" — an invitation is allowed. Resolving
  acceptance for this case is covered explicitly in §7a, since it can't
  simply reuse the normal registration form — see below.)

## 4. Data model

New model, `pipes/access/models.py` (co-located with `AccessGroup`/
`GroupMembership`, since invitations are fundamentally about group access —
see CLAUDE.md §8 on helpers vs. models placement):

```python
class AccessInvitation(models.Model):
    STATUS_PENDING = 'pending'    # created, email not sent yet
    STATUS_SENT = 'sent'          # email sent, not yet accepted, not expired
    STATUS_ACCEPTED = 'accepted'  # invitee registered; membership applied
    STATUS_EXPIRED = 'expired'    # sent, 14 days passed, never accepted
    STATUS_REVOKED = 'revoked'    # admin cancelled it
    STATUS_CHOICES = [...]

    email = models.EmailField(max_length=254)  # always stored lowercased
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    organization = models.CharField(max_length=256, blank=True)

    group = models.ForeignKey(AccessGroup, null=True, blank=True,
                               on_delete=models.CASCADE, related_name='invitations')
    role = models.ForeignKey(AccessRole, null=True, blank=True,
                              on_delete=models.CASCADE, related_name='invitations')

    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    token = models.CharField(max_length=64, unique=True)  # secrets.token_urlsafe

    invited_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                                    related_name='sent_invitations')
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'pipes_access_invitations'
        constraints = [
            # One *pending-or-sent* invitation per (email, group) — including
            # group=NULL, so bare platform invites also dedupe per email.
            # Enforced in application code (upsert-on-create), not a DB
            # constraint, since "pending-or-sent" isn't expressible as a
            # plain unique_together with a nullable FK across 5 statuses.
        ]
```

`role` is nullable because, for symmetry with `group=NULL` meaning "no group
yet," a bare platform invite has no role either — role only makes sense once
a group is attached. (An invite with a group always has a role; this is
enforced at the form/view layer, not the DB layer, mirroring how
`post_add_member` today requires `role_id` only when a membership is being
created at all.)

Lookup/dedupe logic lives in a small helper, `pipes/access/helpers/
invitations.py`:

```python
def create_or_update_invitation(email, group, role, *, invited_by,
                                 first_name='', last_name='', organization=''):
    """Looks for an existing pending/sent invitation for (email, group).
    If found, updates role/name/org hints in place (keeps status, sent_at,
    expires_at, token — editing role doesn't require resending). If not
    found, creates a new pending invitation."""
```

`email` is lowercased before every lookup and before saving a new row —
matching `RegistrationForm.clean_email`'s own `.lower()` convention — so
dedupe (same email/group pending-or-sent row), the active-user-exists
rejection, and `apply_invitations_for_user`'s match-by-email at acceptance
time are all case-insensitive end-to-end, with no two rows for the same
address differing only by case.

This single helper backs both entry points (group panel and global list).

## 5. Create entry points

### 5a. Group Collaborators panel — "Invitations" section

`AccessGroupDetailView`'s existing member-add UI (`group-membership-panel.
html`, `post_add_member`) is unchanged. A second, visually distinct
"Invitations" section is added beside it (same panel, new sub-block), gated
on the same `level >= 5` (Admin) check as the existing add-member action:

- Admin types an email (+ optionally first/last name, organization) and
  picks a role, then "Invite".
- Server-side: if `User.objects.filter(email__iexact=email, is_active=True)
  .exists()`, reject with "A user with this email already has an account —
  use the search box above instead." Otherwise call
  `create_or_update_invitation(email, group=group, role=role, invited_by=
  request.user, ...)`.
- The section lists this group's own invitations (any status) with
  send/resend, revoke, and edit-role actions, each a small HTMX form
  matching the existing panel's interaction style (`hx-post` +
  `outerHTML` swap of the panel).

New view `AccessGroupInvitationView` (or methods folded into
`AccessGroupDetailView`, consistent with how `post_add_member`/
`post_remove_member` already live there) handles create/send/resend/revoke/
edit-role, all scoped to `level >= 5` on that specific group.

### 5b. Global Invitation List — superuser-only, bare invites

New `AccessInvitationListView` (`/access/invitations/`), gated on
`request.user.is_superuser` (403 otherwise — this is the one place in the
feature that is not resource-level RBAC, matching the requirement that
"invite with no group" is a platform-level action, not a resource-admin
one). Shows every `AccessInvitation` across the system — group-attached and
bare — with email, name hints, group/role (or "—" for bare), status,
invited_by, created/sent/expires/accepted timestamps, and the same send/
resend/revoke/edit actions as §5a (edit also allows attaching/changing the
group+role, not just the role, since a bare invite can be upgraded to a
group invite here, and vice versa by clearing the group).

A "+ Invite User" button on this page opens a small form: email + optional
name/org hints, group optional (a `<select>` of all `AccessGroup`s — only
reachable here since this page is already superuser-gated) + role (required
only if a group is picked). Uses the same `create_or_update_invitation`
helper.

## 6. Send / resend / revoke / edit

- **Send** (manual button, both entry points): generates a fresh `token`
  (`secrets.token_urlsafe(32)`), sets `sent_at = now()`, `expires_at =
  now() + timedelta(days=14)`, status → `sent`, sends the email (see §7).
  Available on `pending`, `expired`, and `sent` (re-send) invitations.
- **Resend**: identical action to "send" — same code path, works on `sent`
  (just resends the link) and `expired` (also resets the clock and flips
  back to `sent`).
- **Revoke**: sets status → `revoked`. A revoked invitation's token no
  longer resolves (checked explicitly in the accept/registration hook, not
  just by status display). No un-revoke; create a fresh invite instead.
- **Edit role/group**: allowed while status is `pending` or `sent` (not
  `accepted`/`expired`/`revoked`). Changing role never requires resending or
  regenerating the token — the invitation email never states the role (§2),
  so there is nothing in a previously-sent email that would go stale.
- **Expiry is computed lazily**: no cron/scheduled task. Any code path that
  reads an invitation's effective status (`accepted_at is None and
  expires_at is not None and expires_at < now()` → treat as expired for
  display and for accept-resolution purposes) computes it on the fly; a
  small helper `effective_status(invitation)` centralizes this so the list
  view, the panel, and the acceptance hook agree. (The stored `status` field
  is lazily flipped to `expired` the next time the row is touched/viewed, so
  it doesn't go stale forever in the DB, but nothing depends on that having
  already happened.)

## 7. Invitation email

New helper `pipes/access/helpers/notify.py:send_invitation_email(request,
invitation)`, following the existing non-blocking,
try/except-wrapped pattern (`pipes/catalog/helpers/public_approval_email.py`,
`pipes/catalog/helpers/notify.py`): builds a registration URL embedding the
invitation's `token` (e.g. `/accounts/register/?invite=<token>`, or a
dedicated `/accounts/invite/<token>/` landing route that pre-fills and
redirects into whichever registration flow is active), renders a plain-text/
HTML template with the group name (if any) and inviter's name — never the
role — and sends via `send_mail`/`EmailMessage`. A send failure is logged and
returns `False`; the calling view surfaces a non-fatal flash message
("Invitation created, but the email failed to send — try resending") rather
than failing the whole request.

The registration landing page, when reached with a valid, non-expired,
non-revoked invitation token, pre-fills `email` (locked/read-only — the
invitation is for that address) and `first_name`/`last_name`/`organization`
(editable hints) on the existing `RegistrationForm`/Cognito sign-up form.
Which concrete form/flow is used still depends on `PIPES_AUTH_BACKEND` —
invitations don't add a third registration path, just a prefill.

### 7a. Invite token matching an existing inactive `User` (internal backend only)

`RegistrationForm.clean_email` unconditionally rejects registration for
**any** existing `User` row with that email, active or not — so an invitee
who already self-registered once (internal backend) but never clicked their
original activation link would hit "An account with this email address
already exists" on the pre-filled form, a dead end. (This case only arises
for the internal backend: Cognito's own `UsernameExistsException` plus
`CognitoAuthBackend`'s auto-provision means there's no equivalent
Django-side inactive row to collide with in that flow.)

The invite-landing route therefore checks, before rendering
`RegisterView`'s form: does a `User` with this email already exist (active
or not)? If it exists and is **inactive**, instead of rendering the
registration form it renders a new, narrow "resend activation" screen (one
button, no fields — the email is already fixed) that:

- regenerates and re-sends the activation email (reusing
  `RegisterView._send_activation_email`'s logic against the existing user,
  not creating a new one),
- tells the invitee to check their email, consistent with the existing
  activation-link UX (`ActivateView`, `activation-email-*` templates).

This is additive — a new, narrowly-scoped "resend activation" action — and
deliberately does **not** touch `RegistrationForm.clean_email` or any other
shared registration validation, since that check is relied on elsewhere to
prevent duplicate accounts. If it exists and is **active**, the invite link
is simply invalid for registration purposes (this shouldn't normally
happen, since §5's create-time check already rejects inviting an
already-active email, but an account could become active *after* the
invite was sent) — the landing page should just say "You already have a
PIPES account — please log in" and link to login. If no `User` exists at
all, the ordinary pre-filled `RegisterView` path from §7 applies unchanged.

Acceptance (§8, `apply_invitations_for_user`) is unaffected by this —
whichever path activates the existing `User` (a fresh click of the
re-sent activation link → `ActivateView`), the invitation(s) resolve
exactly the same way once `is_active` flips to `True`.

## 8. Acceptance — resolving invitations into real memberships

No inactive `User` is pre-created (§3). Acceptance is resolved at the moment
a `User` row for that email actually becomes usable, which differs by
backend:

- **Internal backend**: `ActivateView.get` (`pipes/accounts/views/
  ActivateView.py`), right after `user.is_active = True; user.save()`.
- **Cognito backend**: `CognitoRegisterConfirmView.form_valid`
  (`pipes/accounts/views/cognito/RegisterConfirmView.py`), right after the
  `User.objects.create_user(...)` block inside its `transaction.atomic()`.
  (The *auto-provision* branch in `CognitoAuthBackend.authenticate` — first
  login with no prior Django row — also needs the same hook, since Cognito
  users can reach PIPES that way without ever going through
  `RegisterConfirmView`, e.g. if they registered directly in a Cognito-hosted
  UI outside PIPES.)

Both call a single shared helper, `pipes/access/helpers/invitations.py:
apply_invitations_for_user(user)`:

```python
def apply_invitations_for_user(user):
    """Finds every non-expired, non-revoked, unaccepted AccessInvitation
    matching user.email (case-insensitive), creates the corresponding
    GroupMembership for each one that has a group (get_or_create, so a
    membership added manually in the interim isn't duplicated or clobbered),
    and marks each invitation accepted. Bare (group=None) invitations are
    simply marked accepted with no membership side effect — they existed
    only to get the person registered. Expired invitations found here are
    left as expired, not silently accepted just because registration
    happened to occur later; the admin must resend first."""
```

This keeps the two backends' views thin (one call each) and the actual
multi-invitation fan-out logic (§2's "apply all of them") in one tested
place.

## 9. RBAC summary

| Action | Who |
|---|---|
| Invite to a specific group | Resource-admin on that group (`level >= 5`, same as `post_add_member` today) |
| Invite with no group (bare) | Superuser only |
| View a group's own invitations | Same as viewing the group's Collaborators panel today (anyone with `level > 0`, matching `AccessGroupDetailView.get`'s existing gate) — though send/resend/revoke/edit stay Admin-gated |
| View the global invitation list | Superuser only |
| Send / resend / revoke / edit role on a group invitation | Resource-admin on that group |
| Send / resend / revoke / edit (incl. attach/change group) on any invitation, via the global list | Superuser |
| Accept (register) | The invitee themselves, via the emailed link — no auth required to view the registration page, matching today's open registration |

## 10. Consequences / touch points

- New app-level model `AccessInvitation` in `pipes/access/models.py` +
  migration.
- New `pipes/access/helpers/invitations.py` (`create_or_update_invitation`,
  `effective_status`, `apply_invitations_for_user`) and `pipes/access/
  helpers/notify.py` (`send_invitation_email`).
- `AccessGroupDetailView` gains invitation create/send/resend/revoke/edit
  methods (or a small sibling view class) + a new "Invitations" partial
  template alongside `group-membership-panel.html`.
- New `AccessInvitationListView` + template, superuser-gated, new URL
  `access/invitations/` (no `myproject_`/`mycatalog_` variants — this is a
  single global page, not per-section, consistent with it being
  superuser-only).
- New registration-landing route that accepts `?invite=<token>` (or
  `/accounts/invite/<token>/`) and pre-fills the existing registration
  form(s); no new registration mechanism, except for:
- New "resend activation" screen/action (§7a) for the one case where the
  invited email matches an existing inactive `User` (internal backend
  only) — reuses `RegisterView._send_activation_email`'s logic against the
  existing user; does not touch `RegistrationForm.clean_email`.
- `ActivateView.get` and `CognitoRegisterConfirmView.form_valid` each gain a
  one-line call to `apply_invitations_for_user(user)`.
- `CognitoAuthBackend.authenticate`'s auto-provision branch gains the same
  call, for the direct-Cognito-signup edge case.
- New ADR documenting this (`docs/ADRs/0027-access-invitation.md`), added to
  the ADR table in `docs/claude/04-adrs-table.md`, and a short mention added
  to `docs/claude/02-project-structures.md`'s `access`/`accounts` sections.
- Email templates: `access-invitation-email-subject.txt` / `-body.txt` (or
  `.html`, matching whichever convention `activation-email-*` uses).

## 11. Left to the builder

- Exact template/HTMX markup for the "Invitations" section (should visually
  match the existing membership table's style).
- Exact URL shape for the invite-acceptance landing page
  (`?invite=` query param vs. `/accounts/invite/<token>/` path) — either
  satisfies the design; pick whichever composes more simply with the
  existing `RegisterView`/Cognito views.
- Whether `AccessInvitation.token` uses `secrets.token_urlsafe` directly or
  a Django signer — either is fine; `secrets.token_urlsafe` stored directly
  is simplest and consistent with `APIKeyModel`'s own raw-secret approach.
- Test coverage plan (unit tests per helper, view tests per entry point,
  and at least one end-to-end "invite → register → membership exists" test
  per backend) — left to the implementation plan, not this design.
