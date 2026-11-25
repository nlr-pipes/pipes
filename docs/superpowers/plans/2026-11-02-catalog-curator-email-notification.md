# Catalog Curator Email Notification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an Admin-only "Notify Curators via Email" action on the catalog curation page (`/catalogs/<pk>/curation/`) that sends each curator a personalized, scope-limited email listing their outstanding curation items.

**Architecture:** A new `pipes/catalog/notify.py` module resolves recipients + their qualifying items (shared by both a JSON preview endpoint and the send endpoint, so the modal's counts can never drift from what's actually sent). Two new Admin-gated views (`CatalogNotifyCuratorsPreviewView`, `CatalogNotifyCuratorsSendView`) sit beside the existing `CatalogCurationView`. The email itself reuses the project's existing plain-text `send_mail` + `render_to_string` template-pair convention. UI is a new card + Bootstrap modal in `catalog-curation.html`, wired with a small vanilla-JS `fetch()` (same CSRF-cookie pattern as `left-sidebar.js`).

**Tech Stack:** Django views/templates, vanilla JS `fetch()`, Bootstrap 5 modal, Django `send_mail`/`render_to_string`, Django TestCase.

**Spec:** `docs/superpowers/specs/2026-11-02-catalog-curator-email-notification-design.md`

## Global Constraints

- Admin-only (level ≥ 5 on the `Catalog`, or superuser) — same gate as `CatalogCurationView.get()`'s `is_admin` (`pipes/catalog/views/CatalogCurationView.py:58`).
- No new models/migrations — reads existing data only, no send-history log.
- Synchronous sending, no task queue; one `send_mail` call per recipient, wrapped individually so one failure doesn't abort the batch.
- Plain-text email only (no HTML/multipart), following the `*-email-subject.txt` / `*-email-body.txt` template-pair convention already used in `pipes/accounts/templates/`.
- Exactly one consolidated email per unique recipient `User`, even if they hold multiple curator scopes (catalog-wide + a `CatalogGroup`, etc.).
- A curator with zero qualifying items, or a blank `User.email`, is dropped from both the preview count and the send.
- Status filter: always `uncurated` + `in_curation`; additionally `curated AND approved_public=False` only when the admin's "Require Approved for Public" checkbox is checked.
- Item kind label in the email body uses the family-aware `get_kind_label(family, kind)` (`pipes/family/utils.py:31`), not the raw `Entity.kind` slug.
- Groups count in the preview/modal includes the Ungrouped-Items section as one group whenever it has ≥1 qualifying item.
- Post-send `messages` banner reports actually-succeeded count, not attempted count (e.g. "Emails sent to 4 of 5 curators.").

## Review Focus

- A catalog with zero `CatalogGroup`s and no `CatalogUngroupedScope` row, but items that are still ungrouped and uncurated — catalog-wide curators must still see and receive those items; the resolution logic must not require a persisted `CatalogUngroupedScope` row to find ungrouped items (only to find ungrouped-scope *curators*).
- A curator who is both a catalog-wide Curator and a `CatalogGroup`-scoped Curator for the same catalog — must receive exactly one email with a deduplicated item list, not two emails or one email with duplicate item lines.
- A `User` with `email=''` (service account) holding a Curator role — must be silently excluded from both preview counts and the actual send, not counted as a "recipient" and not causing a `send_mail` error.
- The checkbox toggled between preview calls — the preview endpoint must recompute live from the current checkbox state each call, not cache a stale count from a prior toggle.
- A non-Admin (including a scoped Curator) hitting the preview or send endpoint directly by URL — must get `403`/`PermissionDenied`, matching every other Admin-gated action on this page, not a silent empty response.

---

## File Structure

