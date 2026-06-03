# Domain Entity Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create the `pipes/domain` app with `Entity`, `EntityVersion`, `EntityRelationship` models, traversal queries, and diagram serializer; add `family` to `ConfigRecord` and `DiagramRecord`; add `target_entity` FK to `OriginRecord`.

**Architecture:** `pipes/domain` is a pure data layer — models, queries, serializers, no views or templates. `configs` and `diagrams` will depend on it; it depends only on `pipes.access` (for `ancestors_with_bindings`). Changes to `ConfigRecord`, `DiagramRecord`, and `OriginRecord` are additive (Phase 1 migration strategy — existing columns stay).

**Tech Stack:** Django 6, PostgreSQL (recursive CTEs), Django ORM, pytest via `manage.py test`

---

## Out of Scope (Separate Plans)

The following are **not** in this plan:
- Config submit path writing to `Entity`/`EntityVersion` (separate plan)
- Diagram lazy-save write path with temp IDs (separate plan)
- Node palette API endpoint (separate plan)
- Entity detail page with publish-version action (separate plan)
- Access enforcement at views layer (separate plan)

---

## File Map

| File | Action | Purpose |
|---|---|---|
| `pipes/domain/__init__.py` | Create | App package |
| `pipes/domain/apps.py` | Create | AppConfig |
| `pipes/domain/models.py` | Create | Entity, EntityVersion, EntityRelationship |
| `pipes/domain/queries.py` | Create | downstream, upstream, reachability_check, ancestors_with_bindings |
| `pipes/domain/serializers.py` | Create | serialize_diagram |
| `pipes/domain/admin.py` | Create | Admin registrations |
| `pipes/domain/migrations/` | Create | Django migrations |
| `pipes/domain/tests/__init__.py` | Create | Test package |
| `pipes/domain/tests/test_models.py` | Create | Model tests |
| `pipes/domain/tests/test_queries.py` | Create | Query tests |
| `pipes/domain/tests/test_serializers.py` | Create | Serializer tests |
| `pipes/settings/base.py` | Modify | Add `pipes.domain` to INSTALLED_APPS |
| `pipes/configs/models.py` | Modify | Add `family` field |
| `pipes/configs/migrations/` | Create | Migration for family field |
| `pipes/diagrams/models.py` | Modify | Add `family` field + `entities` M2M |
| `pipes/diagrams/migrations/` | Create | Migration for family + entities |
| `pipes/origins/models.py` | Modify | Add `target_entity` FK |
| `pipes/origins/migrations/` | Create | Migration for target_entity |

---

## Task 1: App Scaffolding + INSTALLED_APPS

**Files:**
- Create: `pipes/domain/__init__.py`
- Create: `pipes/domain/apps.py`
- Modify: `pipes/settings/base.py`

- [ ] **Step 1: Create the domain app directory and files**

```bash
mkdir -p pipes/domain/migrations pipes/domain/tests
touch pipes/domain/__init__.py
touch pipes/domain/migrations/__init__.py
touch pipes/domain/tests/__init__.py
```

- [ ] **Step 2: Create `pipes/domain/apps.py`**

```python
from django.apps import AppConfig


class DomainConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'pipes.domain'
```

- [ ] **Step 3: Add to INSTALLED_APPS in `pipes/settings/base.py`**

Add `"pipes.domain"` after `"pipes.configs"` in the custom apps section:

```python
    # Custom apps
    "pipes.access",
    "pipes.accounts",
    "pipes.catalog",
    "pipes.configs",
    "pipes.diagrams",
    "pipes.docs",
    "pipes.domain",          # ← add this
    "pipes.home",
    "pipes.origins",
    "pipes.project",
    "pipes.workspace",
```

- [ ] **Step 4: Verify Django recognises the app**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 5: Commit**

```bash
git add pipes/domain/ pipes/settings/base.py
git commit -m "feat(domain): scaffold pipes.domain app"
```

---

## Task 2: Entity Model

**Files:**
- Create: `pipes/domain/models.py`
- Create: `pipes/domain/tests/test_models.py`
- Create: `pipes/domain/migrations/0001_initial.py` (via makemigrations)

- [ ] **Step 1: Write the failing test**

Create `pipes/domain/tests/test_models.py`:

```python
from django.contrib.auth.models import User
from django.test import TestCase

from pipes.domain.models import Entity


def make_user(username):
    return User.objects.create_user(
        username=username, password='pass', email=f'{username}@example.com'
    )


class EntityModelTest(TestCase):
    def test_entity_creation(self):
        user = make_user('alice')
        entity = Entity.objects.create(
            family='default', kind='project', name='My Project', created_by=user
        )
        self.assertEqual(entity.family, 'default')
        self.assertEqual(entity.kind, 'project')
        self.assertEqual(entity.name, 'My Project')
        self.assertEqual(entity.created_by, user)

    def test_entity_str(self):
        entity = Entity.objects.create(family='default', kind='project', name='Proj A')
        self.assertEqual(str(entity), 'default/project: Proj A')

    def test_current_version_none_when_no_versions(self):
        entity = Entity.objects.create(family='default', kind='project', name='Proj A')
        self.assertIsNone(entity.current_version)

    def test_family_kind_index_exists(self):
        index_names = [i.name for i in Entity._meta.indexes]
        self.assertTrue(any('family' in n and 'kind' in n for n in index_names))
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_models --settings pipes.settings.local
```

