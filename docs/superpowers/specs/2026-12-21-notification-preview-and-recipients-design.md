# Notification preview and recipient control: design

**Date:** 2026-12-21
**Status:** Draft for approval (builder check done; the author's calls are in section 6a)
**Related:** ADR 0042 (notification app), ADR 0043 (catalog intake notifications), ADR 0023 (public approval), ADR 0024 (curation reminder), ADR 0027 (access invitation)

## 1. Intent and why

PIPES sends email from several buttons. Today the user clicks and the emails go out, to people they cannot see
and cannot change. Two things are wanted:

1. **Prod:** the user sees exactly what will be sent (subject, To, CC, body) and confirms. Recipients are fixed.
2. **Dev and stage on AWS:** these databases can be copies of production data, so every contact, author and
   curator address in them can be a real person outside the development team. The tester decides, per
   recipient group, who is emailed. Nobody except the tester (where the tester is already part of the
   email) is emailed by default. Real delivery through SES stays on, because the email features have to be
   tested.

The user decided against an allow-list and against disabling SES outside prod. The checkboxes are the
control. The testers are the PIPES team, so the design guards against accidents, not against a determined
person who ticks a box.

## 2. Goals, non-goals, anti-goals

**Goals**
- A two-step modal on every email-sending button: step 1 is today's form, step 2 is a preview of the real
  email with recipient checkboxes, then Confirm or Back.
- The preview is built by the same code that sends, so preview and email cannot disagree.
- Two environment variables: `PIPES_ENVIRONMENT` and `PIPES_NOTIFICATION_CONTROLLED`.
- The server enforces the rules. The page only shows them.

**Non-goals**
- No allow-list, no free-typed extra addresses, no SES switch-off.
- No change to what any email says or who it is addressed to by design (ADRs 0023, 0024, 0027, 0043 stay the
  source), except where this document says so.
- The account-activation and password-reset emails are not touched.

**Anti-goals (a failure even if it works)**
- A preview that shows one set of recipients while the send uses another.
- A request built by hand that sends to people the page would not offer.
- In prod, a user able to remove a recipient.

## 3. Settings

| Variable | Values | Meaning |
|---|---|---|
| `PIPES_ENVIRONMENT` | `local`, `dev`, `stage`, `prod` | Names the deployment. The preview step shows it as a small label. It does not change who is emailed. |
| `PIPES_NOTIFICATION_CONTROLLED` | `true` / `false` (case-insensitive) | `true`: every recipient box is enabled and starts unticked, except the ones section 5 names as ticked by default (the approver, the invitee). `false`: every box is ticked and disabled; the user can only preview and confirm. |

- **Unset or unreadable value of `PIPES_NOTIFICATION_CONTROLLED` behaves as `true`** (the builder's call, the safe
  side: a forgotten setting never forces emails on).
- Read once in `pipes/settings/base.py`, exposed as `settings.PIPES_ENVIRONMENT` and
  `settings.PIPES_NOTIFICATION_CONTROLLED`.
- Intended values: prod `false`; dev and stage `true`; local either (so both modes can be tried; the local
  `.eml` backend still writes the files).

## 4. The two-step modal

Step 1 is the existing form of the button. Its primary button asks the server for a preview. Step 2 shows:

```
Review the email                                  [STAGE]
To:  [x] you (admin@dev.com)
CC:  [ ] contacts: a@x.org, b@x.org
Subject: [PIPES] Submitted to Grid Solutions Catalog: NLR ATB
+----------------------------------------------------+
| (the email body, as the recipient will see it)     |
+----------------------------------------------------+
                         [Back]   [Confirm and ...]
```

- **Back** returns to step 1 with the values still filled in.
- **Confirm** posts the real action with the ticked recipients.
- In `false` mode the boxes are ticked and disabled and the page says recipients are fixed.
- The body preview is the real rendered email, shown in a bordered frame (HTML emails are rendered inside an
  iframe `srcdoc` so their inline styles do not touch the page; plain-text emails in a monospace block).

## 5. Per button

Rule for the clicker: wherever the person who clicked is already in the email by design, they stay in it. Every
other recipient group is a checkbox. If nobody is left to receive an email, nothing is sent.

| Button | Email(s) | Preview step | Boxes in `true` mode |
|---|---|---|---|
| **Publish to Catalog** (Submit for Publication to Catalog) | submission confirmation (To the submitter, who is the clicker; CC the contacts); curation request (To the catalog and group curators) | Full preview of the confirmation only. Below it a list of the curators who would get the curation request, with no body preview. | Submitter in To is fixed. CC contacts: one box, unticked. Curators: one box each, unticked, untick-only. |
| **Add selected items** (Add Items panel; replaces "Add and notify contacts"; "Add without notifying" is removed) | one digest per contact, To the contact, CC the acting admin | One contact's digest, with a "Preview as" dropdown to switch contacts. | One box per contact, unticked, each showing how many items it covers. Unticking all sends nothing. |
| **Send curation reminder email** (per group or ungrouped section) | one email per curator listing their waiting items | Same pattern as Add Items: a "Preview as" dropdown and a full body, which replaces today's short preview. | One box per curator, unticked. |
| **Invite** (catalog Collaborators panels; access group page; superuser invitations list) | access invitation, To the invitee | The invitation with its link. | Invitee box, **ticked by default** (the user typed the address on purpose). Unticking creates the invitation and shows the invite link to copy; no email. |
| **Approve for Public Release** | approval email: To the approver and the curators, CC the submitter and the contacts | Full email. | Approver: ticked by default (the clicker). Curators: one box each, unticked. Submitter and contacts: unticked. |
| **Publish Curated Version** | the approval email, only when the result is public (an already-public item kept public with both boxes ticked, or a pre-approval applied) | A step 2 only when an email would be sent. Otherwise the click publishes at once, as today. | Same as Approve for Public Release. |

In `false` (prod) mode all of the boxes above are ticked and disabled, including the invitee box.

**Publish Curated Version.** Whether the item will be public depends on the form as typed. The server decides
this in a dry run of the form (no save): the same pre-approval check and the same two checkboxes that the real
publish uses. If the dry run says "no email", Confirm is skipped. The final server action recomputes it, so a
preview that said "no email" can never send one.

## 6. Constraints

- **Server-authoritative.** A disabled checkbox is not posted. The server reads
  `PIPES_NOTIFICATION_CONTROLLED` itself: in `false` mode it ignores the posted selection and uses the full
  recipient list; in `true` mode it accepts only addresses that are in the plan it builds, so a posted extra
  address is ignored.
- **One plan.** Each email has a "build" function returning an email plan (subject, body, To groups, CC
  groups, who each address is) and one shared "send" function that applies the selection and the mode, then
  sends. Preview and send both use the plan. This replaces the current build-and-send senders.
- **No addresses the page did not offer.** Recipients come only from the roles and metadata the emails
  already use.
- **Failure rule unchanged.** A failed send is logged and never blocks the action (ADR 0042 §3).
- **No Bcc**, one message per recipient except where ADR 0043 already specifies one shared message.
- **Existing rules stay:** curators must be active and have an address; a recipient is never listed twice
  (case-insensitive).
- **Confirmation modals follow the project rule** (centered Bootstrap modal). Square corners. The existing
  confirm modals (for example Approve for Public Release) become step 2, they are not stacked on top.
- Preview endpoints must check the same permission as the action they preview and must never write.

## 6a. Calls made while writing this design (marked as the author's, open to correction)

1. **Shape of a plan.** A plan is one email: subject, body (HTML and text), and recipient groups for To and CC
   (each group: label, addresses, whether it is fixed). Publish to Catalog builds two plans (the submission
   confirmation and the curation request); both go through the same send function and the same selection rules.
2. **Curation request in prod.** All curators are ticked and the request goes to all of them, as today. In
   `true` mode only the ticked curators are in its To line (still one message, ADR 0043).
3. **Clicker.** Publish to Catalog: the submitter is fixed in To. Add selected items: the acting admin is fixed
   in CC. Approve for Public Release and Publish Curated Version: the approver is a box, ticked by default. In
   `false` mode every box is ticked and disabled.
4. **Selection key.** A selection is a set of lower-case addresses. At Confirm the server rebuilds the plan and
   keeps only posted addresses that are still in it; the rest are dropped silently. The success message lists
   who was emailed (or says nobody was).
5. **Publish Curated Version dry run.** A pure decision function ("will this publish end with the item
   public?") is shared by the preview and `lifecycle.curate`. It is not a rolled-back transaction. The final
   action recomputes it.
6. **Invites.** `mark_invitation_sent` still runs (it makes the token and expiry and sends nothing). When the
   invitee box is unticked, the invite link is shown in the success message after the redirect. No new field,
   no migration.
7. **Add Items.** The `notify=0` path and the "Add without notifying" button are removed; the view takes the
   selection instead. Unticking every contact adds the items and sends nothing.
8. **Tests.** The test settings run with `PIPES_NOTIFICATION_CONTROLLED=False` (everyone emailed, as the
   existing tests assume). New tests override it to `True` explicitly. An unset variable in a real run is
   `true`.
9. **ADR.** Number 0044 (0041 is unused).

## 7. Approaches considered

- **A. Server-built previews (chosen).** Each action has a preview mode on the server; step 1 posts with a
  preview flag and gets back the step-2 fragment; Confirm posts the real action. One shared plan feeds both.
  Trade-off: every sender is split into build and send.
- **B. Previews rendered into the page on load.** Rejected: many emails per page (Manage, item pages), stale
  after any change, rules duplicated in the template.
- **C. A JSON preview service and a JavaScript component.** Rejected: adds a front-end layer the Django pages
  do not use; no safer than A.

## 8. Order of work (the user's call)

1. Shared plan, send function, settings, preview partial and modal frame.
2. Publish to Catalog (pilot).
3. Add selected items.
4. Approve for Public Release and Publish Curated Version.
5. Curation reminder.
6. Invitations (all entry points).

An ADR (0044) records the decisions before code, per CLAUDE.md §4. ADRs 0023, 0024, 0027, 0042 and 0043 and
the structure docs are updated as each step lands.

## 9. Left to the builder

- Names of the plan types, endpoints and templates.
- The preview endpoint shape: a flag on the action URL or a sibling URL.
- The exact modal markup, and how the dropdown switches previews (HTMX or Alpine).
- Tests and the label styling of `PIPES_ENVIRONMENT`.