- **Create** `pipes/catalog/notify.py` — pure resolution logic: `resolve_curator_notifications(catalog, require_public_approval) -> list[CuratorNotification]` and the small dataclasses/helpers it needs. No view/HTTP code here — this is what both endpoints call, and what tests exercise directly.
- **Create** `pipes/catalog/views/CatalogNotifyCuratorsPreviewView.py` — `POST /catalogs/<pk>/notify-curators/preview/`, Admin-gated, calls `resolve_curator_notifications`, returns JSON counts.
- **Create** `pipes/catalog/views/CatalogNotifyCuratorsSendView.py` — `POST /catalogs/<pk>/notify-curators/send/`, Admin-gated, calls `resolve_curator_notifications`, sends one `send_mail` per recipient (wrapped individually), redirects to `catalog_curation` with a `messages` banner.
- **Create** `pipes/catalog/templates/catalog-curation-notify-email-subject.txt` and `catalog-curation-notify-email-body.txt`.
- **Modify** `pipes/catalog/views/__init__.py` — export the two new views.
- **Modify** `pipes/catalog/urls.py` — register the two new routes.
- **Modify** `pipes/catalog/templates/catalog-curation.html` — new right-column card + confirm modal.
- **Modify** `pipes/catalog/static/js/metadata-form.js` is unrelated; instead **create** `pipes/catalog/static/js/notify-curators.js` for the fetch/modal wiring, loaded from `catalog-curation.html`.
- **Test** `pipes/catalog/tests/test_catalog_notify_curators.py` — covers `resolve_curator_notifications` directly plus the two views end-to-end.

---

### Task 1: `resolve_curator_notifications` resolution logic

**Files:**
- Create: `pipes/catalog/notify.py`
- Test: `pipes/catalog/tests/test_catalog_notify_curators.py`

**Interfaces:**
- Consumes: `pipes.catalog.models.{Catalog, CatalogGroup, CatalogUngroupedScope, CatalogCurationItem, CatalogItem}`; `pipes.access.models.{GroupMembership, GroupResourceBinding}`; `pipes.family.utils.get_kind_label`.
- Produces (used by Tasks 2 and 3):
  - `@dataclass class NotifyItem: curation_item: CatalogCurationItem; section_label: str` — one qualifying item, tagged with which section (`CatalogGroup.name` or `"Ungrouped Items"`) it belongs to for email grouping.
  - `@dataclass class CuratorNotification: user: User; items: list[NotifyItem]` — one recipient's consolidated, deduplicated qualifying items.
  - `def resolve_curator_notifications(catalog: Catalog, require_public_approval: bool) -> list[CuratorNotification]` — the single source of truth both endpoints call. Recipients with zero items or blank `.user.email` are excluded from the returned list entirely.
  - `def section_count(notifications: list[CuratorNotification]) -> int` — count of distinct sections (by label) with ≥1 qualifying item across the whole catalog (not per-recipient) — used for the modal's "across N groups" number. Counts the Ungrouped-Items section as one group when it has ≥1 qualifying item.

- [ ] **Step 1: Write failing tests for item-status filtering and section labeling**

