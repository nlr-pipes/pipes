# Catalog Master Self-Submission Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let an Editor+ owner of a catalog master submit it, from the master page, to any catalog they can at least view — creating a Curation Required `CatalogItem` — with an option to pre-approve it for public release, which auto-applies at curation if the record goes through unchanged.

**Architecture:** Extends the existing `pipes/catalog/helpers/lifecycle.py` state machine (the only module allowed to write `CatalogItem` curation state) with an optional pre-approval path through `add_to_catalog` and `curate`, rather than a parallel model or workflow. A new POST-only view mirrors `CatalogMasterDeleteView`'s shape but with `user_can_edit_master` + catalog-visibility permission instead of catalog-Admin. UI additions reuse the existing modal and checkbox conventions (`catalog-item-public-warning.html`, the `agree_publication_disclaimer` checkbox, Bootstrap confirm modals).

**Tech Stack:** Django views/templates, Django TestCase, existing `pipes/catalog` helpers (`lifecycle.py`, `visibility.py`, `utils.py`, `fingerprint.py`).

**Spec:** `docs/superpowers/specs/2026-12-01-catalog-master-self-submission-design.md`

## Global Constraints

- `pipes/catalog/helpers/lifecycle.py` is the only module that writes `CatalogItem` curation state — all new state transitions live there, not in views.
- The invariant `approved_public=True ⇒ status='version_curated'` must hold after every new code path.
- The Publication Disclaimers agreement is normally POST-only and never persisted (ADR 0023 §3). The one exception here (`pre_approved_by`/`pre_approved_at`) is always tied to `pre_approved_fingerprint` and is voided — cleared, never reused — the instant the pending content no longer matches that fingerprint.
- Submission permission is `user_can_edit_master(user, entity)` (Editor+ on the `Entity`), independent of catalog-Admin status; the target catalog must be a member of `get_visible_catalogs(user)`.
- No new automatic emails. The existing trigger in `CatalogItemActionView.post()` (`action == 'curate' and result.approved_public`) must cover both new auto-publish paths without modification.
- Pre-approval status is visible only on the item's own curation page in this iteration — no Manage page or queue-level changes.
- A submitted item always lands ungrouped (`group=None`); no group picker in the new submission UI.
- `published_by`/`published_at` on auto-publish: the **unchanged** path attributes to `pre_approved_by` (the submitter); the **changed-and-confirmed** path attributes to the acting curator (`user`).

## Review Focus

- A curator pulls in a changed master (`lifecycle.pull_in`) before ever curating a pre-approved item — pre-approval must not survive onto content the submitter never saw, since `pull_in` resets `pending_fingerprint`/`pending_metadata` to the new master but leaves `pre_approved_fingerprint` pointing at the originally-submitted content.
- A user POSTs the submit form with a `catalog_id` for a catalog they cannot see (private, no RBAC binding, not public) — must 404 and create nothing, never trust the client-supplied id.
- At curate time, only one of the two required boxes is ticked (`confirm_pending_changes` without `agree_publication_disclaimer`, or vice versa) — must curate normally without publishing, never publish on a partial confirmation.
- Submitting a master already in the target catalog — must surface `lifecycle.TransitionError`'s "This item is already in the catalog." as a user message, never a 500 or a duplicate row.
- A retired (`is_active=False`) master — the Submit action must not be offered in the UI (empty `eligible_catalogs`/no `submit_url`, matching how Edit is already hidden), and a direct POST to the submit URL must still be rejected with 403, not silently accepted.

---

## Task 1: `CatalogItem` pre-approval fields and migration

**Files:**
- Modify: `pipes/catalog/models.py`
- Create: `pipes/catalog/migrations/0004_catalog_item_pre_approval.py`
- Test: `pipes/catalog/tests/test_lifecycle.py`

**Interfaces:**
- Produces: `CatalogItem.pre_approved_public` (bool, default False), `CatalogItem.pre_approved_fingerprint` (char(64), blank default ''), `CatalogItem.pre_approved_by` (FK `User`, null, `on_delete=SET_NULL`, `related_name='+'`), `CatalogItem.pre_approved_at` (nullable DateTime).

- [ ] **Step 1: Write the failing test**

```python
# in pipes/catalog/tests/test_lifecycle.py, new test on LifecycleTests
def test_catalog_item_has_pre_approval_fields_defaulting_empty(self):
    item = self.added()
    self.assertFalse(item.pre_approved_public)
    self.assertEqual(item.pre_approved_fingerprint, '')
    self.assertIsNone(item.pre_approved_by)
    self.assertIsNone(item.pre_approved_at)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_lifecycle.LifecycleTests.test_catalog_item_has_pre_approval_fields_defaulting_empty --settings pipes.settings.local`
Expected: FAIL with `AttributeError` (no such field).

- [ ] **Step 3: Add the four fields to `CatalogItem` in `pipes/catalog/models.py`**

