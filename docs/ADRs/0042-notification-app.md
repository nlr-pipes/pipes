# ADR 0042 — Notification App

**Date:** 2026-12-16
**Updated:** 2026-12-18
**Status:** Accepted

---

## Context

PIPES sends email from several places, each written where it was first needed:

- `pipes/catalog/helpers/notify.py` resolves which curators are reminded about which items and sends
  the curation reminder (ADR 0024).
- `pipes/catalog/helpers/public_approval_email.py` sends the public-approval confirmation
  (ADR 0023) and imports a private function from the curation module to find its CC recipients.
- `pipes/access/helpers/notify.py` sends the access invitation email (ADR 0027).
- `pipes/accounts/views/internal/RegisterView.py` sends the account-activation email inline.

The three senders repeat one pattern (build context, render templates, send, catch every exception,
log, return a bool), the email templates are spread over `access/templates` and `catalog/templates`,
and a new notification type has no obvious home. Further notification requirements are expected.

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
  helpers/
    sender.py           # fail_safe: shared "never raises, logs, returns bool" decorator
    recipients.py       # who is notified: curators_for_resource, resolve_curator_notifications,
                        # section_qualifying_count, section_count
    curation.py         # curation reminder email (send_notification_email)
    public_approval.py  # public-approval email (send_public_approval_email)
    invitation.py       # invitation email (send_invitation_email)
    eml_backend.py      # local-development backend: one .eml file per message
  templatetags/email_tags.py       # email_value: email-safe rendering of nested metadata
  templates/notification/emails/   # subject and body templates of every email
  tests/
```

One module per notification type under `helpers/`; resolving recipients is separate from
rendering and sending. Email templates live under `templates/notification/emails/`, named
`<type>-subject.txt`, `<type>-body.txt` or `<type>.html`.

### 3. Sending contract

Every sender takes the request (for absolute URLs and the acting user) plus the object the
notification is about, and returns `True` only on a successful send. A failure anywhere (context
building, rendering, delivery) is logged and returns `False`; it never raises, so one failed
delivery cannot block a state transition or the remaining recipients. `fail_safe(describe)` in
`sender.py` implements this once; `describe` builds the log description from the call's arguments.

No notification email is blind-copied. Curators are emailed only while their account is active and
has an email address. The invitation email never carries the role.

### 4. Email HTML

Email HTML carries its styling inline: an email client loads no stylesheet and does not inherit fonts
into tables. `templatetags/email_tags.py:email_value` renders nested metadata (scalars, lists, dicts,
lists of dicts) as nested tables with bold, formatted keys; every cell sets the same font family and
size (12px; the header band uses 11px and 16px). The web pages keep `pipes_tags.nested_value`, which
depends on Bootstrap.

### 5. Local development

With `pipes.settings.local`, `EMAIL_BACKEND` is `helpers/eml_backend.py:EmlFileEmailBackend`: each
message is written to its own `.eml` file (`<timestamp>-<subject slug>-<id>.eml`) in
`settings.EMAIL_FILE_PATH` (`local-emails/` in the repository root, git-ignored), which Outlook opens
directly. Nothing is printed to the terminal; one INFO log line per message names the file, the
recipients and the subject, never the body. Tests use the in-memory backend.

### 6. Dependency direction

`notification` imports models and helpers from `access`, `catalog` and `family`. Those apps import
`notification.helpers` only inside views and other call sites, never from their models, so no
module-level cycle exists. `accounts` keeps calling `access.helpers.invitations` for invitation
acceptance.

### 7. Naming

`access.helpers.invitations.send_invitation`, which only marks an invitation as sent and sends no
email, is `mark_invitation_sent`. `curators_for_resource` is public because the approval email and
the curation reminder share it.

## Consequences

- A new notification type is one helper module, its templates and a call from the view that
  triggers it.
- Existing emails keep their recipients, subjects and bodies; ADRs 0023, 0024 and 0027 point to the
  new module paths and keep owning the behavior of their emails.
- `access` and `catalog` no longer contain email-sending modules.

## Open

Further notification requirements will be added to this ADR when they are decided. The
account-activation email (`accounts`) is not yet moved into the app.

## Related

ADR 0023 (public approval), ADR 0024 (curator email notification), ADR 0027 (access invitation),
ADR 0003 (authorization).