Expected: `ImportError` — `pipes.domain.models` does not exist yet.

- [ ] **Step 3: Create `pipes/domain/models.py` with Entity**

```python
from django.contrib.auth.models import User
from django.db import models


class Entity(models.Model):
    family = models.CharField(max_length=100)
    kind = models.CharField(max_length=100)
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )

    class Meta:
        verbose_name = 'Entity'
        verbose_name_plural = 'Entities'
        db_table = 'pipes_domain_entity'
        indexes = [
            models.Index(fields=['family', 'kind'], name='pipes_domain_entity_family_kind_idx'),
        ]

    @property
    def current_version(self):
        return self.versions.filter(is_current=True).first()

    def __str__(self):
        return f"{self.family}/{self.kind}: {self.name}"
```

- [ ] **Step 4: Generate and run migration**

```bash
docker compose exec app python manage.py makemigrations domain --settings pipes.settings.local
docker compose exec app python manage.py migrate --settings pipes.settings.local
```

Expected: Migration created at `pipes/domain/migrations/0001_initial.py`. Migrate runs without errors.

- [ ] **Step 5: Run test to verify it passes**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_models --settings pipes.settings.local
```

Expected: 4 tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/domain/models.py pipes/domain/migrations/ pipes/domain/tests/test_models.py
git commit -m "feat(domain): add Entity model"
```

---

## Task 3: EntityVersion Model

**Files:**
- Modify: `pipes/domain/models.py`
- Modify: `pipes/domain/tests/test_models.py`
- Create: `pipes/domain/migrations/0002_entityversion.py` (via makemigrations)

- [ ] **Step 1: Write the failing tests**

Append to `pipes/domain/tests/test_models.py`:

```python
from pipes.domain.models import Entity, EntityVersion


class EntityVersionModelTest(TestCase):
    def setUp(self):
        self.entity = Entity.objects.create(
            family='default', kind='project', name='Proj A'
        )

    def test_entity_version_creation(self):
        ev = EntityVersion.objects.create(
            entity=self.entity,
            version=1,
            schema_version='v1',
            metadata={'name': 'Proj A', 'description': 'First version'},
            is_current=True,
        )
        self.assertEqual(ev.entity, self.entity)
        self.assertEqual(ev.version, 1)
        self.assertTrue(ev.is_current)
        self.assertEqual(ev.schema_version, 'v1')

    def test_entity_current_version_property(self):
        EntityVersion.objects.create(
            entity=self.entity, version=1, metadata={'name': 'v1'}, is_current=False
        )
        current = EntityVersion.objects.create(
            entity=self.entity, version=2, metadata={'name': 'v2'}, is_current=True
        )
        self.assertEqual(self.entity.current_version, current)

    def test_entity_version_unique_together(self):
        EntityVersion.objects.create(
            entity=self.entity, version=1, metadata={'name': 'v1'}, is_current=True
        )
        from django.db import IntegrityError
        with self.assertRaises(IntegrityError):
            EntityVersion.objects.create(
                entity=self.entity, version=1, metadata={'name': 'dup'}, is_current=False
            )

    def test_entity_version_str(self):
        ev = EntityVersion.objects.create(
            entity=self.entity, version=1, metadata={'name': 'Proj A'}, is_current=True
        )
        self.assertIn('v1', str(ev))
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_models.EntityVersionModelTest --settings pipes.settings.local
```

Expected: `ImportError` — `EntityVersion` not defined yet.

- [ ] **Step 3: Add EntityVersion to `pipes/domain/models.py`**

Append after the `Entity` class:

```python
class EntityVersion(models.Model):
    entity = models.ForeignKey(
        Entity,
        on_delete=models.CASCADE,
        related_name='versions',
        verbose_name='Entity',
    )
    version = models.PositiveIntegerField(verbose_name='Version')
    schema_version = models.CharField(
        max_length=20, default='v1', verbose_name='Schema Version'
    )
    metadata = models.JSONField(verbose_name='Metadata')
    is_current = models.BooleanField(default=True, verbose_name='Is Current')
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )
    note = models.TextField(blank=True, verbose_name='Note')

    class Meta:
        verbose_name = 'Entity Version'
        verbose_name_plural = 'Entity Versions'
        db_table = 'pipes_domain_entity_version'
        unique_together = [('entity', 'version')]
        indexes = [
            models.Index(
                fields=['entity', 'is_current'],
                name='pipes_domain_ev_entity_current_idx',
            ),
        ]

    def __str__(self):
        return f"{self.entity} v{self.version}"
```