Add directly below `published_at` (same FK style as `published_by`/`curated_by`): `pre_approved_public = models.BooleanField(default=False, verbose_name='Pre-Approved for Public')`, `pre_approved_fingerprint = models.CharField(max_length=64, blank=True, default='')`, `pre_approved_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+', verbose_name='Pre-Approved By')`, `pre_approved_at = models.DateTimeField(null=True, verbose_name='Pre-Approved At')`. One short comment above them is fine (why these persist the one exception to "never persisted" — see ADR 0023/0039); don't restate the field table from the spec.

- [ ] **Step 4: Generate and review the migration**

Run: `docker compose exec app python manage.py makemigrations catalog --settings pipes.settings.local`
Rename the generated file to `0004_catalog_item_pre_approval.py` if Django names it differently; confirm it only adds the four fields.

- [ ] **Step 5: Run test to verify it passes**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_lifecycle.LifecycleTests.test_catalog_item_has_pre_approval_fields_defaulting_empty --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add pipes/catalog/models.py pipes/catalog/migrations/0004_catalog_item_pre_approval.py pipes/catalog/tests/test_lifecycle.py
git commit -m "feat(catalog): add CatalogItem pre-approval fields"
```

---

## Task 2: Lifecycle — pre-approval on submission, auto-publish on curation

**Files:**
- Modify: `pipes/catalog/helpers/lifecycle.py`
- Test: `pipes/catalog/tests/test_lifecycle.py`

**Interfaces:**
- Consumes: Task 1's four fields; existing `metadata_fingerprint` (`pipes/catalog/helpers/fingerprint.py`), `append_history`, `_clear_public`, `S = CatalogItemStatus`.
- Produces: `add_to_catalog(catalog, entity, user, pre_approve_public=False)` (new optional kwarg); `pre_approval_unchanged(item) -> bool`; `curate(item, user, comment='', agree_publication_disclaimer=False, confirm_pending_changes=False)` (new optional kwarg); `whats_next(item, user)` returns an extra guidance line when `item.pre_approved_public`.

- [ ] **Step 1: Write the failing tests**

```python
# pipes/catalog/tests/test_lifecycle.py, new test class PreApprovalTests(TestCase)
# reuse setUp from LifecycleTests (copy or share via a mixin — builder's call)

def test_add_with_pre_approve_sets_fields_and_history(self):
    item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
    self.assertTrue(item.pre_approved_public)
    self.assertEqual(item.pre_approved_fingerprint, metadata_fingerprint(self.master_md))
    self.assertEqual(item.pre_approved_by, self.user)
    self.assertIsNotNone(item.pre_approved_at)
    self.assertIn('Pre-approved for public', self.last(item))

def test_add_without_pre_approve_leaves_fields_empty(self):
    item = self.added()
    self.assertFalse(item.pre_approved_public)
    self.assertIsNone(item.pre_approved_by)

def test_curate_unchanged_pre_approval_auto_publishes_attributed_to_submitter(self):
    item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
    item = lifecycle.start_curation(item, self.user)
    item = lifecycle.curate(item, self.user)
    self.assertTrue(item.approved_public)
    self.assertEqual(item.published_by, self.user)  # the submitter, here also the curator
    self.assertIsNotNone(item.published_at)
    self.assertFalse(item.pre_approved_public)
    self.assertEqual(item.pre_approved_fingerprint, '')
    self.assertIsNone(item.pre_approved_by)
    self.assertIsNone(item.pre_approved_at)
    assert_invariant(self, item)

def test_curate_changed_pre_approval_without_confirmation_does_not_publish(self):
    item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
    item = lifecycle.start_curation(item, self.user)
    item.pending_metadata = {**item.pending_metadata, 'description': 'curator edit'}
    item.save()
    item = lifecycle.curate(item, self.user)
    self.assertFalse(item.approved_public)
    self.assertFalse(item.pre_approved_public)
    self.assertIn('Pre-approval not applied', self.last(item))

def test_curate_changed_pre_approval_with_both_confirmations_publishes_as_curator(self):
    curator = make_user('other_curator')
    item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
    item = lifecycle.start_curation(item, self.user)
    item.pending_metadata = {**item.pending_metadata, 'description': 'curator edit'}
    item.save()
    item = lifecycle.curate(item, curator, agree_publication_disclaimer=True, confirm_pending_changes=True)
    self.assertTrue(item.approved_public)
    self.assertEqual(item.published_by, curator)

def test_curate_changed_pre_approval_with_only_one_confirmation_does_not_publish(self):
    item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
    item = lifecycle.start_curation(item, self.user)
    item.pending_metadata = {**item.pending_metadata, 'description': 'curator edit'}
    item.save()
    item = lifecycle.curate(item, self.user, confirm_pending_changes=True)  # no agree
    self.assertFalse(item.approved_public)

def test_pull_in_before_first_curate_invalidates_pre_approval(self):
    item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
    item = lifecycle.start_curation(item, self.user)
    self.edit_master()  # changes self.master.current_version.metadata
    item = lifecycle.pull_in(item, self.user)
    self.assertFalse(lifecycle.pre_approval_unchanged(item))
    item = lifecycle.curate(item, self.user)
    self.assertFalse(item.approved_public)

