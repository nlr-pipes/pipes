# ADR 0044 — Notification Preview and Recipient Control

**Date:** 2026-12-21
**Updated:** 2026-12-22
**Status:** Accepted

---

## Context

Several buttons send email (publish to a catalog, add items, approve for public release, publish a
curated version, the curation reminder, invitations; ADR 0023, 0024, 0027, 0043). The user cannot see
what will be sent or to whom. Dev and stage deployments can hold copies of production data, so every
contact, author and curator address in them can belong to a real person outside the team, while real
delivery (SES) has to stay on so the email features can be tested.

## Decision

### 1. Setting and the recipient rule
`PIPES_ENVIRONMENT` is `local`, `dev`, `stage` or `prod` (default `local`). It is the only setting; who may
be emailed follows from it and from the acting user (`plan.py:recipient_mode(user)`):

| Environment | Acting user | Mode | What is emailed |
|---|---|---|---|
| `prod` | anyone | `all` | every recipient in the plan; every box is ticked and disabled, nobody can withhold anyone |
| `local`, `dev`, `stage` (or any other value) | active superuser | `choose` | only the addresses the superuser ticks; every box starts unticked |
| `local`, `dev`, `stage` (or any other value) | anyone else | `none` | nobody: no notification email is sent, even where SES is set up and enabled |

The one exception is an `unrestricted` plan (`EmailPlan.unrestricted`, used only by the access invitation): it is emailed to everyone in it in every environment (`plan.py:plan_mode`).

An unknown or empty `PIPES_ENVIRONMENT` is treated as not prod, so a typo can never email real people.
Tests run as `prod`; tests of the other rules override it.

### 2. Two ways to choose recipients
- **Preview modal** (Approve for Public Release, Publish Curated Version, the curation reminder, invitations): step 1 is
  the button's own form; its button asks the server for a preview (`preview=1` on the action URL). Step 2 shows
  the environment label, Subject, To and Cc with checkboxes, and the body as the recipient will see it (HTML in an
  `iframe srcdoc`, text in a `<pre>`), with Back and Confirm. Confirm posts the real action with the ticked
  addresses as `recipients`. `email-preview.js` also supports an in-form variant (`data-email-preview`) that no
  page uses at present.
- **One step with notification controls** (Publish to Catalog, Add selected items): no preview. The form ends with
  a note, and a superuser also sees the collapsible "Notification controls (Superuser only)" block with the
  recipient boxes.

### 3. One plan
Each email has a `build_*` function returning an `EmailPlan` (`pipes/notification/helpers/plan.py`:
subject, body, To and Cc `RecipientGroup`s). One `send_plans(plans, selection, user)` applies the mode and the
selection and sends. Preview and send use the same plans. The server decides: in `all` mode it ignores
the posted selection and uses the full plan; in `choose` mode it keeps only posted addresses that are in
the rebuilt plan, plus groups marked `fixed` (the admin Cc on Add Items, which never makes a message alone);
in `none` mode it sends nothing. A disabled checkbox is not posted, which is why `all` mode and fixed groups
are decided by the server. If nobody is left, nothing is sent and the action still succeeds. Preview endpoints check the action's own
permission and never write.