```python
# pipes/catalog/tests/test_catalog_notify_curators.py
from django.contrib.auth.models import User
from django.test import TestCase

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem, CatalogUngroupedScope
from pipes.catalog.notify import resolve_curator_notifications
from pipes.domain.models import Entity, EntityVersion


def make_item(name='item', kind='catalog_model'):
    e = Entity.objects.create(family='default', kind=kind, name=name)
    ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': name})
    return CatalogItem.objects.create(entity=e, entity_version=ev)


def bind_curator(resource, user):
    role = AccessRole.objects.get(name='Curator')
    group = AccessGroup.objects.create(name=f'curators-{resource.pk}-{user.pk}')
    GroupMembership.objects.create(user=user, group=group, role=role)
    GroupResourceBinding.objects.create(
        group=group,
        content_type=__import__('django.contrib.contenttypes.models', fromlist=['ContentType']).ContentType.objects.get_for_model(resource),
        object_id=resource.pk,
    )
    return group


class ResolveCuratorNotificationsStatusFilterTest(TestCase):
    def setUp(self):
        self.catalog = Catalog.objects.create(name='Cat')
        self.curator = User.objects.create_user(username='cur', email='cur@example.com', password='x')
        bind_curator(self.catalog, self.curator)
        self.item_uncurated = make_item('uncurated')
        self.item_in_curation = make_item('in_curation')
        self.item_curated_not_approved = make_item('curated_not_approved')
        self.item_curated_approved = make_item('curated_approved')
        self.catalog.items.set([
            self.item_uncurated, self.item_in_curation,
            self.item_curated_not_approved, self.item_curated_approved,
        ])
        CatalogCurationItem.objects.filter(catalog=self.catalog, item=self.item_in_curation).update(
            status=CatalogCurationItem.Status.IN_CURATION)
        CatalogCurationItem.objects.filter(catalog=self.catalog, item=self.item_curated_not_approved).update(
            status=CatalogCurationItem.Status.CURATED, approved_public=False)
        CatalogCurationItem.objects.filter(catalog=self.catalog, item=self.item_curated_approved).update(
            status=CatalogCurationItem.Status.CURATED, approved_public=True)

    def test_default_excludes_curated_items(self):
        notifications = resolve_curator_notifications(self.catalog, require_public_approval=False)
        item_ids = {ni.curation_item.item_id for ni in notifications[0].items}
        self.assertEqual(item_ids, {self.item_uncurated.pk, self.item_in_curation.pk})

    def test_require_public_approval_adds_curated_not_approved_only(self):
        notifications = resolve_curator_notifications(self.catalog, require_public_approval=True)
        item_ids = {ni.curation_item.item_id for ni in notifications[0].items}
        self.assertEqual(
            item_ids,
            {self.item_uncurated.pk, self.item_in_curation.pk, self.item_curated_not_approved.pk},
        )
        self.assertNotIn(self.item_curated_approved.pk, item_ids)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_notify_curators --settings pipes.settings.local`
Expected: FAIL with `ModuleNotFoundError: No module named 'pipes.catalog.notify'`

- [ ] **Step 3: Implement `pipes/catalog/notify.py` — dataclasses + per-scope item resolution**

Write `NotifyItem`, `CuratorNotification`, and an internal helper that, for one catalog, builds:
- `grouped_item_ids: set[int]` (union of every `CatalogGroup.items` pk in the catalog, same approach as `CatalogCurationView.get()` lines 71-73).
- `curation_items_by_item_id: dict[int, CatalogCurationItem]` restricted to the status filter (`uncurated`/`in_curation` always; plus `curated AND approved_public=False` when `require_public_approval`), `select_related('item__entity', 'item__entity_version')`.
- Per `CatalogGroup` (ordered `order, name`, mirroring `CatalogCurationView.get()` lines 65-69): its own qualifying item ids (intersected with that group's `items` M2M) and its curator `User`s (via the same `GroupResourceBinding` → `GroupMembership.filter(role__name='Curator')` pattern at `CatalogCurationView.py:143-149`, scoped to `ContentType.objects.get_for_model(CatalogGroup)` and that group's pk).
- Ungrouped: qualifying item ids = filtered items not in `grouped_item_ids` (computed directly — do NOT require a persisted `CatalogUngroupedScope` row to find these items, only to find ungrouped-scope curators); ungrouped-scope curators resolved the same pattern against `CatalogUngroupedScope.objects.filter(catalog=catalog).first()` (`None` → no ungrouped-scope curators, not an error).
- Catalog-wide curators: same pattern scoped to `ContentType.objects.get_for_model(Catalog)` + `catalog.pk` — their items = every qualifying item across all sections (grouped + ungrouped).

- [ ] **Step 4: Implement `resolve_curator_notifications(catalog, require_public_approval)`**

