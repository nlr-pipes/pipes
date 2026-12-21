# ADR 0039 — Catalog Master Self-Submission with Public Pre-Approval

**Date:** 2026-12-01
**Updated:** 2026-12-01, 2026-12-02, 2026-12-09, 2026-12-10, 2026-12-14, 2026-12-21
**Status:** Accepted

---

## Context

`CatalogItemAddView` (`catalog_item_add`, reached from the catalog's own Manage page) requires
Admin (level 5) on the `Catalog` (ADR 0029 §7) and is the only route into a catalog before this
ADR. An entity owner who wants their model or dataset reviewed by a catalog has to ask an Admin to
add it — the owner's own Editor+ access to the master (ADR 0029 §4, §7) carries no weight on the
catalog side of that decision.

Separately, a Curator's only way to make a curated item public is `approve_public`
(ADR 0023), which requires `status='published'` and a fresh, POST-only Publication
Disclaimers agreement (ADR 0023 §2–§3) — the checkbox is never persisted, and must be ticked
again by whoever approves, even re-curating an already-public item.

This ADR adds a second, distinct entry point to putting a master into a catalog — self-service by
the master's own owner — and an optional public pre-approval that an owner can attach to that
submission, so a record that reaches Published unchanged can go public without asking the
curator to re-agree to something the owner already disclaimed.

---

## Decision

### 1. A second entry point to `lifecycle.add_to_catalog`

`CatalogMasterSubmitToCatalogView` (`pipes/catalog/views/CatalogMasterSubmitToCatalogView.py`,
POST-only, `LoginRequiredMixin`) is reached from the master page at
`catalog/models/master/<entity_pk>/submit/` and `catalog/datasets/master/<entity_pk>/submit/`
(`mycatalog_model_master_submit` / `mycatalog_dataset_master_submit`), following the same
`{kind}`-kwarg pattern as `CatalogMasterDeleteView`.

Its permission model is independent of catalog-Admin status, and distinct from
`CatalogItemAddView`'s (ADR 0029 §7):

- `user_can_edit_master(request.user, entity)` — Editor+ on the `Entity` (ADR 0029 §4), the same
  gate "Edit master version" already uses; it returns `False` for a retired (`is_active=False`)
  master, so a retired master offers no Submit action, matching Edit.
- The target catalog must resolve inside `get_submittable_catalogs(request.user)`
  (`pipes/catalog/helpers/utils.py`): a catalog the user holds a role on (a binding on the
  `Catalog`, one of its `CatalogGroup`s or its `CatalogUngroupedScope`), or every catalog for a
  superuser. A catalog that is only public does not qualify. It is looked up with
  `get_object_or_404(get_submittable_catalogs(request.user), pk=request.POST['catalog_id'])`, so a
  catalog outside that set 404s, never trusting the posted id past that check.
- `pre_approve_public` applies only to a public catalog: the view ignores it for a private one.
  For a public one it also requires `agree_publication_disclaimer=1` in the same POST (ADR 0023 §3).

Both views call the same `lifecycle.add_to_catalog(catalog, entity, user, ...)` (ADR 0029 §3) and
produce the same outcome, a `CatalogItem` at Uncurated. `CatalogItemAddView` is unchanged:
catalog Admins still add any master they can see from the catalog's own Manage page, with no
pre-approval option. The two views give two independent routes to the same lifecycle call, gated
by two independent permissions — an owner's Editor+ role on their own master, or an Admin role on
the target catalog.

A `TransitionError` from `add_to_catalog` (a retired master, or an entity already in that catalog)
becomes a `messages.error` rather than a 500 or a duplicate row. Both success and error redirect to
the master page, not the new `CatalogItem`'s own page — see §4.

### 2. Four new `CatalogItem` fields: a pre-approval, not an approval

`CatalogItem` gains:

| Field | Type | Meaning |
|---|---|---|
| `pre_approved_public` | Bool, default `False` | An unresolved pre-approval made at submission. Cleared at the item's first `curate()` call, whatever the outcome. |
| `pre_approved_fingerprint` | Char(64), blank | Fingerprint of the exact metadata the submitter agreed to publish — the pending copy's fingerprint at submission time (`metadata_fingerprint`, ADR 0029 §1). |
| `pre_approved_by` | FK `User`, null, `SET_NULL` | The submitter who agreed to the Publication Disclaimers, carried forward so an unchanged auto-publish attributes `published_by` to the person who made that judgment, not to whichever curator happens to click Publish Curated Version, possibly much later. |
| `pre_approved_at` | DateTime, null | When the submitter agreed. |

`add_to_catalog(catalog, entity, user, pre_approve_public=False)` sets all four, plus a second
history line ("Pre-approved for public pending curation"), when the submitter ticks the
pre-approval checkbox; otherwise they stay at their defaults, identical to today's
`CatalogItemAddView` outcome. `pre_approval_unchanged(item)` is `True` exactly when
`pre_approved_public` is set and the pending copy's current fingerprint still equals
`pre_approved_fingerprint` — the same comparison `curate()` makes, exposed to the item page's
display context so a curator sees the answer before they act on it.

An item is never simultaneously `pre_approved_public` and `approved_public`: the former only ever
exists before an item's first curation, and `approved_public` is only ever reached by a curation
call, which always clears `pre_approved_public` in the same transaction (§3).

### 3. `curate()`'s three-way branch

`curate(item, user, comment='', agree_publication_disclaimer=False,
confirm_pending_changes=False)` runs a new branch, checked before the existing
already-`approved_public` re-approval branch (the two are mutually exclusive per §2), with three
outcomes:

1. **Unchanged** (`pre_approval_unchanged(item)` is `True`): the submitter's own agreement
   stands, because it covers exactly this content. `approved_public = True`, `published_by =
   item.pre_approved_by` (the submitter, not the acting curator), `published_at = now()`. History:
   "Approved Public set (pre-approved at submission)".
2. **Changed, both confirmed** (`confirm_pending_changes` and `agree_publication_disclaimer` both
   true): a new judgment call on content nobody pre-approved, so the person making it answers for
   it. `approved_public = True`, `published_by = user` (the acting curator). History: "Approved
   Public set (changes confirmed publishable)".
3. **Changed, not both confirmed**: curation proceeds to Published as normal; nothing is
   published. History: "Pre-approval not applied: record changed during curation".

All three clear `pre_approved_public`, `pre_approved_fingerprint`, `pre_approved_by` and
`pre_approved_at`, so the item carries no pre-approval state past its first curation — the
permanent record from then on is the history line and, in the first two outcomes,
`published_by`/`published_at`. The status move to Published happens in every case
regardless of this branch's outcome, exactly like the existing already-`approved_public`
re-curation branch: a pre-approval can delay going public, but never blocks curation itself. A
curator pulling in a changed master before ever curating a pre-approved item (`lifecycle.pull_in`)
resets `pending_fingerprint`/`pending_metadata` to the new master but leaves
`pre_approved_fingerprint` pointing at the originally-submitted content, so
`pre_approval_unchanged` correctly reads `False` and outcome 3 applies — pre-approval never
survives onto content the submitter never saw.

`CatalogItemActionView._apply` reads `confirm_pending_changes` from POST the same way it already
reads `agree_publication_disclaimer`, and forwards both to `curate()`. The existing approval email
trigger in `CatalogItemActionView.post()` (any `curate` action that returns `approved_public=True`)
fires for both new auto-publish outcomes without any change — it already keys off the result, not
the path that produced it.

### 4. The stated exception to ADR 0023 §3, and why it's bounded

ADR 0023 §3 states the Publication Disclaimers agreement is "POST-only... never persisted... must
be checked fresh on every approval." `pre_approved_by`/`pre_approved_at` are the one deliberate,
scoped exception: a submitter's agreement is persisted, but only as `pre_approved_fingerprint`'s
companion, and it is void — never read, never reused — the instant
`metadata_fingerprint(item.pending_metadata)` stops matching that fingerprint. Nothing is ever
published on an agreement that doesn't match its content byte-for-byte: the fingerprint comparison
in outcome 1 above is the only thing that makes the persisted agreement meaningful, and any edit to
the pending copy (by a curator, or a pull-in of a changed master) invalidates it before a human
ever revisits the question. ADR 0023 §2's invariant, `approved_public=True ⇒
status='published'`, keeps holding unchanged: `pre_approved_public` only ever resolves inside
`curate()`, at the exact moment `status` moves to `published`.

### 5. Master page UI

`CatalogMasterDetailView` computes, only when `can_edit` is `True` (the same gate "Edit master
version" uses, so a retired master computes neither):

```python
eligible_catalogs = get_submittable_catalogs(user).exclude(
    pk__in=CatalogItem.objects.filter(entity=entity).values('catalog_id')
).order_by('name')
```

a `submit_url`, `catalog_groups` (each eligible catalog's pk as a string to its `CatalogGroup`
list, `{'pk', 'name'}`) and `publish_catalogs` (a list of `{'pk', 'name', 'is_public',
'description', 'groups'}`, embedded with `json_script`). `eligible_catalogs` comes from
`get_submittable_catalogs(user)` minus the catalogs that already hold the entity. The master page's
Actions menu (ADR 0029 §9) has a "Publish to Catalog" item next to "Edit master version", opening
a large, scrollable modal driven by Alpine.js:

1. **Catalog** — a `<select>` of the eligible catalogs, each option labelled with its name
   and Public or Private, so a long list scrolls inside the dropdown. A Private or Public badge
   beside the step title shows the chosen catalog's visibility.
2. **Group (optional)** — always shown; a `<select>` of the chosen catalog's `CatalogGroup`s,
   disabled until a catalog is chosen, ungrouped by default, reset when the catalog changes.
3. **Visibility** — always shown (a hint before a catalog is chosen; a note for a private
   catalog, whose item is published as Private); for a public catalog, two radios named
   `pre_approve_public`: "Private" (`0`, default; "Catalog access required", a Curator can make
   it public later on request) and "Public" (`1`; "Everyone on the internet", published as public
   once curation is complete, and re-curation is needed if the record is changed after curation).
   Choosing Public shows the organisation/licence warning and an `agree_publication_disclaimer`
   checkbox for the Publication Disclaimers; the Submit button stays disabled until it is ticked,
   and the view refuses a pre-approval posted without it (nothing is created). A private catalog posts no `pre_approve_public`
   field.

An intro line with an info icon states that submitting starts a curation review and that the
config is published to the catalog automatically once curation is complete.

The blue first-step button reads "Review email" and opens step 2 of the modal (ADR 0044: the submission confirmation as it will be sent, the Cc contacts box, one box per curator; Back returns to step 1); the final button there reads "Submit for Publication to Catalog" with a paper-plane icon. Review email stays disabled until a catalog is chosen. The chosen
`group_id`, when given, is looked up as `catalog.groups.get(pk=group_id)`, scoped to the
already-resolved catalog, so a group belonging to a different catalog 404s like an invalid
`catalog_id`. An item published with no group lands ungrouped (`group=None`), as
`CatalogItemAddView` produces by default.

### 6. The redirect target: a deliberate correction, not an oversight

The view redirects to the master page on both success and error, never to the new `CatalogItem`'s
own detail page. The original design redirected a successful submission straight to the new item.
That breaks for the common case this feature exists to serve: a submitter who can only *see* the
target catalog — public, or a role no higher than Viewer — holds no RBAC binding on it. ADR 0029
§8's status-only visibility rule (`status_visible_items`,
`pipes/catalog/helpers/visibility.py`) requires an actual binding on the catalog, its group, or its
ungrouped scope to see an in-progress item with no live copy yet; mere catalog visibility or
`Entity` ownership of the master doesn't satisfy it. A submitter in that position would get a 404
on their own successful submission. Loosening that shared, security-relevant visibility rule to
accommodate one redirect was out of scope and not a decision to make unilaterally for this feature,
so the fix redirects to the master page instead, which always renders for an `Entity`-bound
submitter — they simply don't see the new catalog's chip there until they gain a role on that
catalog or the item gets a live copy.

---

## Consequences

- **Two independent routes into a catalog.** A master enters a catalog through `CatalogItemAddView`
  (catalog Admin, picks any master they can see) or through `CatalogMasterSubmitToCatalogView`
  (Editor+ owner of the master, picks any catalog in `get_submittable_catalogs`, that is, one they hold a
  role on, even Viewer). Self-submission needs only Editor+ on the
  master's own `Entity` (ADR 0029 §4) — no Admin role on the target catalog (ADR 0029 §7) — so an
  owner never has to ask a catalog Admin to add it.
- **The risk is bounded on both sides.** A self-submitted item starts at Uncurated, the
  same state `CatalogItemAddView` produces, and is visible to RBAC-bound viewers of that catalog
  only as status-only (ADR 0029 §8) until a Curator reviews it — the submitter gains no new
  visibility into the catalog by submitting, and no catalog gains content before a Curator sees it.
  And it can never become public without a disclaimer agreement tied to the exact published
  content: either the submitter's own (void the moment the content changes, §4) or the curator's
  own fresh one (ADR 0023 §3).
- **Pre-approval visibility is scoped to the item's own curation page**, for this iteration — it
  surfaces nothing on the Manage page's card grid or curation overview, so a curator sees it only
  once they open the item. A queue-level badge (so a curator triaging several Uncurated
  items can see which will auto-publish before opening them) is a small additive change, deferred
  until it proves necessary.
- **No new email-sending code, but the existing trigger fires automatically on auto-publish.**
  Submission itself sends no email: the manual "Send curation reminder" button (ADR 0024) is the
  only mechanism for telling curators about waiting items, and nothing here adds another. The
  existing approval-email trigger in `CatalogItemActionView.post()` (any `curate` action whose
  result has `approved_public=True`) fires automatically on both new auto-publish outcomes (§3) the
  moment a curator's ordinary Publish Curated Version click resolves the pre-approval — it already
  keys off the result, not the path that produced it, so the unchanged and changed-and-confirmed
  outcomes both send the same confirmation email `approve_public` sends today, with no new code to
  trigger it.
- **`CatalogItemAddView` is unchanged**, in behavior and permission. The two entry points to
  `add_to_catalog` coexist without either affecting the other.

---

## Related

- ADR 0023 — Public approval flag with terms agreement gate (§2's invariant and §3's "never
  persisted" rule, and its one stated exception here)
- ADR 0024 — Catalog Curator email notification (the only email a waiting submission relies on)
- ADR 0029 — Per-catalog item versioning and curation workflow (§3's `add_to_catalog`, §4's
  Editor+ master-edit gate, §7's permission table, §8's visibility rules)

## Addendum: verification checkbox and notifications

Choosing Public pre-approval also requires the verification checkbox (`verified_org_license`, ADR 0023 addendum) next to the Publication Disclaimers checkbox; the view refuses a pre-approval posted without both. A successful submission sends the emails of ADR 0043 (submitter and contacts; curators).