- [ ] **Step 4: Generate and run migration**

```bash
docker compose exec app python manage.py makemigrations domain --settings pipes.settings.local
docker compose exec app python manage.py migrate --settings pipes.settings.local
```

Expected: New migration created and applied without errors.

- [ ] **Step 5: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_models --settings pipes.settings.local
```

Expected: All tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/domain/models.py pipes/domain/migrations/ pipes/domain/tests/test_models.py
git commit -m "feat(domain): add EntityVersion model"
```

---

## Task 4: EntityRelationship Model

**Files:**
- Modify: `pipes/domain/models.py`
- Modify: `pipes/domain/tests/test_models.py`
- Create: migration (via makemigrations)

- [ ] **Step 1: Write the failing tests**

Append to `pipes/domain/tests/test_models.py`:

```python
from django.db import IntegrityError
from django.db.models.deletion import ProtectedError
from pipes.domain.models import Entity, EntityRelationship


class EntityRelationshipModelTest(TestCase):
    def setUp(self):
        self.project = Entity.objects.create(
            family='default', kind='project', name='My Project'
        )
        self.phase = Entity.objects.create(
            family='default', kind='phase', name='Phase 1'
        )

    def test_relationship_creation(self):
        rel = EntityRelationship.objects.create(
            source=self.project, target=self.phase, label='has_phase'
        )
        self.assertEqual(rel.source, self.project)
        self.assertEqual(rel.target, self.phase)
        self.assertEqual(rel.label, 'has_phase')

    def test_label_is_optional(self):
        rel = EntityRelationship.objects.create(
            source=self.project, target=self.phase
        )
        self.assertEqual(rel.label, '')

    def test_unique_together_source_target(self):
        EntityRelationship.objects.create(source=self.project, target=self.phase)
        with self.assertRaises(IntegrityError):
            EntityRelationship.objects.create(
                source=self.project, target=self.phase, label='different_label'
            )

    def test_delete_source_entity_raises_protected_error(self):
        EntityRelationship.objects.create(source=self.project, target=self.phase)
        with self.assertRaises(ProtectedError):
            self.project.delete()

    def test_delete_target_entity_raises_protected_error(self):
        EntityRelationship.objects.create(source=self.project, target=self.phase)
        with self.assertRaises(ProtectedError):
            self.phase.delete()

    def test_entity_without_relationship_can_be_deleted(self):
        orphan = Entity.objects.create(family='default', kind='model', name='Orphan')
        orphan.delete()
        self.assertFalse(Entity.objects.filter(pk=orphan.pk).exists())

    def test_relationship_str(self):
        rel = EntityRelationship.objects.create(
            source=self.project, target=self.phase, label='has_phase'
        )
        self.assertIn('→', str(rel))
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_models.EntityRelationshipModelTest --settings pipes.settings.local
```

Expected: `ImportError` — `EntityRelationship` not defined yet.

- [ ] **Step 3: Add EntityRelationship to `pipes/domain/models.py`**

Append after `EntityVersion`:

```python
class EntityRelationship(models.Model):
    source = models.ForeignKey(
        Entity,
        on_delete=models.PROTECT,
        related_name='outgoing_relationships',
        verbose_name='Source',
    )
    target = models.ForeignKey(
        Entity,
        on_delete=models.PROTECT,
        related_name='incoming_relationships',
        verbose_name='Target',
    )
    label = models.CharField(
        max_length=100, blank=True, default='', verbose_name='Label'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )

    class Meta:
        verbose_name = 'Entity Relationship'
        verbose_name_plural = 'Entity Relationships'
        db_table = 'pipes_domain_entity_relationship'
        unique_together = [('source', 'target')]
        indexes = [
            models.Index(
                fields=['source', 'label'],
                name='pipes_domain_er_source_label_idx',
            ),
            models.Index(
                fields=['target', 'label'],
                name='pipes_domain_er_target_label_idx',
            ),
        ]

    def __str__(self):
        label_str = f' [{self.label}]' if self.label else ''
        return f"{self.source} → {self.target}{label_str}"
```

- [ ] **Step 4: Generate and run migration**

```bash
docker compose exec app python manage.py makemigrations domain --settings pipes.settings.local
docker compose exec app python manage.py migrate --settings pipes.settings.local
```

Expected: Migration created and applied without errors.

- [ ] **Step 5: Run all domain model tests**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_models --settings pipes.settings.local
```

Expected: All tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/domain/models.py pipes/domain/migrations/ pipes/domain/tests/test_models.py
git commit -m "feat(domain): add EntityRelationship model with PROTECT deletion rules"
```

---

## Task 5: Traversal Queries — downstream, upstream, reachability_check