Merge the three curator sets into one `dict[user_id, CuratorNotification]`: for each catalog-wide curator, attach all qualifying items (one `NotifyItem` per item, `section_label` = that item's group name or `"Ungrouped Items"`); for each group-scoped curator, attach only that group's qualifying items; for each ungrouped-scope curator, attach only the ungrouped qualifying items. When a user appears via multiple scopes, merge into the same dict entry and dedupe by `curation_item.item_id` (a catalog-wide curator's full set already a superset of any group/ungrouped subset for that same user, so the dedup is a no-op there, but is essential for two *different* scopes naming overlapping items is not possible here — dedup is still correct/cheap to always apply). Drop any entry with an empty `items` list or `user.email` falsy. Return `list[CuratorNotification]` ordered by `user.email`.

- [ ] **Step 5: Implement `section_count(notifications)`**

Build the set of distinct `section_label` values appearing across all `NotifyItem`s in all notifications, return its length.

- [ ] **Step 6: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_notify_curators --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 7: Write failing tests for dedup, blank-email exclusion, and empty-ungrouped-scope-row robustness**

```python
class ResolveCuratorNotificationsDedupAndExclusionTest(TestCase):
    def setUp(self):
        self.catalog = Catalog.objects.create(name='Cat')
        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='G1')
        self.item = make_item('i1')
        self.catalog.items.set([self.item])
        self.group.items.set([self.item])

    def test_catalog_wide_and_group_curator_same_user_gets_one_entry(self):
        user = User.objects.create_user(username='both', email='both@example.com', password='x')
        bind_curator(self.catalog, user)
        bind_curator(self.group, user)
        notifications = resolve_curator_notifications(self.catalog, require_public_approval=False)
        matching = [n for n in notifications if n.user_id == user.pk]
        self.assertEqual(len(matching), 1)
        self.assertEqual(len(matching[0].items), 1)

    def test_blank_email_curator_excluded(self):
        user = User.objects.create_user(username='noemail', email='', password='x')
        bind_curator(self.catalog, user)
        notifications = resolve_curator_notifications(self.catalog, require_public_approval=False)
        self.assertFalse(any(n.user_id == user.pk for n in notifications))

    def test_ungrouped_items_resolved_without_persisted_scope_row(self):
        user = User.objects.create_user(username='wide', email='wide@example.com', password='x')
        bind_curator(self.catalog, user)
        ungrouped_item = make_item('ungrouped')
        self.catalog.items.add(ungrouped_item)
        self.assertFalse(CatalogUngroupedScope.objects.filter(catalog=self.catalog).exists())
        notifications = resolve_curator_notifications(self.catalog, require_public_approval=False)
        matching = [n for n in notifications if n.user_id == user.pk][0]
        item_ids = {ni.curation_item.item_id for ni in matching.items}
        self.assertIn(ungrouped_item.pk, item_ids)
```

Note: add `user_id` as a convenience property or field access path if `CuratorNotification.user` doesn't already expose `.pk` cleanly — `n.user_id` above can be written as `n.user.pk` if no such property is added; keep whichever reads better in the actual dataclass (`CuratorNotification.user.pk` is fine, no extra property required).

- [ ] **Step 8: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_notify_curators --settings pipes.settings.local`
Expected: FAIL (dedup/exclusion not yet correct, or pass already if Step 3-5 already handled it — if so, note in the PR that this step confirmed existing behavior rather than driving new code)

- [ ] **Step 9: Fix `resolve_curator_notifications` until these pass**

- [ ] **Step 10: Run full test file, verify all pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_notify_curators --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 11: Commit**

```bash
git add pipes/catalog/notify.py pipes/catalog/tests/test_catalog_notify_curators.py
git commit -m "feat: add curator notification resolution logic"
```

---

### Task 2: Email templates + send helper

**Files:**
- Create: `pipes/catalog/templates/catalog-curation-notify-email-subject.txt`
- Create: `pipes/catalog/templates/catalog-curation-notify-email-body.txt`
- Modify: `pipes/catalog/notify.py` — add `send_notification_email(request, catalog, notification, require_public_approval) -> bool`
- Test: `pipes/catalog/tests/test_catalog_notify_curators.py`

**Interfaces:**
- Consumes: `CuratorNotification`/`NotifyItem` from Task 1; `django.core.mail.send_mail`; `django.template.loader.render_to_string`; `django.urls.reverse`; `pipes.family.utils.get_kind_label`.
- Produces (used by Task 4): `def send_notification_email(request, catalog: Catalog, notification: CuratorNotification, require_public_approval: bool) -> bool` — returns `True` on success, `False` on any exception from `send_mail` (catches and logs, never raises).

- [ ] **Step 1: Write failing test for template rendering content**

```python
from unittest.mock import patch

class SendNotificationEmailTest(TestCase):
    def setUp(self):
        self.catalog = Catalog.objects.create(name='Test Catalog')
        self.user = User.objects.create_user(username='cur', email='cur@example.com', password='x')
        self.item = make_item('My Dataset', kind='catalog_dataset')
        self.catalog.items.set([self.item])
        self.curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)

    def _request(self):
        from django.test import RequestFactory
        return RequestFactory().get('/')

    def test_sends_one_email_with_item_link_and_kind_label(self):
        from pipes.catalog.notify import NotifyItem, CuratorNotification, send_notification_email
        notification = CuratorNotification(
            user=self.user,
            items=[NotifyItem(curation_item=self.curation_item, section_label='Ungrouped Items')],
        )
        ok = send_notification_email(self._request(), self.catalog, notification, require_public_approval=False)
        self.assertTrue(ok)
        from django.core import mail
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['cur@example.com'])
        self.assertIn('Test Catalog', sent.subject)
        self.assertIn('My Dataset', sent.body)
        self.assertIn(f'/catalogs/{self.catalog.pk}/items/{self.item.pk}/curate/', sent.body)

    def test_require_public_approval_note_included_only_when_flagged(self):
        from pipes.catalog.notify import NotifyItem, CuratorNotification, send_notification_email
        from django.core import mail
        notification = CuratorNotification(
            user=self.user,
            items=[NotifyItem(curation_item=self.curation_item, section_label='Ungrouped Items')],
        )
        send_notification_email(self._request(), self.catalog, notification, require_public_approval=True)
        self.assertIn('Approved for Public', mail.outbox[0].body)

    @patch('pipes.catalog.notify.send_mail', side_effect=Exception('smtp down'))
    def test_send_failure_returns_false_not_raises(self, _mock):
        from pipes.catalog.notify import NotifyItem, CuratorNotification, send_notification_email
        notification = CuratorNotification(
            user=self.user,
            items=[NotifyItem(curation_item=self.curation_item, section_label='Ungrouped Items')],
        )
        ok = send_notification_email(self._request(), self.catalog, notification, require_public_approval=False)
        self.assertFalse(ok)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_notify_curators.SendNotificationEmailTest --settings pipes.settings.local`
Expected: FAIL with `ImportError: cannot import name 'send_notification_email'`

- [ ] **Step 3: Write `catalog-curation-notify-email-subject.txt`**

One line, e.g.: `[PIPES] Curation needed: {{ catalog.name }}` (rendered then `.strip()`'d by the caller, matching `RegisterView._send_activation_email`'s pattern).

- [ ] **Step 4: Write `catalog-curation-notify-email-body.txt`**

Plain-text body, context keys: `catalog`, `require_public_approval`, `sections` (a list of `{label, items: [{name, kind_label, status_label, url}]}` built by the view/helper, grouped and ordered the same way the curation page itself orders them — groups in `order, name`, then Ungrouped last). Structure:

```
Hello,

