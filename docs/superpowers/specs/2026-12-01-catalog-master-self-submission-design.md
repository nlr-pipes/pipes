# Design: Self-service catalog submission with public pre-approval

**Date:** 2026-12-01
**Status:** Approved, implemented

## Intent and why

Today only a catalog Admin can put a master into a catalog (`CatalogItemAddView`, reached
from the catalog's own Manage page). An entity owner who wants their model or dataset in a
catalog has to ask an Admin to add it. This adds a self-service path: from the master page
itself, an owner submits their own master into any catalog they can at least see (a public
catalog, or a private one they hold any RBAC role on), creating a new `CatalogItem` at
Curation Required — the same outcome `add_to_catalog` already produces today.

Alongside that, the owner can pre-approve the submission for public release, agreeing to the
Publication Disclaimers up front. If a curator curates the record without changing it, it goes
public automatically — no further disclaimer click needed, since the content released is
exactly what was disclaimed. If the curator changes the record first, the pre-approval alone
can't cover content nobody agreed to publish, so curation proceeds normally but going public
needs the curator to confirm the changes are minor (or they're authorized to publish them) and
agree to the disclaimers themselves.

## Goals

- An Editor+ owner of a master can submit it to any catalog visible to them (public, or any
  RBAC-bound private catalog), without needing catalog-Admin rights there.
- The same submission can request public pre-approval, with the same disclaimer-agreement
  gate the curation page already uses.
- Pre-approval survives exactly as long as the submitted content does. Any change to the
  pending copy before it's first curated — a curator edit, or a pull-in of a changed master —
  invalidates it.
- Curating an unchanged pre-approved item makes it Approved Public with no further click.
- Curating a changed pre-approved item curates it normally; going public additionally requires
  the curator to confirm the changes are minor/authorized and agree to the disclaimers.

## Non-goals

- No catalog-group assignment at submission time (lands ungrouped; an Admin can move it into a
  group later, as today). **Amendment (post-implementation follow-up):** the submitter can now
  optionally choose one of the target catalog's existing `CatalogGroup`s in the same modal — a
  second `<select>`, disabled until a catalog is picked and repopulated by a small inline script
  from a per-catalog group list the view already has to compute. An item submitted with no group
  chosen still lands ungrouped exactly as before; this only adds the option, it doesn't change the
  default. See ADR 0039 §5 for the final shape.
- No new automatic email at submission. The existing manual "Send curation reminder" button
  already covers notifying curators of waiting items (ADR 0024); ADR 0029 §12 is explicit that
  there are no automatic emails.
- No change to the existing Admin-driven `CatalogItemAddView` flow or its permissions.
- No field-level granularity for "what changed" — a single content fingerprint, exactly like
  the one `pending_content_fingerprint` already uses for stale-form detection.

## Anti-goals

- A submission must never make anything public by itself. Public release only ever happens
  through the existing curation step, and only for content a human actually agreed to release.
- A curator must never be blocked from plainly curating (without going public) by an
  unresolved pre-approval. Pre-approval only ever gates the public flag, never the curation
  step itself.

## Constraints

- Reuses `pipes/catalog/helpers/lifecycle.py` as the only module that writes curation state
  (per its own module docstring) — no new parallel state-writing path.
- `approved_public=True ⇒ status='version_curated'` (ADR 0023 §2) must keep holding; pre-approval
  is a distinct, pending flag until the first curation resolves it one way or the other.
- The Publication Disclaimers checkbox is normally POST-only and never persisted (ADR 0023 §3,
  "must be checked fresh on every approval"). This design persists one exception to that rule:
  the submitter's agreement, tied to the exact fingerprint of what they agreed to publish. The
  moment that content changes, the persisted agreement is void — so nothing is ever published
  on an agreement that doesn't match its content byte-for-byte.

## Approach

There's one sensible way here: extend the two lifecycle functions that already do this work
(`add_to_catalog`, `curate`) with an optional pre-approval flag, rather than building a second
state machine. A from-scratch "submission request" model was considered and rejected — it would
duplicate `CatalogItem`'s own Curation Required state for no benefit, since a submission *is*
just `add_to_catalog` with one extra bit set.

For the UI, a Bootstrap modal on the master page (matching the existing Delete-master and the
catalog Manage page's "Add Items" picker) rather than a dedicated page: the form is one `<select>`
and one checkbox, well within what the codebase already does in a modal.

## Decided design

### Data model

Four new fields on `CatalogItem`:

| Field | Type | Meaning |
|---|---|---|
| `pre_approved_public` | Bool, default False | An unresolved pre-approval made at submission. Always cleared at the item's first `curate()` call, whatever the outcome. |
| `pre_approved_fingerprint` | Char(64), blank | Fingerprint of the exact metadata the submitter agreed to publish (the pending copy's fingerprint at submission time). |
| `pre_approved_by` | FK User, null, SET_NULL | The submitter who agreed to the Publication Disclaimers. Carried forward so an unchanged auto-publish can attribute `published_by` to the person who actually made that judgment, not to whichever curator happens to click Mark Version Curated, possibly much later. |
| `pre_approved_at` | DateTime, null | When the submitter agreed. |

All four are cleared together at the item's first `curate()` call, whatever the outcome — the
permanent record of the submission and its agreement lives in the history note from then on.

New migration in `pipes/catalog/migrations/`.

### Lifecycle (`pipes/catalog/helpers/lifecycle.py`)

`add_to_catalog(catalog, entity, user, pre_approve_public=False)`: unchanged except, when
`pre_approve_public` is True, also sets `pre_approved_public=True`,
`pre_approved_fingerprint=metadata_fingerprint(metadata)` (the same metadata it just copied into
`pending_metadata`), `pre_approved_by=user` and `pre_approved_at=timezone.now()`, and appends a
second history line, "Pre-approved for public pending curation", before the single save.

New helper `pre_approval_unchanged(item)`: `item.pre_approved_public and
metadata_fingerprint(item.pending_metadata) == item.pre_approved_fingerprint`. Used both by
`curate()` and by the item page's display/guidance context, so the curator sees the same answer
before clicking that `curate()` computes when they do.

`curate(item, user, comment='', agree_publication_disclaimer=False,
confirm_pending_changes=False)`: the existing `item.approved_public` re-approval branch is
unchanged (an item can't be both `approved_public` and `pre_approved_public` — the latter is only
ever set before an item's first curation, which is the only way `approved_public` is reached at
all). New branch, checked first:

```
if item.pre_approved_public:
    if pre_approval_unchanged(item):
        # The submitter's own agreement stands: it covers exactly this content.
        item.approved_public = True
        item.published_by = item.pre_approved_by
        item.published_at = timezone.now()
        append_history(... 'Approved Public set (pre-approved at submission)')
    elif confirm_pending_changes and agree_publication_disclaimer:
        # A new judgment call on changed content: the curator making it is the one
        # who answers for it, not the original submitter.
        item.approved_public = True
        item.published_by = user
        item.published_at = timezone.now()
        append_history(... 'Approved Public set (changes confirmed publishable)')
    else:
        append_history(... 'Pre-approval not applied: record changed during curation')
    item.pre_approved_public = False
    item.pre_approved_fingerprint = ''
    item.pre_approved_by = None
    item.pre_approved_at = None
```

Curation itself (the status move to Version Curated) always proceeds regardless of this branch's
outcome — only the public flag is conditional, exactly like the existing
already-`approved_public` re-curation branch. The approval email (below) still goes to whoever
actually clicked Mark Version Curated, as today's receipt that curation (and, here, publication)
happened — it does not change based on who `published_by` ends up being.

### Views and URLs

New `pipes/catalog/views/CatalogMasterSubmitToCatalogView.py`, POST-only, `LoginRequiredMixin`,
at `catalog/models/master/<entity_pk>/submit/` and `catalog/datasets/master/<entity_pk>/submit/`
(names `mycatalog_model_master_submit` / `mycatalog_dataset_master_submit`), following the exact
`{kind}`-kwarg pattern `CatalogMasterDeleteView` already uses.

- Permission: `user_can_edit_master(request.user, entity)` (Editor+ on the `Entity` — the same
  gate as "Edit master version"; it already returns False for a retired entity, so a retired
  master gets no submit action, matching Edit).
- `catalog = get_object_or_404(get_visible_catalogs(request.user), pk=request.POST['catalog_id'])`
  — a catalog outside what the user can see 404s exactly like other visibility-gated lookups in
  this app.
- `pre_approve_public = request.POST.get('pre_approve_public') == '1'`.
- Calls `lifecycle.add_to_catalog(catalog, entity, request.user, pre_approve_public=...)`;
  a `TransitionError` (retired entity, already in that catalog) becomes a `messages.error` and a
  redirect back to the master page.
- On success, redirects back to the master page too, with a success message noting the catalog
  and the pre-approval when requested — not to the new `CatalogItem`'s own page. A submitter with
  no RBAC binding on the target catalog (the common case: they only had public-or-viewer
  visibility, per the Goals above) cannot see a brand-new, live-copy-less item under ADR 0029 §8's
  status-only visibility rule, which requires an actual binding on the catalog/group/ungrouped
  scope, not just catalog visibility or entity ownership — redirecting there would 404 on the
  submitter's own successful submission. The master page always renders for them (they're
  Entity-bound), so that's the safe landing spot even though it means they don't see the new
  catalog chip there either until they gain a role on that catalog or the item gets a live copy.

### Master page (`CatalogMasterDetailView` / `catalog-master-detail.html`)

New context, computed only when `can_edit and entity.is_active` (else empty, matching how Edit
is already gated):

```python
eligible_catalogs = get_visible_catalogs(user).exclude(
    pk__in=CatalogItem.objects.filter(entity=entity).values('catalog_id')
).order_by('name')
```

New Actions-menu item, "Submit to Catalog" (`fa-upload`), next to "Edit master version", opening
`#submit-to-catalog-modal`:

- A `<select name="catalog_id">` of `eligible_catalogs`. The "Submit to Catalog" Actions-menu item
  and modal are both omitted entirely when `eligible_catalogs` is empty — there is no empty-state
  message.
- One checkbox, `pre_approve_public`, combining the request and the agreement in one tick —
  matching how `set_approved_public` already treats "agree" as the trigger: "Pre-approve this
  record for public once it's curated. I agree to the Publication Disclaimers." (same
  `{% url 'publication_disclaimers' %}` link pattern used everywhere else this checkbox appears).
- Cancel / Submit, posting to the new view.

### Curation page (`catalog-item-pending-block.html`, `curation-stepper.html`,
`lifecycle.whats_next`)

Inside the existing `#curation-form-actions` card, the current `{% if item.approved_public %}`
re-agree block gets a parallel branch (mutually exclusive, per the invariant above):

```
{% elif item.pre_approved_public %}
  {% if pre_approval_unchanged %}
    <!-- info note: this will also become Approved Public automatically -->
  {% else %}
    <!-- confirm_pending_changes checkbox + agree_publication_disclaimer checkbox,
         "leave either unchecked to curate without publishing" -->
  {% endif %}
{% endif %}
```

`pre_approval_unchanged` is added to `build_item_context` via the new lifecycle helper.
`CatalogItemActionView._apply` reads `confirm_pending_changes` from POST the same way it already
reads `agree`, and passes it through to `curate()`.

`lifecycle.whats_next()` gets one more line in both the Curation Required and In Curation
branches when `item.pre_approved_public`: before curation starts, a note that this submission was
pre-approved and will publish automatically if curated unchanged; once In Curation, the same
unchanged/changed split as above (curating as-is will also publish it, or the two boxes need
checking to keep it public after the curator's own edits).

Pre-approval status is surfaced only on the item's own curation page for this iteration, not on
the Manage page's card grid or curation overview — a curator sees it once they open the item.
A queue-level badge (so a curator triaging several Curation Required items can see which will
auto-publish before opening them) is deferred; it's a small additive change if it turns out to be
needed.

No new confirm modal for "Mark Version Curated" when it will also publish: the unchanged case is
exactly what the submitter already explicitly agreed to, and the changed case already requires
two explicit checkbox ticks right next to the button. A silent auto-publish on an *unedited,
already-agreed-to* record is the entire point of offering pre-approval; demanding one more click
here would defeat it.

No changes needed to `pipes/catalog/helpers/public_approval_email.py` or the email trigger in
`CatalogItemActionView` — it already fires whenever a `curate` action returns an item with
`approved_public=True`, which covers both new paths for free.

### Consequence to flag explicitly

This intentionally relaxes who can add a master to a catalog. Today that's catalog-Admin only
(ADR 0029 §7). After this, any Editor+ owner of a master can add it to a catalog they merely
view — including a private catalog they have no role above Viewer on. This was an explicit part
of the request ("a private one that the user has at least view access of"). The risk is bounded:
a submitted item is Curation Required, visible to RBAC-bound viewers of that catalog only as
status-only (ADR 0029 §8) until a Curator there reviews it, and it can never become public
without either the submitter's own disclaimer agreement (tied to unchanged content) or a
curator's.

### Documentation

- New ADR `docs/ADRs/0039-catalog-master-self-submission.md`, extending ADR 0029 §3/§7 (the new
  entry point and its distinct permission model) and ADR 0023 §3 (the one scoped, content-tied
  exception to "never persisted, always fresh").
- Update the ADR table (`docs/claude/04-adrs-table.md`) and the `catalog` entry in
  `docs/claude/02-project-modules.md`.

## Left to the builder

- Exact wording/icon choices beyond what's specified above.
- Test layout (which existing test modules the new lifecycle/view tests join vs. a new file).
- Whether the "Choose a catalog…" `<select>` groups public vs. private catalogs, or lists them
  flat — a minor presentation call.
