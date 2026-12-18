# Notification app — design

**Status:** approved by the user in conversation (2026-12-16). Size: small change (pure move + one rename + one shared wrapper).

## Intent
Notification code is spread over `access` and `catalog`. Collect it in a new `pipes/notification` Django app so email sending has one home, with clear module names (CLAUDE.md §8: helpers live in `helpers/`).

## Goals
- New app `pipes.notification` registered in `INSTALLED_APPS`, no models, no migrations.
- Move the sending helpers and the email templates into it; update every import, test and doc.
- Behavior of every email (recipients, subject, body, BCC, never-raises) is unchanged.

## Non-goals / anti-goals
- `AccessInvitation` and its table stay in `access`; no model or migration changes (user decision).
- Views, URL names and UI partials do not move. No new notification types, no in-app notifications.
- A refactor that changes any email's content or send behavior is a failure.

## Approaches considered
1. **Move everything** (model, views, templates): rejected. Views are pages of the catalog Manage / access screens (permission checks, HTMX fragments); moving them splits one screen across apps and creates import cycles. Model move needs a deployed-DB migration for no gain.
2. **Move helpers + email templates only** (chosen): views stay and call `notification.helpers`; dependency runs one way.
3. Move helpers only: leaves email templates scattered across `access` and `catalog`.

## Design
```
pipes/notification/
  apps.py
  helpers/
    recipients.py       # resolve_curator_notifications, curators_for_resource (public name),
                        # section_qualifying_count, section_count; NotifyItem/CuratorNotification
    curation.py         # curation reminder email: context build + send
    public_approval.py  # public approval email
    invitation.py       # send_invitation_email
    sender.py           # shared wrapper: try/except, log, return bool (never raises)
  templates/notification/emails/   # subject/body templates of the three emails
  tests/                           # moved notify / public-approval-email / invitation-email tests
```
- Source modules: `catalog/helpers/notify.py`, `catalog/helpers/public_approval_email.py`, `access/helpers/notify.py`. They are deleted after the move.
- `access/helpers/invitations.py` stays (lifecycle of the model). Its `send_invitation` (only marks SENT, sends nothing) is renamed `mark_invitation_sent`; callers updated.
- `sender.py` replaces the try/except-log-return-bool block repeated in the three senders.
- Dependencies: `catalog`/`access` views import `notification.helpers`; `notification` imports `access`, `catalog`, `family` models/helpers. Nothing imports back at module level.
- Docs updated: CLAUDE.md structure tree, `docs/claude/02-project-structures.md`, ADRs 0023, 0024, 0027 (with `**Updated:**` date), ADR table if wording changes.

## Left to the builder
Exact function names inside the new modules beyond those above; how to split shared context building between `curation.py` and `public_approval.py`; test file placement details. Verify with `docker compose exec app python manage.py test pipes.notification pipes.access pipes.catalog pipes.accounts --settings pipes.settings.local`.