**Files:**
- Create: `pipes/domain/queries.py`
- Create: `pipes/domain/tests/test_queries.py`

- [ ] **Step 1: Write the failing tests**

Create `pipes/domain/tests/test_queries.py`:

```python
from django.test import TestCase

from pipes.domain.models import Entity, EntityRelationship
from pipes.domain import queries


def make_entity(family='default', kind='project', name='E'):
    return Entity.objects.create(family=family, kind=kind, name=name)


def make_rel(source, target, label=''):
    return EntityRelationship.objects.create(source=source, target=target, label=label)


class DownstreamQueryTest(TestCase):
    def setUp(self):
        # project → phase → model
        self.project = make_entity(kind='project', name='Project')
        self.phase = make_entity(kind='phase', name='Phase')
        self.model = make_entity(kind='model', name='Model')
        make_rel(self.project, self.phase)
        make_rel(self.phase, self.model)

    def test_downstream_direct_child(self):
        result = queries.downstream(self.project)
        self.assertIn(self.phase, result)

    def test_downstream_transitive(self):
        result = queries.downstream(self.project)
        self.assertIn(self.model, result)

    def test_downstream_does_not_include_self(self):
        result = queries.downstream(self.project)
        self.assertNotIn(self.project, result)

    def test_downstream_leaf_is_empty(self):
        result = queries.downstream(self.model)
        self.assertEqual(result.count(), 0)

    def test_downstream_returns_queryset(self):
        result = queries.downstream(self.project)
        self.assertTrue(hasattr(result, 'filter'))


class UpstreamQueryTest(TestCase):
    def setUp(self):
        self.project = make_entity(kind='project', name='Project')
        self.phase = make_entity(kind='phase', name='Phase')
        self.model = make_entity(kind='model', name='Model')
        make_rel(self.project, self.phase)
        make_rel(self.phase, self.model)

    def test_upstream_direct_parent(self):
        result = queries.upstream(self.model)
        self.assertIn(self.phase, result)

    def test_upstream_transitive(self):
        result = queries.upstream(self.model)
        self.assertIn(self.project, result)

    def test_upstream_does_not_include_self(self):
        result = queries.upstream(self.model)
        self.assertNotIn(self.model, result)

    def test_upstream_root_is_empty(self):
        result = queries.upstream(self.project)
        self.assertEqual(result.count(), 0)


class ReachabilityCheckTest(TestCase):
    def setUp(self):
        self.a = make_entity(name='A')
        self.b = make_entity(name='B')
        self.c = make_entity(name='C')
        make_rel(self.a, self.b)
        make_rel(self.b, self.c)

    def test_no_cycle_returns_false(self):
        # Adding d→a would not create a cycle
        d = make_entity(name='D')
        self.assertFalse(queries.reachability_check(d, self.a))

    def test_direct_cycle_returns_true(self):
        # Adding c→a would create a cycle (a→b→c→a)
        self.assertTrue(queries.reachability_check(self.a, self.c))

    def test_unrelated_entities_return_false(self):
        x = make_entity(name='X')
        y = make_entity(name='Y')
        self.assertFalse(queries.reachability_check(x, y))

    def test_self_reference_returns_false(self):
        # source→target where source==target: target cannot reach source (it IS source)
        # reachability_check checks if target can reach source via existing paths
        # no existing path from a to a
        self.assertFalse(queries.reachability_check(self.a, self.a))
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_queries --settings pipes.settings.local
```

Expected: `ImportError` — `pipes.domain.queries` does not exist.

- [ ] **Step 3: Create `pipes/domain/queries.py`**

```python
from django.contrib.auth.models import User
from django.db import connection
from django.db.models import QuerySet

from .models import Entity


def downstream(entity: Entity) -> QuerySet:
    sql = """
        WITH RECURSIVE downstream AS (
            SELECT target_id AS entity_id
            FROM pipes_domain_entity_relationship
            WHERE source_id = %s
            UNION ALL
            SELECT er.target_id
            FROM pipes_domain_entity_relationship er
            JOIN downstream d ON er.source_id = d.entity_id
        )
        SELECT id FROM pipes_domain_entity
        WHERE id IN (SELECT entity_id FROM downstream)
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [entity.pk])
        ids = [row[0] for row in cursor.fetchall()]
    return Entity.objects.filter(pk__in=ids)


def upstream(entity: Entity) -> QuerySet:
    sql = """
        WITH RECURSIVE upstream AS (
            SELECT source_id AS entity_id
            FROM pipes_domain_entity_relationship
            WHERE target_id = %s
            UNION ALL
            SELECT er.source_id
            FROM pipes_domain_entity_relationship er
            JOIN upstream u ON er.target_id = u.entity_id
        )
        SELECT id FROM pipes_domain_entity
        WHERE id IN (SELECT entity_id FROM upstream)
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [entity.pk])
        ids = [row[0] for row in cursor.fetchall()]
    return Entity.objects.filter(pk__in=ids)


def reachability_check(source: Entity, target: Entity) -> bool:
    """Returns True if target can already reach source — adding source→target would create a cycle."""
    return upstream(source).filter(pk=target.pk).exists()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_queries --settings pipes.settings.local
```