The following items in the "{{ catalog.name }}" catalog need your attention as a curator.

{% for section in sections %}
{{ section.label }}
{% for item in section.items %}
- {{ item.name }} [{{ item.kind_label }}] — status: {{ item.status_label }}
  Curate: {{ item.url }}
{% endfor %}
{% endfor %}
{% if require_public_approval %}
Please also mark qualifying items as "Approved for Public" where appropriate. This requires the item's status to be Curated and both the Database Terms and AI Assistant Terms checkboxes agreed on the item's curate page.
{% endif %}

— PIPES
```

- [ ] **Step 5: Implement `send_notification_email(request, catalog, notification, require_public_approval)` in `pipes/catalog/notify.py`**

Build `sections` context by grouping `notification.items` by `section_label` (preserve first-seen order), each item's `kind_label` via `get_kind_label(ni.curation_item.item.entity.family, ni.curation_item.item.entity.kind)`, `status_label` via `CatalogCurationItem.Status(ni.curation_item.status).label`, and `url` via `request.build_absolute_uri(reverse('catalog_item_curate', args=[catalog.pk, ni.curation_item.item.pk]))`. Render subject (`.strip()`'d) and body via `render_to_string`, call `send_mail(subject, body, None, [notification.user.email])` inside try/except, logging via `logging.getLogger(__name__).exception(...)` on failure, returning `bool`.

- [ ] **Step 6: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_notify_curators.SendNotificationEmailTest --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add pipes/catalog/notify.py pipes/catalog/templates/catalog-curation-notify-email-subject.txt pipes/catalog/templates/catalog-curation-notify-email-body.txt pipes/catalog/tests/test_catalog_notify_curators.py
git commit -m "feat: add curator notification email template and sender"
```