def test_pre_approval_unchanged_false_when_not_pre_approved(self):
    item = self.added()
    self.assertFalse(lifecycle.pre_approval_unchanged(item))
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_lifecycle --settings pipes.settings.local`
Expected: FAIL (`TypeError: add_to_catalog() got an unexpected keyword argument 'pre_approve_public'`, `AttributeError: module has no attribute 'pre_approval_unchanged'`, etc.)

- [ ] **Step 3: Implement in `pipes/catalog/helpers/lifecycle.py`**

Add `pre_approval_unchanged(item)`:
```python
def pre_approval_unchanged(item):
    """True when item.pre_approved_public is set and the pending copy still
    matches exactly what the submitter agreed to publish."""
    if not item.pre_approved_public:
        return False
    return metadata_fingerprint(item.pending_metadata) == item.pre_approved_fingerprint
```

Extend `add_to_catalog(catalog, entity, user, pre_approve_public=False)`: after building `item` and before `append_history(item, user, 'Added to catalog')`, when `pre_approve_public` is True also set `item.pre_approved_public = True`, `item.pre_approved_fingerprint = metadata_fingerprint(metadata)`, `item.pre_approved_by = user`, `item.pre_approved_at = timezone.now()`, and append a second history line `append_history(item, user, 'Pre-approved for public pending curation')` — still inside the same transaction, before the single `item.save()`.

Extend `curate(item, user, comment='', agree_publication_disclaimer=False, confirm_pending_changes=False)`: insert a new branch before the existing `if item.approved_public and not agree_publication_disclaimer:` branch (they're mutually exclusive per the model invariant, so `elif` is fine), computed using `pre_approval_unchanged(item)` evaluated **before** `item.pending_metadata` is cleared:

```python
if item.pre_approved_public:
    unchanged = pre_approval_unchanged(item)
    if unchanged:
        item.approved_public = True
        item.published_by = item.pre_approved_by
        item.published_at = timezone.now()
        append_history(item, user, 'Approved Public set (pre-approved at submission)')
    elif confirm_pending_changes and agree_publication_disclaimer:
        item.approved_public = True
        item.published_by = user
        item.published_at = timezone.now()
        append_history(item, user, 'Approved Public set (changes confirmed publishable)')
    else:
        append_history(item, user, 'Pre-approval not applied: record changed during curation')
    item.pre_approved_public = False
    item.pre_approved_fingerprint = ''
    item.pre_approved_by = None
    item.pre_approved_at = None
elif item.approved_public and not agree_publication_disclaimer:
    ...  # existing branch, unchanged
```
Place the `unchanged = pre_approval_unchanged(item)` call right at the top of `curate()`, before `item.live_metadata = item.pending_metadata` (which is what the existing code does first) — `pre_approval_unchanged` reads `item.pending_metadata`, which must still be the pre-clear value.

Extend `whats_next(item, user)`'s curator branch: in the `elif item.status == S.CURATION_REQUIRED` branch, when `item.pre_approved_public`, append one line to `requirements`: `'This submission was pre-approved for public. If it reaches Version Curated unchanged, it publishes automatically.'`. In the `elif item.status == S.IN_CURATION` branch, when `item.pre_approved_public`, append: `'This item was pre-approved for public by its submitter. Curating it unchanged will also make it public automatically.'` if `pre_approval_unchanged(item)` else `'This item was pre-approved for public, but you changed it during curation. Tick both boxes in the form to keep it public, or leave them unchecked to curate without publishing.'`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_lifecycle --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/helpers/lifecycle.py pipes/catalog/tests/test_lifecycle.py
git commit -m "feat(catalog): pre-approval survives submission and auto-publishes at curation"
```

---

## Task 3: `CatalogItemActionView` — plumb `confirm_pending_changes`; `CatalogItemDetailView` — show pre-approval state

**Files:**
- Modify: `pipes/catalog/views/CatalogItemActionView.py`
- Modify: `pipes/catalog/views/CatalogItemDetailView.py`
- Create: `pipes/catalog/tests/test_catalog_pre_approval_curation.py`

**Interfaces:**
- Consumes: Task 2's `curate(..., confirm_pending_changes=...)` and `pre_approval_unchanged(item)`.
- Produces: `CatalogItemActionView._apply` reads `request.POST.get('confirm_pending_changes') == '1'` and forwards it to `lifecycle.curate`. `build_item_context` adds `ctx['pre_approval_unchanged']` (bool) whenever `item.pre_approved_public`.

- [ ] **Step 1: Write the failing tests**