Expected: All tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/domain/queries.py pipes/domain/tests/test_queries.py
git commit -m "feat(domain): add downstream, upstream, reachability_check queries"
```

---

## Task 6: Query — ancestors_with_bindings

**Files:**
- Modify: `pipes/domain/queries.py`
- Modify: `pipes/domain/tests/test_queries.py`

- [ ] **Step 1: Write the failing tests**

Append to `pipes/domain/tests/test_queries.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity
from pipes.domain import queries


def make_user(username):
    return User.objects.create_user(
        username=username, password='pass', email=f'{username}@example.com'
    )


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class AncestorsWithBindingsTest(TestCase):
    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = make_user('bob')
        self.project = make_entity(kind='project', name='Project')
        self.phase = make_entity(kind='phase', name='Phase')
        self.model = make_entity(kind='model', name='Model')
        make_rel(self.project, self.phase)
        make_rel(self.phase, self.model)
        self.entity_ct = ContentType.objects.get_for_model(Entity)

    def test_user_binding_on_ancestor_found(self):
        UserResourceBinding.objects.create(
            content_type=self.entity_ct,
            object_id=self.project.pk,
            user=self.user,
            role=self.viewer_role,
        )
        result = queries.ancestors_with_bindings(self.model, self.user)
        self.assertIn(self.project, result)

    def test_group_binding_on_ancestor_found(self):
        group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=group, role=self.viewer_role)
        GroupResourceBinding.objects.create(
            content_type=self.entity_ct,
            object_id=self.project.pk,
            group=group,
        )
        result = queries.ancestors_with_bindings(self.model, self.user)
        self.assertIn(self.project, result)

    def test_no_bindings_returns_empty(self):
        result = queries.ancestors_with_bindings(self.model, self.user)
        self.assertEqual(result.count(), 0)

    def test_binding_on_unrelated_entity_not_returned(self):
        other = make_entity(kind='project', name='Other Project')
        UserResourceBinding.objects.create(
            content_type=self.entity_ct,
            object_id=other.pk,
            user=self.user,
            role=self.viewer_role,
        )
        result = queries.ancestors_with_bindings(self.model, self.user)
        self.assertNotIn(other, result)

    def test_binding_on_self_is_returned(self):
        UserResourceBinding.objects.create(
            content_type=self.entity_ct,
            object_id=self.model.pk,
            user=self.user,
            role=self.viewer_role,
        )
        result = queries.ancestors_with_bindings(self.model, self.user)
        self.assertIn(self.model, result)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_queries.AncestorsWithBindingsTest --settings pipes.settings.local
```

Expected: `AttributeError` — `ancestors_with_bindings` not defined.

- [ ] **Step 3: Add `ancestors_with_bindings` to `pipes/domain/queries.py`**

Append to `queries.py`:

```python
def ancestors_with_bindings(entity: Entity, user: User) -> QuerySet:
    """Returns entity + ancestor entities that have a binding for the given user."""
    from django.contrib.contenttypes.models import ContentType
    from pipes.access.models import GroupResourceBinding, UserResourceBinding

    ancestor_ids = list(upstream(entity).values_list('pk', flat=True))
    ancestor_ids.append(entity.pk)

    entity_ct = ContentType.objects.get_for_model(Entity)

    user_bound_ids = list(
        UserResourceBinding.objects.filter(
            content_type=entity_ct,
            object_id__in=ancestor_ids,
            user=user,
        ).values_list('object_id', flat=True)
    )
    group_bound_ids = list(
        GroupResourceBinding.objects.filter(
            content_type=entity_ct,
            object_id__in=ancestor_ids,
            group__memberships__user=user,
        ).values_list('object_id', flat=True)
    )

    bound_ids = set(user_bound_ids + group_bound_ids)
    return Entity.objects.filter(pk__in=bound_ids)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_queries --settings pipes.settings.local
```

Expected: All tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/domain/queries.py pipes/domain/tests/test_queries.py
git commit -m "feat(domain): add ancestors_with_bindings query"
```

---

## Task 7: ConfigRecord — Add family Field

**Files:**
- Modify: `pipes/configs/models.py`
- Create: `pipes/configs/migrations/<next>.py` (via makemigrations)

- [ ] **Step 1: Write the failing test**

Check the existing configs test file location:

```bash
ls pipes/configs/tests/
```

Add to `pipes/configs/tests/` (create `test_config_family.py`):