### 4. Per button
| Button | Boxes in `choose` mode (a superuser outside prod) |
|---|---|
| Publish to Catalog | no preview step (the modal stays one step) and a closing note naming the two emails. Two emails: the confirmation (To the submitter, Cc the item contacts) and the curation request (To the curators). `all`: everyone is emailed. `choose`: only a superuser's ticks. `none`: no email, the submission still succeeds. A superuser (in any environment) also sees a collapsible "Notification controls (Superuser only)" section below the note with a Confirmation card (submitter To, contacts Cc) and a Curation request card (the curators of the chosen catalog and group or ungrouped scope); every box is unticked in `choose` mode and ticked and disabled in `all` mode. Nobody else sees the section |
| Add selected items | one step, no preview; the panel ends with a note that each item's contacts will be notified. One email per added item, To all of that item's contacts, the acting admin Cc'd; contacts of different items never share an email. A superuser (any environment) sees the "Notification controls (Superuser only)" block with the contacts listed under each ticked item; each box is scoped to its item (posted `e<entity pk>\|<address>`, `RecipientGroup.scope`), so the same person ticked under one item is not emailed for the other and is two emails when ticked under both. The server rebuilds the plans and decides by `recipient_mode`. `choose`: unticked, only ticks are emailed. `all`: ticked and locked. `none`: nobody is emailed and the items are still added |
| Approve for Public Release, Publish Curated Version | approver ticked; curators, submitter, contacts unticked. Publish Curated Version has a step 2 only when the result is public (`lifecycle.will_be_public`) |
| Curation reminder | keeps the preview step with its own layout (`notification/curation/_reminder_preview.html`): a Curators column with one box per curator, and an Email column whose To line follows the ticked boxes and which shows the one shared message (the total of waiting items is in the header); all ticked curators are in one message's To line; unticked in `choose` mode, ticked and locked in `all`, and in `none` a notice says nobody is emailed and Send is disabled |
| Invitations | keeps the preview modal with its own layout (`notification/invitation/_invitation_preview.html`): a heading (Send or Resend the invitation to <address>, with what the link does), a facts panel (invitee, the group and role they join, how long the link is valid), a one-line notice that depends on the rule, then the Email card with a To box and the subject and body. An invitation is the exception to the rule of §1: its plan is `unrestricted`, so the invitee is emailed in every environment (local, dev, stage and prod), by any user who may send it, because the address was typed on purpose and not read from stored, possibly copied, data. The invitee's box is ticked and locked, the notice says so, and a posted selection changes nothing. The buttons carry only a short title (`Send invitation` or `Resend invitation`); the explanation is in the preview |

### 5. The shared modal and the buttons that use it
The Approve for Public Release and Publish Curated Version buttons sit outside the form they submit, and the
invitation Send buttons sit in small forms of their own. `data-ep-form` (a form id) or `data-ep-self` (the
button's own form) plus `data-ep-action` make `email-preview.js` (`notification/static/js/`) post the form with `preview=1` and show the
answer in the shared `#email-preview-modal`; 204 means there is no email to review (a private result, or a
form error the real action will report) and the form is submitted straight away, except Approve for Public
Release, which always shows the modal for its confirmation. `lifecycle.will_be_public` and `lifecycle.curate`
share one pre-approval rule (`_pre_approval_outcome`), so a preview that says "no email" cannot be followed by
a public publish.

### 6. Preview safety and consistency
- The preview body is rendered email text and is always escaped again (`|force_escape`) in the `<pre>` and in the
  sandboxed `<iframe srcdoc>`, because the plain-text templates are autoescape-off and carry user-set names.
- A preview refuses what the action refuses (a retired master, a master already in the catalog, a pre-approval
  without both boxes): 400 with the message, shown in the modal's error box.
- A box exists per address, but the same address ticked in two boxes is one choice: the page keeps equal
  addresses in step and the server matches by address, so what the preview shows is what is sent.
- An in-form preview submits only from step 2, clears its body (and so its ticks) when it returns to step 1, and
  disables its buttons after the first submit.
- Unticking Resend still rotates the invitation token, so a link sent earlier stops working.

## Deployment
Set `PIPES_ENVIRONMENT` to `dev`, `stage` or `prod` in each deployment. Prod emails everyone; the others email
only what a superuser ticks. There is no switch that turns emails on for ordinary users outside prod.
The activation and password-reset emails of `pipes/accounts` are outside this ADR; they go to the person acting
on their own account and are not affected by the environment.

## Consequences
- The senders are split into builders and one shared sender. The `send_*` functions of ADR 0043 are
  replaced by `build_*` and `send_plans`.
- On dev and stage only a superuser decides who is emailed; there is no allow-list and no SES switch-off.