```python
# pipes/catalog/tests/test_catalog_pre_approval_curation.py
from django.test import TestCase
from django.urls import reverse

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.catalog.tests.factories import bind, make_catalog, make_master, make_roles, make_user

S = CatalogItemStatus


class PreApprovalCurationActionTests(TestCase):
    def setUp(self):
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        make_roles()
        self.owner = make_user('owner_pa')
        self.curator = make_user('curator_pa')
        self.catalog = make_catalog('Cat PA', admin=self.owner)
        bind(self.curator, self.catalog, 'Curator')
        self.master = make_master('m_pa', owner=self.owner)
        self.item = lifecycle.add_to_catalog(self.catalog, self.master, self.owner, pre_approve_public=True)
        lifecycle.start_curation(self.item, self.curator)
        self.item.refresh_from_db()
        self.url = reverse('catalog_item_action', kwargs={'pk': self.item.pk})
        self.client.force_login(self.curator)

    def post(self, **extra):
        item = CatalogItem.objects.get(pk=self.item.pk)
        data = {'action': 'curate', 'expected_status': item.status,
                'pending_fingerprint': item.pending_fingerprint,
                'pending_content_fingerprint': metadata_fingerprint(item.pending_metadata)}
        data.update(extra)
        return self.client.post(self.url, data)

    def test_curate_unchanged_pre_approved_item_publishes_without_any_checkbox(self):
        self.post()
        item = CatalogItem.objects.get(pk=self.item.pk)
        self.assertTrue(item.approved_public)
        self.assertEqual(item.published_by, self.owner)

    def test_curate_changed_item_with_both_boxes_publishes(self):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.pending_metadata = {**item.pending_metadata, 'description': 'edited'}
        item.save()
        self.post(confirm_pending_changes='1', agree_publication_disclaimer='1')
        item.refresh_from_db()
        self.assertTrue(item.approved_public)
        self.assertEqual(item.published_by, self.curator)

    def test_curate_changed_item_with_one_box_does_not_publish(self):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.pending_metadata = {**item.pending_metadata, 'description': 'edited'}
        item.save()
        self.post(confirm_pending_changes='1')
        item.refresh_from_db()
        self.assertFalse(item.approved_public)

    def test_item_detail_context_flags_unchanged_pre_approval(self):
        resp = self.client.get(reverse('mycatalog_model_detail', kwargs={'pk': self.item.pk}))
        self.assertTrue(resp.context['pre_approval_unchanged'])

    def test_item_detail_context_flags_changed_pre_approval(self):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.pending_metadata = {**item.pending_metadata, 'description': 'edited'}
        item.save()
        resp = self.client.get(reverse('mycatalog_model_detail', kwargs={'pk': self.item.pk}))
        self.assertFalse(resp.context['pre_approval_unchanged'])
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_pre_approval_curation --settings pipes.settings.local`
Expected: FAIL (`confirm_pending_changes` not forwarded, so the changed+both-boxes case doesn't publish; `pre_approval_unchanged` missing from context — `KeyError`).

- [ ] **Step 3: Implement**

In `pipes/catalog/views/CatalogItemActionView.py`, inside `_apply`, next to the existing `agree = post.get('agree_publication_disclaimer') == '1'` line, add `confirm_changes = post.get('confirm_pending_changes') == '1'`. In the `if action == 'curate':` branch, add the new kwarg: `return lifecycle.curate(fresh, user, comment, agree_publication_disclaimer=agree, confirm_pending_changes=confirm_changes, **kw)`.

In `pipes/catalog/views/CatalogItemDetailView.py`, inside `build_item_context`, in the existing block `if can_curate and item.has_pending:` (which already sets `ctx['pending_content_fingerprint']`), add: `if item.pre_approved_public: ctx['pre_approval_unchanged'] = pre_approval_unchanged(item)`. Import `pre_approval_unchanged` from `pipes.catalog.helpers.lifecycle` alongside the existing `blocked_actions, guidance_step_key, master_changed, stepper_steps, whats_next` import.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_pre_approval_curation --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/views/CatalogItemActionView.py pipes/catalog/views/CatalogItemDetailView.py pipes/catalog/tests/test_catalog_pre_approval_curation.py
git commit -m "feat(catalog): wire confirm_pending_changes into the curate action"
```

---

## Task 4: Pending-copy template — pre-approval banner and confirmation checkboxes

**Files:**
- Modify: `pipes/catalog/templates/partials/catalog-item-pending-block.html`
- Test: `pipes/catalog/tests/test_catalog_pre_approval_curation.py` (extend)

**Interfaces:**
- Consumes: `item.pre_approved_public`, `pre_approval_unchanged` (context var from Task 3), `item.approved_public` (existing).

- [ ] **Step 1: Write the failing tests**

```python
# add to PreApprovalCurationActionTests, or a small new TestCase in the same file

def test_pending_form_shows_auto_publish_note_when_unchanged(self):
    resp = self.client.get(reverse('mycatalog_model_detail', kwargs={'pk': self.item.pk}))
    self.assertContains(resp, 'become Approved Public automatically')
    self.assertNotContains(resp, 'name="confirm_pending_changes"')

def test_pending_form_shows_confirmation_checkboxes_when_changed(self):
    item = CatalogItem.objects.get(pk=self.item.pk)
    item.pending_metadata = {**item.pending_metadata, 'description': 'edited'}
    item.save()
    resp = self.client.get(reverse('mycatalog_model_detail', kwargs={'pk': self.item.pk}))
    self.assertContains(resp, 'name="confirm_pending_changes"')
    self.assertContains(resp, 'name="agree_publication_disclaimer"')
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_pre_approval_curation --settings pipes.settings.local`
Expected: FAIL (no such text/input in the rendered page yet).

- [ ] **Step 3: Implement in `pipes/catalog/templates/partials/catalog-item-pending-block.html`**

In the `#curation-form-actions` card body, change the existing:
```html
{% if item.approved_public %}
...existing re-agree block...
{% endif %}
```
to:
```html
{% if item.approved_public %}
...existing re-agree block, unchanged...
{% elif item.pre_approved_public %}
  {% if pre_approval_unchanged %}
  <div class="alert alert-info small mb-3">
    <i class="fa-solid fa-globe me-1"></i>This record was pre-approved for public by its submitter and hasn't changed. Marking it Version Curated will also become Approved Public automatically.
  </div>
  {% else %}
  {% include "partials/catalog-item-public-warning.html" %}
  <div class="form-check mb-2">
    <input class="form-check-input" type="checkbox" name="confirm_pending_changes" id="id_confirm_pending_changes" value="1">
    <label class="form-check-label small" for="id_confirm_pending_changes">I confirm the changes made during curation are minor, or that I have permission to publish these updates.</label>
  </div>
  <div class="form-check mb-3">
    <input class="form-check-input" type="checkbox" name="agree_publication_disclaimer" id="id_agree_curate_preapproved" value="1">
    <label class="form-check-label small" for="id_agree_curate_preapproved">I agree to the <a href="{% url 'publication_disclaimers' %}" target="_blank" rel="noopener noreferrer">Publication Disclaimers</a>, so this version becomes Approved Public. Leave either box unchecked to curate without making it public.</label>
  </div>
  {% endif %}
{% endif %}
```
Exact copy above is fixed by the spec's tone; keep it verbatim.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_pre_approval_curation --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/templates/partials/catalog-item-pending-block.html pipes/catalog/tests/test_catalog_pre_approval_curation.py
git commit -m "feat(catalog): show pre-approval state on the curation page"
```

---

## Task 5: `CatalogMasterSubmitToCatalogView`

**Files:**
- Create: `pipes/catalog/views/CatalogMasterSubmitToCatalogView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Test: `pipes/catalog/tests/test_catalog_master_submit_view.py`

**Interfaces:**
- Consumes: `user_can_edit_master` (`pipes.catalog.helpers.visibility`), `get_visible_catalogs` (`pipes.catalog.helpers.utils`), `lifecycle.add_to_catalog`, `lifecycle.TransitionError`.
- Produces: URL names `mycatalog_model_master_submit` / `mycatalog_dataset_master_submit`, POST-only, kwargs `entity_pk`, `kind` (via urls.py, same pattern as `CatalogMasterDeleteView`). On success, redirects back to the master page (see the amendment in Step 3 below — not the new `CatalogItem`'s detail page, which can 404 on a submitter with no RBAC binding on the target catalog).

> **Amendment (made during Task 5 execution):** the original plan text below redirected to the new item's detail page on success. The implementer correctly caught that this 404s for a submitter who can only *see* the target catalog (public, or viewer-level) without an actual RBAC *binding* on it — ADR 0029 §8's status-only visibility rule (`status_visible_items`, `pipes/catalog/helpers/visibility.py`) requires a binding on the catalog/group/ungrouped scope for a live-copy-less item, not mere catalog visibility or entity ownership. Rather than loosen that shared, security-relevant visibility rule to accommodate this one redirect (out of scope for this task and not a decision to make unilaterally), the fix is to redirect to the master page on success too, which always renders for an Entity-bound submitter. The code and test below are corrected to reflect this.

- [ ] **Step 1: Write the failing tests**

```python
# pipes/catalog/tests/test_catalog_master_submit_view.py
from django.test import TestCase
from django.urls import reverse

from pipes.catalog.models import CatalogItem
from pipes.catalog.tests.factories import bind, make_catalog, make_catalog_item, make_master, make_roles, make_user


def submit_url(entity, kind='model'):
    return reverse(f'mycatalog_{kind}_master_submit', kwargs={'entity_pk': entity.pk})


class SubmitToCatalogTests(TestCase):
    def setUp(self):
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        make_roles()
        self.owner = make_user('submit_owner')
        self.viewer = make_user('submit_viewer')
        self.master = make_master('submit_m1', owner=self.owner)
        self.public_catalog = make_catalog('Public Cat', is_public=True)
        self.private_catalog = make_catalog('Private Cat')
        bind(self.owner, self.private_catalog, 'Viewer')

    def test_editor_submits_to_public_catalog_creates_curation_required_item(self):
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master), {'catalog_id': self.public_catalog.pk})
        item = CatalogItem.objects.get(catalog=self.public_catalog, entity=self.master)
        self.assertEqual(item.status, 'curation_required')
        self.assertFalse(item.pre_approved_public)
        # Redirects to the master page, not the item page: a submitter with only
        # catalog-visibility (not an RBAC binding) on a public catalog cannot see a
        # brand-new, live-copy-less item under ADR 0029 §8's status-only visibility rule,
        # so the item page would 404 on their own successful submission.
        self.assertRedirects(resp, reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))

    def test_editor_submits_to_private_catalog_with_only_viewer_access(self):
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master), {'catalog_id': self.private_catalog.pk})
        self.assertTrue(CatalogItem.objects.filter(catalog=self.private_catalog, entity=self.master).exists())

    def test_submit_with_pre_approve_sets_pre_approved_fields(self):
        self.client.force_login(self.owner)
        self.client.post(submit_url(self.master),
                         {'catalog_id': self.public_catalog.pk, 'pre_approve_public': '1'})
        item = CatalogItem.objects.get(catalog=self.public_catalog, entity=self.master)
        self.assertTrue(item.pre_approved_public)
        self.assertEqual(item.pre_approved_by, self.owner)

    def test_non_editor_forbidden(self):
        viewer_only = make_user('viewer_only')
        bind(viewer_only, self.master, 'Viewer')
        self.client.force_login(viewer_only)
        resp = self.client.post(submit_url(self.master), {'catalog_id': self.public_catalog.pk})
        self.assertEqual(resp.status_code, 403)

    def test_catalog_user_cannot_see_404s_and_creates_nothing(self):
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master), {'catalog_id': self.private_catalog.pk + 999})
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(CatalogItem.objects.filter(entity=self.master).exists())

    def test_submit_to_catalog_already_holding_entity_shows_error(self):
        make_catalog_item(self.public_catalog, self.master)
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master), {'catalog_id': self.public_catalog.pk})
        self.assertRedirects(resp, reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
        self.assertEqual(CatalogItem.objects.filter(catalog=self.public_catalog, entity=self.master).count(), 1)

    def test_retired_master_forbidden(self):
        self.master.is_active = False
        self.master.save()
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master), {'catalog_id': self.public_catalog.pk})
        self.assertEqual(resp.status_code, 403)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_master_submit_view --settings pipes.settings.local`
Expected: FAIL (`NoReverseMatch`, no such URL name).

- [ ] **Step 3: Implement `pipes/catalog/views/CatalogMasterSubmitToCatalogView.py`**

Follow `CatalogMasterDeleteView`'s shape exactly (`LoginRequiredMixin`, `http_method_names = ['post', 'options']`, `post(self, request, entity_pk, kind, *args, **kwargs)`):

```python
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.lifecycle import TransitionError
from pipes.catalog.helpers.utils import get_visible_catalogs
from pipes.catalog.helpers.visibility import user_can_edit_master
from pipes.catalog.models import Catalog
from pipes.domain.models import Entity

MASTER_URL_NAMES = {
    'catalog_model': 'mycatalog_model_master',
    'catalog_dataset': 'mycatalog_dataset_master',
}
DETAIL_URL_NAMES = {
    'catalog_model': 'mycatalog_model_detail',
    'catalog_dataset': 'mycatalog_dataset_detail',
}


class CatalogMasterSubmitToCatalogView(LoginRequiredMixin, View):
    """An Editor+ owner submits their own master into any catalog visible to
    them (public, or any RBAC-bound private catalog) — self-service, distinct
    from the catalog-Admin-only CatalogItemAddView (ADR 0039)."""

    http_method_names = ['post', 'options']

    def post(self, request, entity_pk, kind, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=entity_pk, kind=kind)
        if not user_can_edit_master(request.user, entity):
            raise PermissionDenied
        catalog = get_object_or_404(get_visible_catalogs(request.user),
                                    pk=request.POST.get('catalog_id'))
        pre_approve_public = request.POST.get('pre_approve_public') == '1'

        try:
            item = lifecycle.add_to_catalog(
                catalog, entity, request.user, pre_approve_public=pre_approve_public)
        except TransitionError as exc:
            messages.error(request, exc.message)
            return redirect(reverse(MASTER_URL_NAMES[kind], kwargs={'entity_pk': entity.pk}))

        messages.success(
            request,
            f'Submitted to {catalog.name}.'
            + (' Pre-approved for public once curated.' if pre_approve_public else ''))
        return redirect(reverse(MASTER_URL_NAMES[kind], kwargs={'entity_pk': entity.pk}))
```

Note `get_object_or_404(get_visible_catalogs(request.user), pk=...)` 404s both for a nonexistent pk and for a real catalog outside the user's visibility, matching this app's existing visibility-gated lookup style. Both success and error now redirect to the same place (the master page) — see the amendment above. `DETAIL_URL_NAMES` is accordingly unused and should not be added to the view at all (don't define it).

- [ ] **Step 4: Register the view**

Add `from .CatalogMasterSubmitToCatalogView import CatalogMasterSubmitToCatalogView` to `pipes/catalog/views/__init__.py` next to the other `CatalogMaster*` imports.

Add to `pipes/catalog/urls.py`: import `CatalogMasterSubmitToCatalogView` in the `from .views import (...)` block next to `CatalogMasterDeleteView`; add two routes right after the existing `mycatalog_model_master_delete` / `mycatalog_dataset_master_delete` lines:
```python
path('catalog/models/master/<int:entity_pk>/submit/', CatalogMasterSubmitToCatalogView.as_view(), {'kind': 'catalog_model'}, name='mycatalog_model_master_submit'),
...
path('catalog/datasets/master/<int:entity_pk>/submit/', CatalogMasterSubmitToCatalogView.as_view(), {'kind': 'catalog_dataset'}, name='mycatalog_dataset_master_submit'),
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_master_submit_view --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add pipes/catalog/views/CatalogMasterSubmitToCatalogView.py pipes/catalog/views/__init__.py pipes/catalog/urls.py pipes/catalog/tests/test_catalog_master_submit_view.py
git commit -m "feat(catalog): self-service master submission to a visible catalog"
```

---

## Task 6: Master page — eligible catalogs context, Submit modal

**Files:**
- Modify: `pipes/catalog/views/CatalogMasterDetailView.py`
- Modify: `pipes/catalog/templates/catalog-master-detail.html`
- Test: `pipes/catalog/tests/test_catalog_master_submit_view.py` (extend)

**Interfaces:**
- Consumes: `get_visible_catalogs` (Task 5's import), Task 5's `mycatalog_model_master_submit` / `mycatalog_dataset_master_submit` URL names.
- Produces: `CatalogMasterDetailView`'s context gains `submit_url` and `eligible_catalogs` (queryset of `Catalog`, ordered by name), both present only when `can_edit` is True; otherwise `submit_url` is `None` and `eligible_catalogs` is empty.

- [ ] **Step 1: Write the failing tests**

```python
# add to pipes/catalog/tests/test_catalog_master_submit_view.py

def test_master_page_offers_catalogs_not_already_holding_the_entity(self):
    already_in = make_catalog('Already In', is_public=True)
    make_catalog_item(already_in, self.master)
    self.client.force_login(self.owner)
    resp = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
    names = [c.name for c in resp.context['eligible_catalogs']]
    self.assertIn('Public Cat', names)
    self.assertNotIn('Already In', names)
    self.assertEqual(resp.context['submit_url'], submit_url(self.master))

def test_master_page_hides_submit_for_non_editor(self):
    viewer_only = make_user('viewer_only2')
    bind(viewer_only, self.master, 'Viewer')
    bind(viewer_only, self.public_catalog, 'Viewer')
    self.client.force_login(viewer_only)
    resp = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
    self.assertIsNone(resp.context['submit_url'])
    self.assertFalse(resp.context['eligible_catalogs'])

def test_master_page_renders_submit_modal_with_eligible_catalog_option(self):
    self.client.force_login(self.owner)
    resp = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
    self.assertContains(resp, 'Submit to Catalog')
    self.assertContains(resp, 'Public Cat')

def test_master_page_hides_submit_for_retired_master(self):
    self.master.is_active = False
    self.master.save()
    self.client.force_login(self.owner)
    resp = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
    self.assertIsNone(resp.context['submit_url'])
    self.assertFalse(resp.context['eligible_catalogs'])
    self.assertNotContains(resp, 'Submit to Catalog')
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_master_submit_view --settings pipes.settings.local`
Expected: FAIL (`KeyError: 'eligible_catalogs'` / missing "Submit to Catalog" text).

- [ ] **Step 3: Implement**

In `pipes/catalog/views/CatalogMasterDetailView.py`, import `get_visible_catalogs` from `pipes.catalog.helpers.utils`. In the `ctx = {...}` block (or right after, matching how `can_delete`/`has_copies` are added further down inside `if can_see_content:` — but `can_edit` is already computed before that block, so compute these next to it):

```python
can_edit = ctx['can_edit']
if can_edit:
    submit_url = reverse(f'mycatalog_{"model" if kind == "catalog_model" else "dataset"}_master_submit', kwargs={'entity_pk': entity.pk})
    eligible_catalogs = get_visible_catalogs(user).exclude(
        pk__in=CatalogItem.objects.filter(entity=entity).values('catalog_id')
    ).order_by('name')
else:
    submit_url = None
    eligible_catalogs = Catalog.objects.none()
ctx['submit_url'] = submit_url
ctx['eligible_catalogs'] = eligible_catalogs
```
Use the existing `MASTER_URL_NAMES`-style dict instead of the inline conditional above if that reads more consistently with the rest of the file — builder's call; either is fine as long as it reuses the real URL names from Task 5 (`mycatalog_model_master_submit` / `mycatalog_dataset_master_submit`), not a guessed name.

In `pipes/catalog/templates/catalog-master-detail.html`:
- Add to the Actions dropdown (inside the `{% if can_edit %}` block, next to "Edit master version"):
```html
{% if eligible_catalogs %}
<li><button type="button" class="dropdown-item py-1" data-bs-toggle="modal" data-bs-target="#submit-to-catalog-modal"><i class="fa-solid fa-upload me-2 fa-sm"></i>Submit to Catalog</button></li>
{% endif %}
```
- Add the modal (outside the dropdown, alongside the existing `#deleteModal`):
```html
{% if can_edit and eligible_catalogs %}
<div class="modal fade" id="submit-to-catalog-modal" tabindex="-1" aria-hidden="true">
  <div class="modal-dialog modal-dialog-centered">
    <div class="modal-content">
      <form method="post" action="{{ submit_url }}">
        {% csrf_token %}
        <div class="modal-header">
          <h6 class="modal-title fw-semibold"><i class="fa-solid fa-upload me-2"></i>Submit to Catalog</h6>
          <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
        </div>
        <div class="modal-body small">
          <p class="mb-2">Add <strong>{{ display_name }}</strong> to a catalog you can see, as a new <strong>Curation Required</strong> item. A catalog Curator reviews it before anyone else sees it.</p>
          <label for="id_submit_catalog" class="form-label small mb-1">Catalog</label>
          <select name="catalog_id" id="id_submit_catalog" class="form-select form-select-sm mb-3" required>
            <option value="">Choose a catalog…</option>
            {% for catalog in eligible_catalogs %}
            <option value="{{ catalog.pk }}">{{ catalog.name }}{% if catalog.is_public %} (Public){% endif %}</option>
            {% endfor %}
          </select>
          <div class="form-check">
            <input class="form-check-input" type="checkbox" name="pre_approve_public" id="id_pre_approve_public" value="1">
            <label class="form-check-label" for="id_pre_approve_public">Pre-approve this record for public once it's curated. I agree to the <a href="{% url 'publication_disclaimers' %}" target="_blank" rel="noopener noreferrer">Publication Disclaimers</a>.</label>
          </div>
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">Cancel</button>
          <button type="submit" class="btn catalog-btn-primary btn-sm">Submit</button>
        </div>
      </form>
    </div>
  </div>
</div>
{% endif %}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_master_submit_view --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/views/CatalogMasterDetailView.py pipes/catalog/templates/catalog-master-detail.html pipes/catalog/tests/test_catalog_master_submit_view.py
git commit -m "feat(catalog): Submit to Catalog action on the master page"
```

---

## Task 7: ADR 0039 and documentation updates

**Files:**
- Create: `docs/ADRs/0039-catalog-master-self-submission.md`
- Modify: `docs/claude/04-adrs-table.md`
- Modify: `docs/claude/02-project-modules.md`

**Interfaces:**
- None (documentation only). No tests — this task is prose, reviewed by reading, not run.

- [ ] **Step 1: Write `docs/ADRs/0039-catalog-master-self-submission.md`**

Follow the existing ADR format (see `docs/ADRs/0023-public-approval-status.md` for shape: `**Date:**`/`**Updated:**`/`**Status:**` header, `## Context`, `## Decision`, `## Consequences`). Content to cover (pull from the approved spec, don't re-derive):
- Context: today only a catalog Admin can add a master to a catalog; this adds a self-service path for the master's own Editor+ owner, plus optional public pre-approval.
- Decision: the `CatalogMasterSubmitToCatalogView` permission model (Editor+ on the `Entity` via `user_can_edit_master`, target catalog in `get_visible_catalogs(user)`) as a second, distinct entry point to `lifecycle.add_to_catalog`, alongside the unchanged catalog-Admin-only `CatalogItemAddView`. The four new `CatalogItem` fields and what each means. The `curate()` branch and its three outcomes (unchanged → auto-publish attributed to the submitter; changed + both confirmations → publish attributed to the curator; changed without both → curate without publishing). The stated exception to ADR 0023 §3 ("never persisted, always fresh") and why it's safe (void the instant the fingerprint no longer matches).
- Consequences: the permission relaxation (any Editor+ owner can now put their own master into a catalog they merely view, not just catalog Admins) and why the risk is bounded (ADR 0029 §8 status-only visibility until curated; never public without a disclaimer agreement tied to the exact published content). Pre-approval visibility is scoped to the item's own page only, for now.
- Reference ADR 0029 §3/§7 and ADR 0023 §2/§3 explicitly, matching how other ADRs cross-reference (see ADR 0032/0033 for the citation style).

- [ ] **Step 2: Add the row to `docs/claude/04-adrs-table.md`**

Append after the `0038` row:
```
| 0039 | `docs/ADRs/0039-catalog-master-self-submission.md` | Self-service master submission to any visible catalog from the master page, with optional public pre-approval that auto-applies at curation if the record goes through unchanged |
```

- [ ] **Step 3: Update the `catalog` entry in `docs/claude/02-project-modules.md`**

In the **Pages** paragraph's master-page bullet, after the existing Actions-menu sentence ("...an Actions menu (View master version, Remove from catalog / Restore)" — note: this is actually the item page; find the master page's own Actions-menu sentence, "...an Actions menu (Edit master version, Retire master or Delete master)") add a clause noting the new "Submit to Catalog" item, Editor+, opening a modal that creates a `CatalogItem` in any catalog from `get_visible_catalogs`, with an option to pre-approve for public (ADR 0039). Keep the edit terse and in the same run-on style as the surrounding text — this doc describes current system state, not history, so don't phrase it as "was added."

- [ ] **Step 4: Commit**

```bash
git add docs/ADRs/0039-catalog-master-self-submission.md docs/claude/04-adrs-table.md docs/claude/02-project-modules.md
git commit -m "docs: ADR 0039 for catalog master self-submission"
```

---

## Task 8: Full catalog suite verification

**Files:** None (verification only).

- [ ] **Step 1: Run the full catalog test app**

Run: `docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local`
Expected: PASS, including every pre-existing test (confirms the mutual-exclusivity invariant between `approved_public` and `pre_approved_public` holds against the whole existing suite, and nothing in Tasks 1-6 regressed the current curation/public-approval/master-page behavior).

- [ ] **Step 2: Fix any regressions found, re-run, and commit if anything changed**

If Step 1 is clean, no commit is needed for this task.