```python
from django.contrib.auth.models import User
from django.test import TestCase

from pipes.configs.models import ConfigRecord


class ConfigRecordFamilyTest(TestCase):
    def test_family_field_exists(self):
        record = ConfigRecord.objects.create(
            name='test-config',
            format='TOML',
            family='default',
        )
        self.assertEqual(record.family, 'default')

    def test_family_defaults_to_default(self):
        record = ConfigRecord.objects.create(name='test-config-2', format='TOML')
        self.assertEqual(record.family, 'default')
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.configs.tests.test_config_family --settings pipes.settings.local
```

Expected: `FieldError` or `TypeError` — `family` field does not exist.

- [ ] **Step 3: Add `family` to `pipes/configs/models.py`**

Add after the `format` field:

```python
    family = models.CharField(
        verbose_name='Family',
        max_length=100,
        default='default',
    )
```

- [ ] **Step 4: Generate and run migration**

```bash
docker compose exec app python manage.py makemigrations configs --settings pipes.settings.local
docker compose exec app python manage.py migrate --settings pipes.settings.local
```

Expected: Migration created and applied. The migration sets `default='default'` for existing rows.

- [ ] **Step 5: Run test to verify it passes**

```bash
docker compose exec app python manage.py test pipes.configs.tests.test_config_family --settings pipes.settings.local
```

Expected: Both tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/configs/models.py pipes/configs/migrations/ pipes/configs/tests/test_config_family.py
git commit -m "feat(configs): add family field to ConfigRecord"
```

---

## Task 8: DiagramRecord — Add family Field and entities M2M

**Files:**
- Modify: `pipes/diagrams/models.py`
- Create: migration (via makemigrations)

- [ ] **Step 1: Write the failing tests**

Check existing diagram tests:

```bash
ls pipes/diagrams/
```

Create `pipes/diagrams/tests/test_diagram_family.py` (create `tests/` dir if needed):

```bash
mkdir -p pipes/diagrams/tests && touch pipes/diagrams/tests/__init__.py
```

```python
from django.test import TestCase

from pipes.diagrams.models import DiagramRecord
from pipes.domain.models import Entity


class DiagramRecordFamilyTest(TestCase):
    def test_family_field_exists(self):
        diagram = DiagramRecord.objects.create(name='Diagram A', family='default')
        self.assertEqual(diagram.family, 'default')

    def test_entities_m2m_exists(self):
        diagram = DiagramRecord.objects.create(name='Diagram B', family='default')
        entity = Entity.objects.create(family='default', kind='project', name='Proj')
        diagram.entities.add(entity)
        self.assertIn(entity, diagram.entities.all())

    def test_entities_m2m_remove(self):
        diagram = DiagramRecord.objects.create(name='Diagram C', family='default')
        entity = Entity.objects.create(family='default', kind='project', name='Proj2')
        diagram.entities.add(entity)
        diagram.entities.remove(entity)
        self.assertNotIn(entity, diagram.entities.all())
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.diagrams.tests.test_diagram_family --settings pipes.settings.local
```

Expected: `FieldError` — fields do not exist yet.

- [ ] **Step 3: Add `family` and `entities` to `pipes/diagrams/models.py`**

Add after `name`:

```python
    family = models.CharField(
        verbose_name='Family',
        max_length=100,
        default='default',
    )
    entities = models.ManyToManyField(
        'domain.Entity',
        blank=True,
        verbose_name='Entities',
        related_name='diagrams',
    )
```

- [ ] **Step 4: Generate and run migration**

```bash
docker compose exec app python manage.py makemigrations diagrams --settings pipes.settings.local
docker compose exec app python manage.py migrate --settings pipes.settings.local
```

Expected: Migration created and applied without errors.

- [ ] **Step 5: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.diagrams.tests.test_diagram_family --settings pipes.settings.local
```

Expected: All 3 tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/diagrams/models.py pipes/diagrams/migrations/ pipes/diagrams/tests/
git commit -m "feat(diagrams): add family field and entities M2M to DiagramRecord"
```

---

## Task 9: OriginRecord — Add target_entity FK

**Files:**
- Modify: `pipes/origins/models.py`
- Create: migration (via makemigrations)

- [ ] **Step 1: Write the failing test**

Create `pipes/origins/tests/test_origin_entity.py` (check if tests dir exists first):

```bash
ls pipes/origins/
```

If no `tests/` directory:
```bash
mkdir -p pipes/origins/tests && touch pipes/origins/tests/__init__.py
```

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.configs.models import ConfigRecord
from pipes.domain.models import Entity
from pipes.origins.models import OriginRecord


class OriginRecordTargetEntityTest(TestCase):
    def test_target_entity_field_exists(self):
        config = ConfigRecord.objects.create(name='cfg-1', format='TOML')
        entity = Entity.objects.create(family='default', kind='project', name='Proj')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        record = OriginRecord.objects.create(
            source_content_type=ct,
            source_object_id=config.pk,
            target_entity=entity,
        )
        self.assertEqual(record.target_entity, entity)

    def test_target_entity_set_null_on_entity_delete(self):
        config = ConfigRecord.objects.create(name='cfg-2', format='TOML')
        entity = Entity.objects.create(family='default', kind='project', name='Proj2')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        record = OriginRecord.objects.create(
            source_content_type=ct,
            source_object_id=config.pk,
            target_entity=entity,
        )
        # Entity has no relationships or catalog entries, so delete is allowed
        entity.delete()
        record.refresh_from_db()
        self.assertIsNone(record.target_entity)

    def test_target_entity_nullable(self):
        config = ConfigRecord.objects.create(name='cfg-3', format='TOML')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        record = OriginRecord.objects.create(
            source_content_type=ct,
            source_object_id=config.pk,
            target_entity=None,
        )
        self.assertIsNone(record.target_entity)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.origins.tests.test_origin_entity --settings pipes.settings.local
```

