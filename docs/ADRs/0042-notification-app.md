# ADR 0042 — Notification App

**Date:** 2026-12-16
**Updated:** 2026-12-18, 2026-12-21, 2026-12-22
**Status:** Accepted

---

## Context

PIPES sends email for four purposes: the curation reminder (ADR 0024), the public-approval
confirmation (ADR 0023), the access invitation (ADR 0027) and the account activation (`accounts`).
Each belongs to a different app, yet they all follow one pattern (build context, render templates,
send, catch every exception, log, return a bool) and share one lookup of who the curators are. Without
a common home the sender code, the email templates and the "never raises" contract would be spread
over `access`, `catalog` and `accounts`, and a new notification type would have no obvious place.
Further notification requirements are expected.

## Decision

### 1. A `pipes.notification` app

`pipes/notification` is a Django app without models and without migrations. It owns how PIPES
builds and sends notifications. It is not the owner of the domain facts a notification is about:

- `AccessInvitation` and its lifecycle (`pipes/access/helpers/invitations.py`: create, update,
  mark sent, revoke, accept) stay in `access`. The model keeps its table `pipes_access_invitations`.
- Catalog curation state, public approval state and their views stay in `catalog`.
- Views, URL names and the UI partials that show notification controls (invitation panels,
  curation access bars) stay with the page they belong to. A view calls into
  `notification.helpers`.

### 2. Layout

```
pipes/notification/
  backends.py   # LocalFileEmailBackend: local-development backend, one .eml per message
  helpers/
    sender.py (fail_safe), curators.py (curators_for_resource), addresses.py,
    item_contacts.py, items.py          # used by more than one email
    intake/       submitted.py, curation_requested.py, added_by_admin.py   # ADR 0043
    approval/     public_approval.py                  # build_public_approval_plan (ADR 0044)
    curation/     recipients.py (resolve_curator_notifications, section_qualifying_count,
                  section_count), reminder.py (build_reminder_plans)
    invitation/   access_invitation.py                # build_invitation_plan (ADR 0044)
  templatetags/email_tags.py       # email_value: email-safe rendering of nested metadata
  templates/notification/<event>/  # subject and body templates, one folder per event
  tests/                           # mirrors helpers/
```

One package per event under `helpers/`, one module per email; resolving recipients is separate from
rendering and sending. Code used by more than one event is a module directly in `helpers/`. Email templates
live under `templates/notification/<event>/`, named `<email>-subject.txt`, `<email>-body.txt` or
`<email>.html`.

### 3. Sending contract

Every sender takes the request (for absolute URLs and the acting user) plus the object the
notification is about, and returns `True` only on a successful send. A failure anywhere (context
building, rendering, delivery) is logged and returns `False`; it never raises, so one failed
delivery cannot block a state transition or the remaining recipients. `fail_safe(describe)` in
`helpers/sender.py` implements this once; `describe` builds the log description from the call's arguments.

No notification email is blind-copied. Curators are emailed only while their account is active and
has an email address. The invitation email never carries the role.

### 4. Email HTML

Email HTML carries its styling inline: an email client loads no stylesheet and does not inherit fonts
into tables. `templatetags/email_tags.py:email_value` renders nested metadata (scalars, lists, dicts,
lists of dicts) as nested tables with bold, formatted keys; every cell sets the same font family and
size (12px; the header band uses 11px and 16px, the automatic-email note 10px). The web pages keep `pipes_tags.nested_value`, which
depends on Bootstrap.

### 5. Sender, sign-off and the automatic-email note

Every email, in `notification` and the two account emails (activation, password reset), is sent from
`DEFAULT_FROM_EMAIL` (display name `PIPES`), is signed "Thanks, The PIPES Team" (an email is an
automatic message from the system, not from a person, so it names the team and not a user), and ends
with one note set off from the sign-off: "This is an automatic email from PIPES. Please do not reply
to it. If you have any questions, contact the PIPES Team at `<PIPES_TEAM_EMAIL>`." With
`PIPES_TEAM_EMAIL` empty the address is left out. The note comes from `templatetags/email_tags.py`
(`auto_note_text`: a dashed rule and the sentence; `auto_note_html`: its own grey band under the card in
10px type, inline styles only), so the wording lives in one place. The curation reminder keeps its
"sent by <admin>" line, because a person asked for it, and is signed like the others.

### 6. Local development

With `pipes.settings.local`, `EMAIL_BACKEND` is `backends.py:LocalFileEmailBackend`: each
message is written to its own `.eml` file (`<timestamp>-<subject slug>-<id>.eml`) in
`settings.EMAIL_FILE_PATH` (`local-emails/` in the repository root, git-ignored), which Outlook opens
directly. Nothing is printed to the terminal; one INFO log line per message names the file, the
recipients and the subject, never the body. Tests use the in-memory backend.

### 7. Dependency direction

`notification` imports models and helpers from `access`, `catalog` and `family`. Those apps import
`notification.helpers` only inside views and other call sites, never from their models, so no
module-level cycle exists. `accounts` keeps calling `access.helpers.invitations` for invitation
acceptance.

### 8. Naming

`access.helpers.invitations.mark_invitation_sent` only marks an invitation as sent (new token, fresh
expiry) and sends no email; the email is built by `notification.helpers.invitation.access_invitation.build_invitation_plan` and sent through `plan.send_plans` by `access.helpers.invitations.deliver_invitation` (ADR 0044).
`curators_for_resource` is in `helpers/curators.py` because the approval email and the curation reminder share it.

## Consequences

- A new notification type is one helper module, its templates and a call from the view that
  triggers it.
- Existing emails keep their recipients, subjects and bodies; ADRs 0023, 0024 and 0027 point to the
  new module paths and keep owning the behavior of their emails.
- `access` and `catalog` no longer contain email-sending modules.

## Open

Further notification requirements will be added to this ADR when they are decided. The
account-activation email (`accounts/views/internal/RegisterView.py`) is not yet in the app.

## Related

ADR 0023 (public approval), ADR 0024 (curator email notification), ADR 0027 (access invitation),
ADR 0003 (authorization).