---

### Task 3: Preview + send views, URLs

**Files:**
- Create: `pipes/catalog/views/CatalogNotifyCuratorsPreviewView.py`
- Create: `pipes/catalog/views/CatalogNotifyCuratorsSendView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Test: `pipes/catalog/tests/test_catalog_notify_curators.py`

**Interfaces:**
- Consumes: `resolve_curator_notifications`, `section_count`, `send_notification_email` from Task 1/2; `pipes.access.utils.user_has_role_on_object`.
- Produces (used by Task 4's JS): `POST /catalogs/<pk>/notify-curators/preview/` (name `catalog_notify_curators_preview`) — body param `require_public_approval` (`"1"`/absent), JSON response `{"recipients": int, "items": int, "groups": int}`. `POST /catalogs/<pk>/notify-curators/send/` (name `catalog_notify_curators_send`) — same body param, redirects (302) to `catalog_curation` with a `messages.success`/`messages.warning` banner.

- [ ] **Step 1: Write failing tests for permission gating and preview counts**

```python
class CatalogNotifyCuratorsPreviewViewTest(TestCase):
    def setUp(self):
        self.catalog = Catalog.objects.create(name='Cat')
        self.admin = User.objects.create_user(username='admin', password='x')
        UserResourceBinding = __import__('pipes.access.models', fromlist=['UserResourceBinding']).UserResourceBinding
        from django.contrib.contenttypes.models import ContentType
        UserResourceBinding.objects.create(
            user=self.admin, content_type=ContentType.objects.get_for_model(Catalog),
            object_id=self.catalog.pk, role=AccessRole.objects.get(name='Admin'),
        )
        self.curator = User.objects.create_user(username='cur', email='cur@example.com', password='x')
        bind_curator(self.catalog, self.curator)
        item = make_item('i1')
        self.catalog.items.set([item])

    def test_non_admin_forbidden(self):
        other = User.objects.create_user(username='other', password='x')
        self.client.force_login(other)
        resp = self.client.post(reverse('catalog_notify_curators_preview', args=[self.catalog.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_admin_gets_counts(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse('catalog_notify_curators_preview', args=[self.catalog.pk]))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['recipients'], 1)
        self.assertEqual(data['items'], 1)
        self.assertEqual(data['groups'], 1)
```

```python
class CatalogNotifyCuratorsSendViewTest(TestCase):
    def setUp(self):
        self.catalog = Catalog.objects.create(name='Cat')
        self.admin = User.objects.create_user(username='admin2', password='x')
        from pipes.access.models import UserResourceBinding
        from django.contrib.contenttypes.models import ContentType
        UserResourceBinding.objects.create(
            user=self.admin, content_type=ContentType.objects.get_for_model(Catalog),
            object_id=self.catalog.pk, role=AccessRole.objects.get(name='Admin'),
        )
        self.curator = User.objects.create_user(username='cur2', email='cur2@example.com', password='x')
        bind_curator(self.catalog, self.curator)
        item = make_item('i2')
        self.catalog.items.set([item])

    def test_send_emails_and_redirects_with_message(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('catalog_notify_curators_send', args=[self.catalog.pk]),
            follow=True,
        )
        from django.core import mail
        self.assertEqual(len(mail.outbox), 1)
        messages = list(resp.context['messages'])
        self.assertTrue(any('1' in str(m) for m in messages))

    def test_non_admin_forbidden(self):
        other = User.objects.create_user(username='other2', password='x')
        self.client.force_login(other)
        resp = self.client.post(reverse('catalog_notify_curators_send', args=[self.catalog.pk]))
        self.assertEqual(resp.status_code, 403)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_notify_curators --settings pipes.settings.local`
Expected: FAIL with `NoReverseMatch`

- [ ] **Step 3: Implement `CatalogNotifyCuratorsPreviewView`**

`View` subclass, `post(self, request, pk)`: `get_object_or_404(Catalog, pk=pk)`; raise `PermissionDenied` unless `request.user.is_superuser or user_has_role_on_object(request.user, catalog, min_level=5)`; `require_public_approval = request.POST.get('require_public_approval') == '1'`; call `resolve_curator_notifications`; return `JsonResponse({'recipients': len(notifications), 'items': sum(len(n.items) for n in notifications), 'groups': section_count(notifications)})`.

- [ ] **Step 4: Implement `CatalogNotifyCuratorsSendView`**

`View` subclass, `post(self, request, pk)`: same catalog lookup + Admin gate; resolve notifications; loop calling `send_notification_email(request, catalog, notification, require_public_approval)`, counting successes; `messages.success`/`messages.warning` with `f"Emails sent to {sent} of {len(notifications)} curators."` (plain `f"Emails sent to {sent} curators."` when `sent == len(notifications)`); `redirect('catalog_curation', pk=catalog.pk)`.

- [ ] **Step 5: Export both views in `pipes/catalog/views/__init__.py`**

Add `from .CatalogNotifyCuratorsPreviewView import CatalogNotifyCuratorsPreviewView` and `from .CatalogNotifyCuratorsSendView import CatalogNotifyCuratorsSendView` near the other Curation imports at the bottom of the file.

- [ ] **Step 6: Register URLs in `pipes/catalog/urls.py`**

Import both views; add after the existing Curation block (after line 136):
```python
path('catalogs/<int:pk>/notify-curators/preview/', CatalogNotifyCuratorsPreviewView.as_view(), name='catalog_notify_curators_preview'),
path('catalogs/<int:pk>/notify-curators/send/', CatalogNotifyCuratorsSendView.as_view(), name='catalog_notify_curators_send'),
```

- [ ] **Step 7: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_notify_curators --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add pipes/catalog/views/CatalogNotifyCuratorsPreviewView.py pipes/catalog/views/CatalogNotifyCuratorsSendView.py pipes/catalog/views/__init__.py pipes/catalog/urls.py pipes/catalog/tests/test_catalog_notify_curators.py
git commit -m "feat: add notify-curators preview and send views"
```

---

### Task 4: Curation page UI — card, modal, JS wiring

**Files:**
- Create: `pipes/catalog/static/js/notify-curators.js`
- Modify: `pipes/catalog/templates/catalog-curation.html`
- Test: manual verification only (template/JS — no Python test coverage needed; existing Task 3 views already have endpoint test coverage)

**Interfaces:**
- Consumes: `catalog_notify_curators_preview` / `catalog_notify_curators_send` URL names (Task 3); `is_admin` context var (already present, `CatalogCurationView.py:153`).
- Produces: nothing consumed by later tasks — this is the final task.

- [ ] **Step 1: Add the "Notify Curators" card to the right column of `catalog-curation.html`**

Inside the existing `{% if is_admin %}` branch of the right column (after the "Catalog-wide Collaborators" card, before its closing `{% endif %}` at line 148), add:

```html
<div class="card border-0 shadow-sm mb-4">
  <div class="card-header border-bottom" style="background-color:#e8f4fb;">
    <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-envelope me-2" style="color:#0079C2;"></i>Notify Curators</h6>
  </div>
  <div class="card-body">
    <p class="text-muted mb-2" style="font-size:0.75rem;">
      Sends each curator with assigned items an email listing what they still need to curate. Each curator only sees their own groups and items.
    </p>
    <div class="form-check mb-3">
      <input class="form-check-input" type="checkbox" id="notifyRequirePublicApproval">
      <label class="form-check-label small" for="notifyRequirePublicApproval">
        Require curators to mark items as Approved for Public
      </label>
    </div>
    <button type="button" class="btn btn-sm w-100" style="background-color:#0079C2;color:#fff;"
            id="notifyCuratorsBtn"
            data-preview-url="{% url 'catalog_notify_curators_preview' catalog.pk %}"
            data-send-url="{% url 'catalog_notify_curators_send' catalog.pk %}">
      <i class="fa-solid fa-paper-plane me-1"></i>Notify Curators via Email
    </button>
  </div>
</div>
```

- [ ] **Step 2: Add the confirm modal, below the right column's closing `</div>`**

```html
<div class="modal fade" id="notifyCuratorsModal" tabindex="-1" aria-hidden="true">
  <div class="modal-dialog modal-dialog-centered">
    <div class="modal-content">
      <div class="modal-header">
        <h6 class="modal-title fw-semibold">Notify Curators via Email</h6>
        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
      </div>
      <div class="modal-body">
        <p id="notifyCuratorsModalSummary" class="mb-0"></p>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">Cancel</button>
        <button type="button" class="btn btn-sm" style="background-color:#0079C2;color:#fff;" id="notifyCuratorsConfirmBtn">Confirm &amp; Send</button>
      </div>
    </div>
  </div>
</div>
<script src="{% static 'js/notify-curators.js' %}"></script>
```

- [ ] **Step 3: Implement `pipes/catalog/static/js/notify-curators.js`**

Vanilla JS, same CSRF-cookie pattern as `pipes/home/static/js/left-sidebar.js:14` (`document.cookie.match(/csrftoken=([^;]+)/)[1]`). On `#notifyCuratorsBtn` click: read checkbox state, `fetch(previewUrl, {method:'POST', headers:{'X-CSRFToken':..., 'Content-Type':'application/x-www-form-urlencoded'}, body: 'require_public_approval=' + (checked?'1':'0')})`, parse JSON, if `recipients === 0` show a "Nothing pending — no curators to notify." message with Confirm disabled, else set `#notifyCuratorsModalSummary` text to `` `This will email ${recipients} curator${recipients===1?'':'s'} about ${items} item${items===1?'':'s'} across ${groups} group${groups===1?'':'s'}.` `` (plus, when checked, an appended sentence noting the Approved-for-Public instruction is included), then open the modal via Bootstrap's `new bootstrap.Modal(...)`. On `#notifyCuratorsConfirmBtn` click: build a plain `<form method="post">` with a CSRF hidden input and `require_public_approval` hidden input matching the checkbox state at open-time, and submit it to `sendUrl` (full page POST + redirect, not another fetch) so the resulting `messages` banner renders on the normal page reload.

- [ ] **Step 4: Manually verify in the browser**

Run the dev server, log in as a catalog Admin, open `/catalogs/<pk>/curation/`, confirm: card renders only for Admin; toggling the checkbox and clicking the button opens the modal with live counts; Cancel closes with no request sent; Confirm sends and redirects back with a success banner; a non-admin visiting `/catalogs/<pk>/curation/` never sees the card.

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/templates/catalog-curation.html pipes/catalog/static/js/notify-curators.js
git commit -m "feat: add notify-curators card and modal to curation page"
```

---

## Self-Review Notes

- **Spec coverage:** card placement/copy/checkbox (Task 4), modal with live AJAX counts (Task 3 + 4), recipient resolution + dedup + status filter + blank-email exclusion (Task 1), email content/grouping/kind-label/links/public-approval note (Task 2), partial-failure handling + accurate success-count banner (Task 2 Step 5, Task 3 Step 4), Admin-only gating (Task 3 Steps 1/3/4) — all covered.
- **Review Focus:** all five items have an owning task/test — ungrouped-without-persisted-scope-row (Task 1 Step 7), dual-scope dedup (Task 1 Step 7), blank-email exclusion (Task 1 Step 7), live-recompute-on-toggle (Task 1 tests covering both `require_public_approval` values directly, exercised again at the view layer in Task 3), non-admin 403 (Task 3 Step 1).
- Task 4 has no automated test — template/JS wiring only, consistent with how this codebase's other HTMX/JS-driven UI (e.g. `metadata-form.js`) ships without a dedicated JS test suite; verification is manual per its Step 4.