Expected: `TypeError` — `target_entity` field does not exist.

- [ ] **Step 3: Add `target_entity` FK to `pipes/origins/models.py`**

Add after the `target` GenericForeignKey (keep existing generic FK fields — additive only):

```python
    target_entity = models.ForeignKey(
        'domain.Entity',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='origin_records',
        verbose_name='Target Entity',
    )
```

Also update `unique_together` — remove the target generic FK constraint since `target_entity` is the new discriminator. Change the Meta:

```python
    class Meta:
        verbose_name = 'Origin Record'
        verbose_name_plural = 'Origin Records'
        db_table = 'pipes_origin_records'
        indexes = [
            models.Index(fields=['source_content_type', 'source_object_id']),
            models.Index(fields=['target_content_type', 'target_object_id']),
        ]
```

(Remove `unique_together` — it constrained the old generic target, which is now replaced by `target_entity`. The old constraint was `('target_content_type', 'target_object_id')`. Removing it allows the old columns to stay without conflicting.)

- [ ] **Step 4: Generate and run migration**

```bash
docker compose exec app python manage.py makemigrations origins --settings pipes.settings.local
docker compose exec app python manage.py migrate --settings pipes.settings.local
```

Expected: Migration created and applied without errors.

- [ ] **Step 5: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.origins.tests.test_origin_entity --settings pipes.settings.local
```

Expected: All 3 tests pass.

- [ ] **Step 6: Run existing origins tests to ensure no regressions**

```bash
docker compose exec app python manage.py test pipes.origins --settings pipes.settings.local
```

Expected: All tests pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/origins/models.py pipes/origins/migrations/ pipes/origins/tests/
git commit -m "feat(origins): add target_entity FK to OriginRecord"
```

---

## Task 10: serializers.py — serialize_diagram

**Files:**
- Create: `pipes/domain/serializers.py`
- Create: `pipes/domain/tests/test_serializers.py`

- [ ] **Step 1: Write the failing tests**

Create `pipes/domain/tests/test_serializers.py`:

```python
from django.test import TestCase

from pipes.diagrams.models import DiagramRecord
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.serializers import serialize_diagram


def make_entity(kind='project', name='E'):
    return Entity.objects.create(family='default', kind=kind, name=name)


def make_version(entity, version=1, metadata=None):
    return EntityVersion.objects.create(
        entity=entity,
        version=version,
        metadata=metadata or {'name': entity.name},
        is_current=True,
    )


class SerializeDiagramTest(TestCase):
    def setUp(self):
        self.diagram = DiagramRecord.objects.create(name='Test Diagram', family='default')
        self.project = make_entity(kind='project', name='Project A')
        self.phase = make_entity(kind='phase', name='Phase 1')
        make_version(self.project)
        make_version(self.phase)
        EntityRelationship.objects.create(source=self.project, target=self.phase)
        self.diagram.entities.add(self.project, self.phase)

    def test_returns_nodes_and_edges_keys(self):
        result = serialize_diagram(self.diagram)
        self.assertIn('nodes', result)
        self.assertIn('edges', result)

    def test_nodes_count_matches_entities(self):
        result = serialize_diagram(self.diagram)
        self.assertEqual(len(result['nodes']), 2)

    def test_node_has_required_fields(self):
        result = serialize_diagram(self.diagram)
        node = next(n for n in result['nodes'] if n['id'] == str(self.project.pk))
        self.assertIn('id', node)
        self.assertIn('type', node)
        self.assertIn('position', node)
        self.assertIn('data', node)
        self.assertEqual(node['type'], 'project')
        self.assertIn('_version', node['data'])

    def test_edges_count_matches_relationships(self):
        result = serialize_diagram(self.diagram)
        self.assertEqual(len(result['edges']), 1)

    def test_edge_has_required_fields(self):
        result = serialize_diagram(self.diagram)
        edge = result['edges'][0]
        self.assertIn('id', edge)
        self.assertIn('source', edge)
        self.assertIn('target', edge)
        self.assertIn('label', edge)
        self.assertEqual(edge['source'], str(self.project.pk))
        self.assertEqual(edge['target'], str(self.phase.pk))

    def test_layout_positions_applied(self):
        self.diagram.layout = {
            'nodes': {str(self.project.pk): {'x': 100, 'y': 200}}
        }
        self.diagram.save()
        result = serialize_diagram(self.diagram)
        node = next(n for n in result['nodes'] if n['id'] == str(self.project.pk))
        self.assertEqual(node['position']['x'], 100)
        self.assertEqual(node['position']['y'], 200)

    def test_empty_diagram_returns_empty_lists(self):
        empty_diagram = DiagramRecord.objects.create(name='Empty', family='default')
        result = serialize_diagram(empty_diagram)
        self.assertEqual(result['nodes'], [])
        self.assertEqual(result['edges'], [])

    def test_only_current_version_used(self):
        # Add an older non-current version
        EntityVersion.objects.filter(entity=self.project).update(is_current=False)
        EntityVersion.objects.create(
            entity=self.project, version=2,
            metadata={'name': 'Project A v2'}, is_current=True
        )
        result = serialize_diagram(self.diagram)
        node = next(n for n in result['nodes'] if n['id'] == str(self.project.pk))
        self.assertEqual(node['data']['_version'], 2)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_serializers --settings pipes.settings.local
```

