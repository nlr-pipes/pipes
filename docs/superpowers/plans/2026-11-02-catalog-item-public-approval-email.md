# Catalog Item Public-Approval Confirmation Email Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a curator's "Save & Approve for Public" POST on `CatalogItemCurateView` actually persists `approved_public=True`, send an HTML confirmation email (To: the curator, Cc: catalog-wide + matching-group curators, Bcc: the PIPES team) containing the item's full public metadata.

**Architecture:** A new standalone module, `pipes/catalog/public_approval_email.py`, exposes one function `send_public_approval_email(request, catalog, item, curation_item) -> bool` that resolves recipients (reusing `notify.py`'s existing `_curators_for_resource` helper), builds an HTML body from the same `build_metadata_sections` data the public detail pages render, and sends via `EmailMessage(content_subtype='html')`. `CatalogItemCurateView.post()` calls it once, right after the existing `approved_public=True` save succeeds, before its existing redirect.

**Tech Stack:** Django views/templates, `django.core.mail.EmailMessage`, Django TestCase, `django.core.mail.outbox` in tests.

**Spec:** `docs/superpowers/specs/2026-11-02-catalog-item-public-approval-email-design.md`

## Global Constraints

- Pure HTML email, no plain-text alternative — `EmailMessage` with `content_subtype = 'html'`.
- To: `request.user` only. Cc: catalog-wide curators (`_curators_for_resource(catalog)`) unioned with curators of *every* `CatalogGroup` the item belongs to within this catalog (not just the first match) — ungrouped items add no group-specific Cc. The acting curator is removed from the Cc set (never duplicated between To and Cc).
- Bcc: `settings.PIPES_TEAM_EMAIL`, a new setting defaulting to `"pipes@nlr.gov"` in every environment unless overridden.
- If `request.user.email` is blank, skip the send entirely and log a distinguishable warning — do not let the generic exception handler silently swallow it.
- The whole send (context build, template render, `.send()`) is wrapped in try/except, logged via `logger.exception(...)`, and never raises — a send failure must never block, undo, or 500 on an already-persisted approval.
- Synchronous, inline in the request path — no task queue, fires on every "Save & Approve for Public" click (not just the existing digest feature's admin-initiated batch).
- Only the actual `approved_public=True` write triggers the email — a plain Save, a rejected approval attempt (terms unchecked), or a Save that picks a non-Curated status must never send it.
- Email body is built from `build_metadata_sections(item.entity_version.metadata, get_catalog_schema_class(item.entity.family, item.entity.kind))` — the exact same data the public catalog item detail page renders, nothing additional.
- Links: the catalog's public browse page (`catalog_browse`, by `catalog.pk`) and the item's own public detail page (`catalog_model_detail` or `catalog_dataset_detail`, chosen by `item.entity.kind`, by `item.pk`), both `request.build_absolute_uri(...)`.

## Review Focus

- A curator approves an item that belongs to two different `CatalogGroup`s within the same catalog — both groups' curators must appear in Cc, not just one (`CatalogGroup.items` is a plain M2M, so this is a real, not hypothetical, shape).
- A curator with a blank `User.email` approves an item — the send must be skipped with a distinguishable log line, not silently eaten by the generic try/except with zero trace.
- A plain Save (no `approved_public` requested) or a rejected approval attempt (terms unchecked) must send zero emails — only `mail.outbox` staying empty proves this, not just "the view still redirects correctly."
- The acting curator also holds a catalog-wide or group-scoped Curator role — they must appear exactly once, in To, never duplicated into Cc.
- `send_mail`/`.send()` raising (e.g. a transient SES error) must not propagate past `CatalogItemCurateView.post()` — the approval's redirect/success message must still happen even if the email never goes out.

---

## File Structure

- **Create** `pipes/catalog/public_approval_email.py` — the single `send_public_approval_email(request, catalog, item, curation_item) -> bool` function, plus its small private helpers (Cc resolution, email context building).
- **Create** `pipes/catalog/templates/catalog-item-public-approval-email.html` — the HTML email body template.
- **Modify** `pipes/catalog/views/CatalogItemCurateView.py` — call the new function in the `approved_public` success branch.
- **Modify** `pipes/settings/base.py` — add `PIPES_TEAM_EMAIL` setting.
- **Modify** `.env.example` — add a `PIPES_TEAM_EMAIL=` line under the `# SES` section.
- **Test** `pipes/catalog/tests/test_catalog_item_public_approval_email.py` — covers `send_public_approval_email` directly (recipients, body content, failure handling) and `CatalogItemCurateView`'s integration (email sent on approval, not sent otherwise).

---

### Task 1: `PIPES_TEAM_EMAIL` setting

**Files:**
- Modify: `pipes/settings/base.py` (near `pipes/settings/base.py:327`, the existing `DEFAULT_FROM_EMAIL` line under the `# Email — AWS SES v2` section)
- Modify: `.env.example` (under the `# SES` section, `.env.example:11-15`)

**Interfaces:**
- Produces (used by Task 2): `settings.PIPES_TEAM_EMAIL`, a string, default `"pipes@nlr.gov"`.

- [ ] **Step 1: Add the setting**

In `pipes/settings/base.py`, directly below `DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL")`:
```python
PIPES_TEAM_EMAIL = os.environ.get("PIPES_TEAM_EMAIL", "pipes@nlr.gov")
```

- [ ] **Step 2: Document it in `.env.example`**

In `.env.example`, directly below `DEFAULT_FROM_EMAIL=` (under the `# SES` comment block):
```
PIPES_TEAM_EMAIL=
```

- [ ] **Step 3: Verify via Django shell**

Run: `docker compose exec -T app python manage.py shell --settings pipes.settings.local -c "from django.conf import settings; print(settings.PIPES_TEAM_EMAIL)"`
Expected: `pipes@nlr.gov` (no `PIPES_TEAM_EMAIL` set in the local `.env`, so the default applies)

- [ ] **Step 4: Commit**

```bash
git add pipes/settings/base.py .env.example
git commit -m "feat: add PIPES_TEAM_EMAIL setting"
```

---

### Task 2: Recipient resolution and email sender

**Files:**
- Create: `pipes/catalog/public_approval_email.py`
- Create: `pipes/catalog/templates/catalog-item-public-approval-email.html`
- Test: `pipes/catalog/tests/test_catalog_item_public_approval_email.py`

**Interfaces:**
- Consumes: `pipes.catalog.notify._curators_for_resource(resource)` (existing, returns `list[User]` of distinct Curator-role users bound to a `Catalog`/`CatalogGroup`/`CatalogUngroupedScope`); `pipes.family.common.metadata_display.build_metadata_sections(meta, schema_class)`; `pipes.family.utils.get_catalog_schema_class(family, kind)`, `get_kind_label(family, kind)`; `pipes.catalog.models.{Catalog, CatalogItem, CatalogCurationItem, CatalogGroup}`.
- Produces (used by Task 3): `def send_public_approval_email(request, catalog: Catalog, item: CatalogItem, curation_item: CatalogCurationItem) -> bool` — returns `True` on a successful (or intentionally-skipped-for-blank-email) send attempt is NOT the contract: return `True` only on an actual successful `.send()`; return `False` when the send is skipped (blank email) or fails (exception). Never raises.

- [ ] **Step 1: Write failing tests for Cc resolution across multiple groups and dedup**

```python
# pipes/catalog/tests/test_catalog_item_public_approval_email.py
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import RequestFactory, TestCase

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem
from pipes.catalog.public_approval_email import send_public_approval_email
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def bind_curator(resource, user):
    role = make_role('Curator', 4)
    group = AccessGroup.objects.create(name=f'curators-{type(resource).__name__}-{resource.pk}-{user.pk}')
    GroupMembership.objects.create(user=user, group=group, role=role)
    GroupResourceBinding.objects.create(
        group=group, content_type=ContentType.objects.get_for_model(resource), object_id=resource.pk,
    )


def make_item(name='pub_item'):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'catalog_schema': 'default_catalog_model', 'type': 'Capacity Expansion',
                  'description': 'desc', 'requirements': {}, 'other': {}},
    )
    return CatalogItem.objects.create(entity=e, entity_version=ev)


class SendPublicApprovalEmailRecipientsTest(TestCase):
    def setUp(self):
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.catalog = Catalog.objects.create(name='Cat')
        self.item = make_item()
        self.catalog.items.add(self.item)
        self.group_a = CatalogGroup.objects.create(catalog=self.catalog, name='A')
        self.group_b = CatalogGroup.objects.create(catalog=self.catalog, name='B')
        self.group_a.items.add(self.item)
        self.group_b.items.add(self.item)
        self.curator = User.objects.create_user(username='actor', email='actor@example.com', password='x')
        self.catalog_wide_curator = User.objects.create_user(username='wide', email='wide@example.com', password='x')
        self.group_a_curator = User.objects.create_user(username='ga', email='ga@example.com', password='x')
        self.group_b_curator = User.objects.create_user(username='gb', email='gb@example.com', password='x')
        bind_curator(self.catalog, self.catalog_wide_curator)
        bind_curator(self.group_a, self.group_a_curator)
        bind_curator(self.group_b, self.group_b_curator)
        bind_curator(self.catalog, self.curator)  # acting curator also a catalog-wide curator
        self.curation_item = CatalogCurationItem.objects.create(
            catalog=self.catalog, item=self.item, status=CatalogCurationItem.Status.CURATED,
            approved_public=True,
        )

    def _request(self):
        req = RequestFactory().get('/')
        req.user = self.curator
        return req

    def test_cc_includes_both_matching_groups_curators(self):
        send_public_approval_email(self._request(), self.catalog, self.item, self.curation_item)
        from django.core import mail
        sent = mail.outbox[0]
        self.assertIn('ga@example.com', sent.cc)
        self.assertIn('gb@example.com', sent.cc)
        self.assertIn('wide@example.com', sent.cc)

    def test_acting_curator_not_duplicated_into_cc(self):
        send_public_approval_email(self._request(), self.catalog, self.item, self.curation_item)
        from django.core import mail
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['actor@example.com'])
        self.assertNotIn('actor@example.com', sent.cc)

    def test_bcc_is_team_email(self):
        send_public_approval_email(self._request(), self.catalog, self.item, self.curation_item)
        from django.core import mail
        from django.conf import settings
        self.assertEqual(mail.outbox[0].bcc, [settings.PIPES_TEAM_EMAIL])
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec -T app python manage.py test pipes.catalog.tests.test_catalog_item_public_approval_email --settings pipes.settings.local`
Expected: FAIL with `ModuleNotFoundError: No module named 'pipes.catalog.public_approval_email'`

- [ ] **Step 3: Implement Cc resolution in `pipes/catalog/public_approval_email.py`**

```python
def _resolve_cc_recipients(catalog, item, acting_user):
    ...
```
Build the Cc set as: `_curators_for_resource(catalog)` (imported from `pipes.catalog.notify`) unioned, for every `CatalogGroup` in `item.catalog_groups.filter(catalog=catalog)` (iterate all, not `.first()`), with `_curators_for_resource(that_group)`. Dedup by `user.pk` into a dict, remove `acting_user.pk` if present, filter out blank `.email`, return a `list[User]` (or directly a list of email strings — your call, whichever reads cleaner given Step 4's needs).

- [ ] **Step 4: Implement the HTML body context and `send_public_approval_email`**

```python
def send_public_approval_email(request, catalog, item, curation_item) -> bool:
    ...
```
If `request.user.email` is falsy, `logger.warning(...)` with identifying info (user id, catalog pk, item pk) and return `False` without attempting a send. Otherwise, wrap everything else in try/except:
- `schema_class = get_catalog_schema_class(item.entity.family, item.entity.kind)`
- `sections = build_metadata_sections(item.entity_version.metadata, schema_class)` (matches `CatalogModelDetailView`/`CatalogDatasetDetailView`'s own call shape)
- `browse_url = request.build_absolute_uri(reverse('catalog_browse', kwargs={'pk': catalog.pk}))`
- `detail_url_name = 'catalog_model_detail' if item.entity.kind == 'catalog_model' else 'catalog_dataset_detail'`; `detail_url = request.build_absolute_uri(reverse(detail_url_name, kwargs={'pk': item.pk}))`
- `item_name` via the same `metadata.get('display_name') or metadata.get('name') or item.entity.name` fallback `notify.py:_item_display_name` already uses (either import that helper if it's reusable as-is, or write an equivalent one-liner here — your call)
- `kind_label = get_kind_label(item.entity.family, item.entity.kind)`
- context dict: `{'catalog': catalog, 'item': item, 'item_name': item_name, 'kind_label': kind_label, 'sections': sections, 'browse_url': browse_url, 'detail_url': detail_url}`
- `body = render_to_string('catalog-item-public-approval-email.html', context)`
- `subject = f'[PIPES] {item_name} approved for public — {catalog.name}'`
- `cc = _resolve_cc_recipients(catalog, item, request.user)`
- `email = EmailMessage(subject, body, None, [request.user.email], cc=[u.email for u in cc], bcc=[settings.PIPES_TEAM_EMAIL])`
- `email.content_subtype = 'html'`
- `email.send()`
- return `True`

On any exception in that block, `logger.exception(...)` with identifying info and return `False`.

- [ ] **Step 5: Write the HTML email template**

`pipes/catalog/templates/catalog-item-public-approval-email.html` — plain HTML document (no `{% extends %}`), inline-styled. Header: item name, kind label, catalog name. Body: mirror `catalog-model-detail.html`'s section/row loop (`pipes/catalog/templates/catalog-model-detail.html:101-114`) — one block per `section` in `sections`, using `pretty_key`/`nested_value` filters (`{% load pipes_tags %}`), with inline CSS instead of Bootstrap classes (table borders, padding, a light header background) since email clients don't reliably load stylesheets. Footer: two links using `browse_url` and `detail_url`.

- [ ] **Step 6: Run tests to verify they pass**

Run: `docker compose exec -T app python manage.py test pipes.catalog.tests.test_catalog_item_public_approval_email --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 7: Write failing tests for blank-email skip and send-failure non-propagation**

```python
class SendPublicApprovalEmailEdgeCasesTest(TestCase):
    def setUp(self):
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.catalog = Catalog.objects.create(name='Cat2')
        self.item = make_item('i2')
        self.catalog.items.add(self.item)
        self.curation_item = CatalogCurationItem.objects.create(
            catalog=self.catalog, item=self.item, status=CatalogCurationItem.Status.CURATED,
            approved_public=True,
        )

    def _request(self, user):
        req = RequestFactory().get('/')
        req.user = user
        return req

    def test_blank_acting_user_email_skips_send(self):
        user = User.objects.create_user(username='noemail', email='', password='x')
        result = send_public_approval_email(self._request(user), self.catalog, self.item, self.curation_item)
        self.assertFalse(result)
        from django.core import mail
        self.assertEqual(len(mail.outbox), 0)

    def test_send_failure_returns_false_not_raises(self):
        from unittest.mock import patch
        user = User.objects.create_user(username='failer', email='failer@example.com', password='x')
        with patch('pipes.catalog.public_approval_email.EmailMessage.send', side_effect=Exception('smtp down')):
            result = send_public_approval_email(self._request(user), self.catalog, self.item, self.curation_item)
        self.assertFalse(result)
```

- [ ] **Step 8: Run tests to verify they fail, then fix until they pass**

Run: `docker compose exec -T app python manage.py test pipes.catalog.tests.test_catalog_item_public_approval_email --settings pipes.settings.local`
Expected: initial FAIL (if the blank-email guard or exception handling isn't yet exactly right), then PASS after fixes.

- [ ] **Step 9: Commit**

```bash
git add pipes/catalog/public_approval_email.py pipes/catalog/templates/catalog-item-public-approval-email.html pipes/catalog/tests/test_catalog_item_public_approval_email.py
git commit -m "feat: add public-approval confirmation email sender and template"
```

---

### Task 3: Wire into `CatalogItemCurateView`

**Files:**
- Modify: `pipes/catalog/views/CatalogItemCurateView.py`
- Test: `pipes/catalog/tests/test_catalog_item_public_approval_email.py` (extend); `pipes/catalog/tests/test_catalog_item_public_approval.py` (extend)

**Interfaces:**
- Consumes: `send_public_approval_email(request, catalog, item, curation_item)` from Task 2.
- Produces: nothing — this is the final task.

- [ ] **Step 1: Write failing integration tests**

In `pipes/catalog/tests/test_catalog_item_public_approval_email.py`, add a test class using the same setUp shape as `pipes/catalog/tests/test_catalog_item_public_approval.py` (force-login a curator, POST to `catalog_item_curate`):

```python
class CatalogItemCurateViewSendsApprovalEmailTest(TestCase):
    # setUp mirrors CatalogItemCurateViewPublicApprovalTest in
    # test_catalog_item_public_approval.py: catalog, curator bound via
    # GroupResourceBinding+GroupMembership(role='Curator'), one CatalogItem
    # with family='default'/kind='catalog_model' metadata, reverse('catalog_item_curate', args=[catalog.pk, item.pk]).

    def test_successful_public_approval_sends_one_email(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(**{
            'status': 'curated', 'approved_public': '1',
            'database_terms_agreed': '1', 'assistant_terms_agreed': '1',
        }))
        from django.core import mail
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].content_subtype, 'html')

    def test_plain_save_sends_no_email(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(status='curated'))
        from django.core import mail
        self.assertEqual(len(mail.outbox), 0)

    def test_rejected_approval_attempt_sends_no_email(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url, self._base_post(**{
            'status': 'curated', 'approved_public': '1', 'assistant_terms_agreed': '1',
            # database_terms_agreed omitted -> rejected
        }))
        from django.core import mail
        self.assertEqual(len(mail.outbox), 0)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec -T app python manage.py test pipes.catalog.tests.test_catalog_item_public_approval_email --settings pipes.settings.local`
Expected: FAIL — `mail.outbox` has 0 emails on the success test (the view doesn't call the sender yet)

- [ ] **Step 3: Call `send_public_approval_email` in `CatalogItemCurateView.post()`**

In `pipes/catalog/views/CatalogItemCurateView.py`, inside the `if approved_public:` branch (currently `pipes/catalog/views/CatalogItemCurateView.py:133-135`), immediately after `curation_item.save(...)` has already run and before the existing `messages.success(...)`/`redirect(...)`, add:
```python
from pipes.catalog.public_approval_email import send_public_approval_email
...
if approved_public:
    send_public_approval_email(request, catalog, item, curation_item)
    messages.success(request, 'Your changes were saved and the item was approved for public.')
    return redirect(reverse('catalog_curation', kwargs={'pk': catalog.pk}))
```
(Import placement: top of the file alongside the other imports, not inline — written inline above only to show exactly where the call goes.)

- [ ] **Step 4: Run the new tests, then the full existing public-approval test file, to verify nothing regressed**

Run: `docker compose exec -T app python manage.py test pipes.catalog.tests.test_catalog_item_public_approval_email pipes.catalog.tests.test_catalog_item_public_approval --settings pipes.settings.local`
Expected: PASS (all tests in both files, including the five pre-existing tests in `test_catalog_item_public_approval.py` which must remain green — they exercise the rejection/non-approval paths this task must not disturb)

- [ ] **Step 5: Run the full catalog test suite**

Run: `docker compose exec -T app python manage.py test pipes.catalog --settings pipes.settings.local`
Expected: PASS, no regressions

- [ ] **Step 6: Commit**

```bash
git add pipes/catalog/views/CatalogItemCurateView.py pipes/catalog/tests/test_catalog_item_public_approval_email.py
git commit -m "feat: send public-approval confirmation email on successful approval"
```

---

## Self-Review Notes

- **Spec coverage:** trigger point (Task 3), To/Cc/Bcc resolution including multi-group union and acting-curator dedup (Task 2 Steps 1-3), blank-email skip (Task 2 Step 7), HTML body from `build_metadata_sections` (Task 2 Steps 4-5), links to browse + detail pages (Task 2 Step 4), new `PIPES_TEAM_EMAIL` setting (Task 1), never-raises contract (Task 2 Step 7, Task 3 Step 4's regression check) — all covered.
- **Review Focus:** multi-group Cc (Task 2 Step 1's `test_cc_includes_both_matching_groups_curators`), blank-email (Task 2 Step 7), zero-email on plain Save/rejection (Task 3 Step 1's two negative tests), acting-curator dedup (Task 2 Step 1's `test_acting_curator_not_duplicated_into_cc`), send failure non-propagation (Task 2 Step 7's `test_send_failure_returns_false_not_raises`, plus Task 3 Step 4 confirming the view's redirect/message still happens even though that specific test doesn't mock a failure — the existing `test_catalog_item_public_approval.py` suite already proves the save/redirect behavior is unchanged) — all five have an owning test.