Expected: `ImportError` — `pipes.domain.serializers` does not exist.

- [ ] **Step 3: Create `pipes/domain/serializers.py`**

```python
from .models import Entity, EntityRelationship, EntityVersion


def serialize_diagram(diagram) -> dict:
    entity_ids = list(diagram.entities.values_list('id', flat=True))
    if not entity_ids:
        return {'nodes': [], 'edges': []}

    versions = EntityVersion.objects.filter(
        entity_id__in=entity_ids,
        is_current=True,
    ).select_related('entity')

    relationships = EntityRelationship.objects.filter(
        source_id__in=entity_ids,
        target_id__in=entity_ids,
    ).values()

    layout = diagram.layout

    nodes = [
        {
            'id': str(v.entity_id),
            'type': v.entity.kind,
            'position': {
                'x': layout.get('nodes', {}).get(str(v.entity_id), {}).get('x', 0),
                'y': layout.get('nodes', {}).get(str(v.entity_id), {}).get('y', 0),
            },
            'data': {**v.metadata, '_version': v.version},
        }
        for v in versions
    ]

    edges = [
        {
            'id': str(r['id']),
            'source': str(r['source_id']),
            'target': str(r['target_id']),
            'label': r['label'],
            **layout.get('edges', {}).get(str(r['id']), {}),
        }
        for r in relationships
    ]

    return {'nodes': nodes, 'edges': edges}
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_serializers --settings pipes.settings.local
```

Expected: All 8 tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/domain/serializers.py pipes/domain/tests/test_serializers.py
git commit -m "feat(domain): add serialize_diagram serializer"
```

---

## Task 11: Admin Registration

**Files:**
- Create: `pipes/domain/admin.py`

- [ ] **Step 1: Create `pipes/domain/admin.py`**

```python
from django.contrib import admin

from .models import Entity, EntityRelationship, EntityVersion


@admin.register(Entity)
class EntityAdmin(admin.ModelAdmin):
    list_display = ['id', 'family', 'kind', 'name', 'created_at', 'created_by']
    list_filter = ['family', 'kind']
    search_fields = ['name', 'family', 'kind']
    readonly_fields = ['created_at', 'created_by']


@admin.register(EntityVersion)
class EntityVersionAdmin(admin.ModelAdmin):
    list_display = ['id', 'entity', 'version', 'schema_version', 'is_current', 'created_at']
    list_filter = ['is_current', 'schema_version']
    search_fields = ['entity__name']
    readonly_fields = ['created_at', 'created_by']


@admin.register(EntityRelationship)
class EntityRelationshipAdmin(admin.ModelAdmin):
    list_display = ['id', 'source', 'target', 'label', 'created_at']
    search_fields = ['source__name', 'target__name', 'label']
    readonly_fields = ['created_at', 'created_by']
```

- [ ] **Step 2: Verify admin loads without errors**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 3: Commit**

```bash
git add pipes/domain/admin.py
git commit -m "feat(domain): register domain models in admin"
```

---

## Task 12: Full Test Suite

- [ ] **Step 1: Run all domain tests**

```bash
docker compose exec app python manage.py test pipes.domain --settings pipes.settings.local
```

Expected: All tests pass, no errors.

- [ ] **Step 2: Run full project test suite to check for regressions**

```bash
docker compose exec app python manage.py test --settings pipes.settings.local
```

Expected: All tests pass.

- [ ] **Step 3: Commit if any fixes were needed**

```bash
git add -p
git commit -m "fix(domain): address regressions found in full test suite"
```
