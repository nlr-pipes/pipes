# Update Impact Plan Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a three-mode attribute panel to the pipeline viewers that walks the full entity DAG before applying any metadata change, surfaces warnings and conflicts, and requires user confirmation before writing to the database.

**Architecture:** A `FieldUpdatePolicy` Protocol in `pipes/domain/impact.py` defines the interface; per-kind policy classes in `pipes/family/contrib/default/policies/` implement the date-containment logic; `ImpactAnalyzer` walks the DAG and dispatches to policies. Two new DRF API endpoints (`ImpactAnalyzeAPI`, `ImpactApplyAPI`) serve the pipeline frontend. `AttributePanel.jsx` gains a three-mode state machine (`view → edit → impact`) with a `RecursiveFieldEditor` and `ImpactPlanPanel`.

**Tech Stack:** Python 3.11, Django 5, Django REST Framework, Pydantic v2, React 19, `@xyflow/react`, Webpack 5. Tests run via `docker compose exec app python manage.py test <path> --settings pipes.settings.local`.

## Global Constraints

- All Django tests run inside Docker: `docker compose exec app python manage.py test <test_path> --settings pipes.settings.local`
- No new Django models or migrations required
- RBAC: Editor (`min_level=3`) required for ImpactAnalyzeAPI and ImpactApplyAPI; check via `user_has_role_on_object(request.user, entity, min_level=3)` — but entity here is the *changed* entity, not the project. Use `upstream()` to find the parent project for the RBAC check only if needed; for Phase 1 just check on the entity itself.
- All new Python files go in the paths specified — do not create extra abstraction files
- Policy layer mirrors validator layer: `pipes/family/contrib/default/policies/` exactly
- `get_update_policy_class` in `pipes/family/utils.py` follows exact same pattern as `get_validator_class`
- Webpack rebuild: `docker compose exec webpack sh -c "cd /app/reactflow && node_modules/.bin/webpack --config webpack.config.js --mode development"`
- Dates in metadata are ISO strings (e.g. `"2026-01-01T00:00:00"` or `"2026-01-01"`) — compare as strings lexicographically (ISO 8601 sorts correctly) or parse with `datetime.fromisoformat`

---

## File Map

**New files — Python:**
- `pipes/domain/impact.py` — `FieldUpdatePolicy` Protocol, `ImpactRow`, `ImpactPlan`, `ImpactAnalyzer`
- `pipes/family/common/policies.py` — `BaseUpdatePolicy`
- `pipes/family/contrib/default/policies/__init__.py` — empty
- `pipes/family/contrib/default/policies/DefaultUpdatePolicy.py` — orchestrator
- `pipes/family/contrib/default/policies/ProjectUpdatePolicy.py`
- `pipes/family/contrib/default/policies/ProjectRunUpdatePolicy.py`
- `pipes/family/contrib/default/policies/ModelUpdatePolicy.py`
- `pipes/family/contrib/default/policies/ModelRunUpdatePolicy.py`
- `pipes/family/contrib/default/policies/DatasetUpdatePolicy.py`
- `pipes/family/contrib/default/policies/TaskUpdatePolicy.py`
- `pipes/myspace/apis/ImpactAnalyzeAPI.py`
- `pipes/myspace/apis/ImpactApplyAPI.py`

**Modified files — Python:**
- `pipes/family/utils.py` — add `get_update_policy_class(family)`
- `pipes/myspace/urls.py` — two new URL patterns

**New files — tests:**
- `pipes/domain/tests/test_impact.py` — ImpactAnalyzer + ImpactRow + ImpactPlan
- `pipes/family/contrib/default/tests/test_policies.py` — per-kind policy logic
- `pipes/myspace/tests/test_impact_apis.py` — ImpactAnalyzeAPI + ImpactApplyAPI

**Modified files — React:**
- `reactflow/src/common/AttributePanel.jsx` — three-mode state machine, RecursiveFieldEditor, ImpactPlanPanel
- `reactflow/src/common/nodes/BaseNode.jsx` — `_highlight` border/shadow
- `reactflow/src/project-pipeline/ProjectPipelineViewer.jsx` — `nodeHighlights`, `onHighlightsChange`, `onNodeDataUpdated`
- `reactflow/src/project-run-pipeline/ProjectRunPipelineViewer.jsx` — same additions

---

## Task 1: `ImpactRow`, `ImpactPlan` dataclasses and `FieldUpdatePolicy` Protocol

**Files:**
- Create: `pipes/domain/impact.py`
- Create: `pipes/domain/tests/test_impact.py`

**Interfaces:**
- Produces:
  - `ImpactRow(entity_id, entity_name, kind, direction, field, current_value, impact, message)`
  - `ImpactPlan(entity, change_summary, impacts, can_apply)` with `.to_dict() -> dict`
  - `FieldUpdatePolicy` Protocol with `check_as_upstream(entity, proposed, child, child_metadata) -> list[ImpactRow]` and `check_as_downstream(entity, entity_metadata, parent, proposed) -> list[ImpactRow]`

- [ ] **Step 1: Write the failing test**

```python
# pipes/domain/tests/test_impact.py
from django.test import TestCase
from pipes.domain.impact import ImpactRow, ImpactPlan
from pipes.domain.models import Entity, EntityVersion


def make_entity(kind='project', name='E'):
    e = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(entity=e, version=1, metadata={'name': name}, is_current=True)
    return e


class ImpactRowTest(TestCase):
    def test_fields(self):
        row = ImpactRow(
            entity_id=1, entity_name='Run A', kind='project_run',
            direction='downstream', field='scheduled_start',
            current_value='2026-01-01', impact='warning',
            message='start before proposed',
        )
        self.assertEqual(row.entity_id, 1)
        self.assertEqual(row.impact, 'warning')

    def test_to_dict(self):
        row = ImpactRow(
            entity_id=2, entity_name='Run B', kind='project_run',
            direction='downstream', field='scheduled_end',
            current_value='2027-01-01', impact='conflict',
            message='end after proposed',
        )
        d = row.to_dict()
        self.assertEqual(d['entity_id'], 2)
        self.assertEqual(d['impact'], 'conflict')
        self.assertIn('message', d)


class ImpactPlanTest(TestCase):
    def test_can_apply_no_conflicts(self):
        project = make_entity(kind='project', name='P')
        row = ImpactRow(
            entity_id=99, entity_name='Run', kind='project_run',
            direction='downstream', field='scheduled_start',
            current_value='2026-01-01', impact='warning',
            message='soft warning',
        )
        plan = ImpactPlan(
            entity=project,
            change_summary=[{'field': 'scheduled_start', 'from': '2025-01-01', 'to': '2026-01-01'}],
            impacts=[row],
            can_apply=True,
        )
        d = plan.to_dict()
        self.assertTrue(d['can_apply'])
        self.assertEqual(len(d['impacts']), 1)
        self.assertEqual(d['entity_id'], project.pk)

    def test_can_apply_false_when_conflict(self):
        project = make_entity(kind='project', name='P2')
        row = ImpactRow(
            entity_id=88, entity_name='Run C', kind='project_run',
            direction='downstream', field='scheduled_end',
            current_value='2027-01-01', impact='conflict',
            message='hard conflict',
        )
        plan = ImpactPlan(
            entity=project,
            change_summary=[],
            impacts=[row],
            can_apply=False,
        )
        self.assertFalse(plan.can_apply)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_impact --settings pipes.settings.local
```

Expected: `ImportError: cannot import name 'ImpactRow' from 'pipes.domain.impact'`

- [ ] **Step 3: Implement `pipes/domain/impact.py`**

```python
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Any, Literal, TYPE_CHECKING

if TYPE_CHECKING:
    from pipes.domain.models import Entity


@dataclass
class ImpactRow:
    entity_id:     int
    entity_name:   str
    kind:          str
    direction:     Literal['upstream', 'downstream']
    field:         str | None
    current_value: Any
    impact:        Literal['warning', 'conflict']
    message:       str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ImpactPlan:
    entity:         Any   # Entity — avoid circular import at module level
    change_summary: list[dict] = field(default_factory=list)
    impacts:        list[ImpactRow] = field(default_factory=list)
    can_apply:      bool = True

    def to_dict(self) -> dict:
        return {
            'entity_id':      self.entity.pk,
            'entity_kind':    self.entity.kind,
            'entity_name':    self.entity.name,
            'change_summary': self.change_summary,
            'impacts':        [r.to_dict() for r in self.impacts],
            'can_apply':      self.can_apply,
        }


class FieldUpdatePolicy:
    """Base protocol / no-op implementation. Subclass and override as needed."""

    def check_as_upstream(
        self,
        entity: Any,
        proposed: dict,
        child: Any,
        child_metadata: dict,
    ) -> list[ImpactRow]:
        """Called when `entity` is being changed and `child` is downstream."""
        return []

    def check_as_downstream(
        self,
        entity: Any,
        entity_metadata: dict,
        parent: Any,
        proposed: dict,
    ) -> list[ImpactRow]:
        """Called when `parent` is being changed and `entity` is upstream."""
        return []
```

- [ ] **Step 4: Run test to verify it passes**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_impact --settings pipes.settings.local
```

Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add pipes/domain/impact.py pipes/domain/tests/test_impact.py
git commit -m "feat: add ImpactRow, ImpactPlan, FieldUpdatePolicy to domain/impact.py"
```

---

## Task 2: `BaseUpdatePolicy` and `get_update_policy_class`

**Files:**
- Create: `pipes/family/common/policies.py`
- Modify: `pipes/family/utils.py`

**Interfaces:**
- Consumes: `FieldUpdatePolicy` from `pipes/domain/impact.py`
- Produces:
  - `BaseUpdatePolicy` — concrete no-op base class, subclasses `FieldUpdatePolicy`
  - `get_update_policy_class(family: str)` in `pipes/family/utils.py` — returns the orchestrator class for that family (raises `Family.DoesNotExist` if unknown family, returns `None` if `policy` field not set)

- [ ] **Step 1: Write the failing test**

Add to `pipes/domain/tests/test_impact.py`:

```python
from pipes.family.common.policies import BaseUpdatePolicy
from pipes.domain.impact import ImpactRow


class BaseUpdatePolicyTest(TestCase):
    def test_check_as_upstream_returns_empty(self):
        policy = BaseUpdatePolicy()
        # Entity stubs — just need .pk and .name and .kind
        from pipes.domain.models import Entity, EntityVersion

        parent = make_entity(kind='project', name='Parent')
        child = make_entity(kind='project_run', name='Child')
        EntityVersion.objects.create(entity=child, version=1, metadata={'name': 'Child'}, is_current=True)
        rows = policy.check_as_upstream(parent, {}, child, {})
        self.assertEqual(rows, [])

    def test_check_as_downstream_returns_empty(self):
        policy = BaseUpdatePolicy()
        parent = make_entity(kind='project', name='Par')
        child = make_entity(kind='project_run', name='Chi')
        rows = policy.check_as_downstream(child, {}, parent, {})
        self.assertEqual(rows, [])
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_impact.BaseUpdatePolicyTest --settings pipes.settings.local
```

Expected: `ImportError: cannot import name 'BaseUpdatePolicy'`

- [ ] **Step 3: Implement `pipes/family/common/policies.py`**

```python
from pipes.domain.impact import FieldUpdatePolicy, ImpactRow


class BaseUpdatePolicy(FieldUpdatePolicy):
    """No-op base. Per-kind policies override only the methods they need."""

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        return []

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        return []
```

- [ ] **Step 4: Add `get_update_policy_class` to `pipes/family/utils.py`**

The `Family` model has `validator` field (dotted path). Add a parallel `policy` field lookup — but since `Family` doesn't have a `policy` field yet, store it by convention as the module path derived from `validator`. For Phase 1 we resolve it by convention: replace `.validators.DefaultValidator` with `.policies.DefaultUpdatePolicy` in the validator path.

```python
# pipes/family/utils.py  — add below get_validator_class

def get_update_policy_class(family):
    """Load the update policy orchestrator for a family.
    Derives path by replacing 'validators.<X>Validator' with 'policies.<X>UpdatePolicy'.
    Returns None if no validator is configured for the family.
    """
    entry = Family.objects.get(name=family)
    if not entry.validator:
        return None
    # e.g. 'pipes.family.contrib.default.validators.DefaultValidator'
    #   -> 'pipes.family.contrib.default.policies.DefaultUpdatePolicy'
    validator_path = entry.validator
    module_path, validator_class_name = validator_path.rsplit('.', 1)
    # e.g. 'DefaultValidator' -> 'DefaultUpdatePolicy'
    policy_class_name = validator_class_name.replace('Validator', 'UpdatePolicy')
    # e.g. '...validators' -> '...policies'
    policy_module_path = module_path.replace('.validators', '.policies')
    return getattr(importlib.import_module(policy_module_path), policy_class_name)
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_impact --settings pipes.settings.local
```

Expected: `OK`

- [ ] **Step 6: Commit**

```bash
git add pipes/family/common/policies.py pipes/family/utils.py pipes/domain/tests/test_impact.py
git commit -m "feat: add BaseUpdatePolicy and get_update_policy_class"
```

---

## Task 3: `DefaultUpdatePolicy` orchestrator and six per-kind policy stubs

**Files:**
- Create: `pipes/family/contrib/default/policies/__init__.py`
- Create: `pipes/family/contrib/default/policies/DefaultUpdatePolicy.py`
- Create: `pipes/family/contrib/default/policies/ProjectUpdatePolicy.py`
- Create: `pipes/family/contrib/default/policies/ProjectRunUpdatePolicy.py`
- Create: `pipes/family/contrib/default/policies/ModelUpdatePolicy.py`
- Create: `pipes/family/contrib/default/policies/ModelRunUpdatePolicy.py`
- Create: `pipes/family/contrib/default/policies/DatasetUpdatePolicy.py`
- Create: `pipes/family/contrib/default/policies/TaskUpdatePolicy.py`
- Create: `pipes/family/contrib/default/tests/test_policies.py`

**Interfaces:**
- Consumes: `BaseUpdatePolicy` from `pipes/family/common/policies.py`
- Produces: `DefaultUpdatePolicy.get_policy_for_kind(kind: str) -> BaseUpdatePolicy`

- [ ] **Step 1: Write the failing test**

```python
# pipes/family/contrib/default/tests/test_policies.py
from django.test import TestCase
from pipes.family.contrib.default.policies.DefaultUpdatePolicy import DefaultUpdatePolicy
from pipes.family.common.policies import BaseUpdatePolicy


class DefaultUpdatePolicyTest(TestCase):
    def setUp(self):
        self.orchestrator = DefaultUpdatePolicy()

    def test_get_policy_for_known_kind_returns_instance(self):
        for kind in ('project', 'project_run', 'model', 'model_run', 'dataset', 'task'):
            policy = self.orchestrator.get_policy_for_kind(kind)
            self.assertIsInstance(policy, BaseUpdatePolicy)

    def test_get_policy_for_unknown_kind_returns_base(self):
        policy = self.orchestrator.get_policy_for_kind('unknown_kind')
        self.assertIsInstance(policy, BaseUpdatePolicy)
        self.assertEqual(type(policy), BaseUpdatePolicy)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.family.contrib.default.tests.test_policies --settings pipes.settings.local
```

Expected: `ModuleNotFoundError`

- [ ] **Step 3: Create `pipes/family/contrib/default/policies/__init__.py`** (empty file)

- [ ] **Step 4: Create all six per-kind policy stubs**

Each file follows this pattern (shown for `ProjectUpdatePolicy.py`):

```python
# pipes/family/contrib/default/policies/ProjectUpdatePolicy.py
from pipes.family.common.policies import BaseUpdatePolicy


class ProjectUpdatePolicy(BaseUpdatePolicy):
    pass
```

Create identically for `ProjectRunUpdatePolicy`, `ModelUpdatePolicy`, `ModelRunUpdatePolicy`,
`DatasetUpdatePolicy`, `TaskUpdatePolicy` — same pattern, different class name.

- [ ] **Step 5: Create `DefaultUpdatePolicy.py`**

```python
# pipes/family/contrib/default/policies/DefaultUpdatePolicy.py
from pipes.family.common.policies import BaseUpdatePolicy
from pipes.family.contrib.default.policies.ProjectUpdatePolicy import ProjectUpdatePolicy
from pipes.family.contrib.default.policies.ProjectRunUpdatePolicy import ProjectRunUpdatePolicy
from pipes.family.contrib.default.policies.ModelUpdatePolicy import ModelUpdatePolicy
from pipes.family.contrib.default.policies.ModelRunUpdatePolicy import ModelRunUpdatePolicy
from pipes.family.contrib.default.policies.DatasetUpdatePolicy import DatasetUpdatePolicy
from pipes.family.contrib.default.policies.TaskUpdatePolicy import TaskUpdatePolicy

KIND_POLICY_MAP = {
    'project':     ProjectUpdatePolicy,
    'project_run': ProjectRunUpdatePolicy,
    'model':       ModelUpdatePolicy,
    'model_run':   ModelRunUpdatePolicy,
    'dataset':     DatasetUpdatePolicy,
    'task':        TaskUpdatePolicy,
}


class DefaultUpdatePolicy:
    def get_policy_for_kind(self, kind: str) -> BaseUpdatePolicy:
        cls = KIND_POLICY_MAP.get(kind)
        return cls() if cls else BaseUpdatePolicy()
```

- [ ] **Step 6: Ensure `tests` directory exists**

```bash
ls pipes/family/contrib/default/tests/
```

If missing, create `pipes/family/contrib/default/tests/__init__.py` (empty).

- [ ] **Step 7: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.contrib.default.tests.test_policies --settings pipes.settings.local
```

Expected: `OK`

- [ ] **Step 8: Commit**

```bash
git add pipes/family/contrib/default/policies/ pipes/family/contrib/default/tests/test_policies.py
git commit -m "feat: add DefaultUpdatePolicy orchestrator and per-kind policy stubs"
```

---

## Task 4: `ImpactAnalyzer` — DAG walk and policy dispatch

**Files:**
- Modify: `pipes/domain/impact.py`
- Modify: `pipes/domain/tests/test_impact.py`

**Interfaces:**
- Consumes:
  - `downstream(entity)`, `upstream(entity)` from `pipes/domain/utils.py`
  - `get_update_policy_class(family)` from `pipes/family/utils.py`
  - `FieldUpdatePolicy`, `ImpactRow`, `ImpactPlan` from `pipes/domain/impact.py`
- Produces:
  - `ImpactAnalyzer(entity: Entity, proposed_changes: dict).analyze() -> ImpactPlan`

- [ ] **Step 1: Write the failing tests**

Add to `pipes/domain/tests/test_impact.py`:

```python
from pipes.domain.impact import ImpactAnalyzer
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.models import Family, FamilyKind


def make_entity_with_version(kind='project', name='E', metadata=None):
    e = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(
        entity=e, version=1,
        metadata=metadata or {'name': name},
        is_current=True,
    )
    return e


def make_rel(source, target, label='runs'):
    return EntityRelationship.objects.create(source=source, target=target, label=label)


def ensure_default_family():
    family, _ = Family.objects.get_or_create(
        name='default',
        defaults={
            'display_name': 'Default',
            'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
        }
    )
    return family


class ImpactAnalyzerNoConflictTest(TestCase):
    def setUp(self):
        ensure_default_family()
        self.project = make_entity_with_version(
            kind='project', name='P',
            metadata={'name': 'P', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        self.run = make_entity_with_version(
            kind='project_run', name='R',
            metadata={'name': 'R', 'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01'},
        )
        make_rel(self.project, self.run, label='runs')

    def test_no_impacts_when_expanding_window(self):
        # Expanding scheduled_end — run is within new range, no warnings
        analyzer = ImpactAnalyzer(self.project, {'scheduled_end': '2028-01-01'})
        plan = analyzer.analyze()
        self.assertEqual(plan.impacts, [])
        self.assertTrue(plan.can_apply)

    def test_change_summary_built_correctly(self):
        analyzer = ImpactAnalyzer(self.project, {'scheduled_end': '2028-01-01'})
        plan = analyzer.analyze()
        self.assertEqual(len(plan.change_summary), 1)
        self.assertEqual(plan.change_summary[0]['field'], 'scheduled_end')
        self.assertEqual(plan.change_summary[0]['from'], '2027-01-01')
        self.assertEqual(plan.change_summary[0]['to'], '2028-01-01')

    def test_no_impacts_for_isolated_entity(self):
        # Entity with no relationships
        lone = make_entity_with_version(
            kind='project', name='Lone',
            metadata={'name': 'Lone', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        analyzer = ImpactAnalyzer(lone, {'scheduled_end': '2026-06-01'})
        plan = analyzer.analyze()
        self.assertEqual(plan.impacts, [])


class ImpactAnalyzerWarningTest(TestCase):
    def setUp(self):
        ensure_default_family()
        self.project = make_entity_with_version(
            kind='project', name='P',
            metadata={'name': 'P', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        # Run starts before proposed new project start
        self.run = make_entity_with_version(
            kind='project_run', name='R',
            metadata={'name': 'R', 'scheduled_start': '2026-01-15', 'scheduled_end': '2026-12-01'},
        )
        make_rel(self.project, self.run, label='runs')

    def test_shrinking_start_warns_child_before_new_start(self):
        # Move project start to 2026-02-01 — run start (2026-01-15) is now before it
        analyzer = ImpactAnalyzer(self.project, {'scheduled_start': '2026-02-01'})
        plan = analyzer.analyze()
        self.assertEqual(len(plan.impacts), 1)
        self.assertEqual(plan.impacts[0].impact, 'warning')
        self.assertEqual(plan.impacts[0].entity_id, self.run.pk)
        self.assertEqual(plan.impacts[0].field, 'scheduled_start')
        self.assertTrue(plan.can_apply)   # warning does not block

    def test_shrinking_end_warns_child_after_new_end(self):
        # Move project end to 2026-11-01 — run end (2026-12-01) is now after it
        analyzer = ImpactAnalyzer(self.project, {'scheduled_end': '2026-11-01'})
        plan = analyzer.analyze()
        self.assertEqual(len(plan.impacts), 1)
        self.assertEqual(plan.impacts[0].impact, 'warning')
        self.assertEqual(plan.impacts[0].field, 'scheduled_end')
        self.assertTrue(plan.can_apply)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_impact.ImpactAnalyzerNoConflictTest pipes.domain.tests.test_impact.ImpactAnalyzerWarningTest --settings pipes.settings.local
```

Expected: `ImportError` or `AttributeError: module 'pipes.domain.impact' has no attribute 'ImpactAnalyzer'`

- [ ] **Step 3: Implement `ProjectUpdatePolicy.check_as_upstream`**

```python
# pipes/family/contrib/default/policies/ProjectUpdatePolicy.py
from pipes.family.common.policies import BaseUpdatePolicy
from pipes.domain.impact import ImpactRow


class ProjectUpdatePolicy(BaseUpdatePolicy):

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        rows = []
        new_start = proposed.get('scheduled_start')
        new_end = proposed.get('scheduled_end')
        child_start = child_metadata.get('scheduled_start')
        child_end = child_metadata.get('scheduled_end')

        if new_start and child_start:
            # Normalize: take first 10 chars for YYYY-MM-DD comparison
            if str(new_start)[:10] > str(child_start)[:10]:
                rows.append(ImpactRow(
                    entity_id=child.pk,
                    entity_name=child.name,
                    kind=child.kind,
                    direction='downstream',
                    field='scheduled_start',
                    current_value=str(child_start)[:10],
                    impact='warning',
                    message=(
                        f"{child.kind} start {str(child_start)[:10]} falls before "
                        f"proposed start {str(new_start)[:10]}."
                    ),
                ))

        if new_end and child_end:
            if str(new_end)[:10] < str(child_end)[:10]:
                rows.append(ImpactRow(
                    entity_id=child.pk,
                    entity_name=child.name,
                    kind=child.kind,
                    direction='downstream',
                    field='scheduled_end',
                    current_value=str(child_end)[:10],
                    impact='warning',
                    message=(
                        f"{child.kind} end {str(child_end)[:10]} falls after "
                        f"proposed end {str(new_end)[:10]}."
                    ),
                ))

        return rows
```

- [ ] **Step 4: Implement `ProjectRunUpdatePolicy.check_as_downstream`**

```python
# pipes/family/contrib/default/policies/ProjectRunUpdatePolicy.py
from pipes.family.common.policies import BaseUpdatePolicy
from pipes.domain.impact import ImpactRow


class ProjectRunUpdatePolicy(BaseUpdatePolicy):

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        """Check if this run's dates fit within the parent's proposed range."""
        rows = []
        # `proposed` here is the merged metadata of the entity being changed (the run itself)
        # `parent` is an upstream entity
        # Check: does proposed run start fall before parent's current start?
        parent_meta = parent.current_version.metadata if parent.current_version else {}
        parent_start = parent_meta.get('scheduled_start')
        parent_end = parent_meta.get('scheduled_end')
        run_start = proposed.get('scheduled_start')
        run_end = proposed.get('scheduled_end')

        if parent_start and run_start:
            if str(run_start)[:10] < str(parent_start)[:10]:
                rows.append(ImpactRow(
                    entity_id=entity.pk,
                    entity_name=entity.name,
                    kind=entity.kind,
                    direction='upstream',
                    field='scheduled_start',
                    current_value=str(run_start)[:10],
                    impact='warning',
                    message=(
                        f"Proposed start {str(run_start)[:10]} falls before "
                        f"parent {parent.kind} start {str(parent_start)[:10]}."
                    ),
                ))

        if parent_end and run_end:
            if str(run_end)[:10] > str(parent_end)[:10]:
                rows.append(ImpactRow(
                    entity_id=entity.pk,
                    entity_name=entity.name,
                    kind=entity.kind,
                    direction='upstream',
                    field='scheduled_end',
                    current_value=str(run_end)[:10],
                    impact='warning',
                    message=(
                        f"Proposed end {str(run_end)[:10]} falls after "
                        f"parent {parent.kind} end {str(parent_end)[:10]}."
                    ),
                ))

        return rows

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        """Check children against proposed run range — same logic as ProjectUpdatePolicy."""
        rows = []
        new_start = proposed.get('scheduled_start')
        new_end = proposed.get('scheduled_end')
        child_start = child_metadata.get('scheduled_start')
        child_end = child_metadata.get('scheduled_end')

        if new_start and child_start:
            if str(new_start)[:10] > str(child_start)[:10]:
                rows.append(ImpactRow(
                    entity_id=child.pk,
                    entity_name=child.name,
                    kind=child.kind,
                    direction='downstream',
                    field='scheduled_start',
                    current_value=str(child_start)[:10],
                    impact='warning',
                    message=(
                        f"{child.kind} start {str(child_start)[:10]} falls before "
                        f"proposed start {str(new_start)[:10]}."
                    ),
                ))

        if new_end and child_end:
            if str(new_end)[:10] < str(child_end)[:10]:
                rows.append(ImpactRow(
                    entity_id=child.pk,
                    entity_name=child.name,
                    kind=child.kind,
                    direction='downstream',
                    field='scheduled_end',
                    current_value=str(child_end)[:10],
                    impact='warning',
                    message=(
                        f"{child.kind} end {str(child_end)[:10]} falls after "
                        f"proposed end {str(new_end)[:10]}."
                    ),
                ))

        return rows
```

- [ ] **Step 5: Implement `ImpactAnalyzer` in `pipes/domain/impact.py`**

Add below the existing dataclasses:

```python
# Add these imports at the top of pipes/domain/impact.py
from pipes.domain.utils import downstream, upstream
from pipes.family.utils import get_update_policy_class


class ImpactAnalyzer:
    def __init__(self, entity, proposed_changes: dict):
        self.entity = entity
        self.proposed = proposed_changes
        self.merged = {**entity.current_version.metadata, **proposed_changes}

    def analyze(self) -> ImpactPlan:
        rows = []
        orchestrator = get_update_policy_class(self.entity.family)()
        changed_policy = orchestrator.get_policy_for_kind(self.entity.kind)

        for child in downstream(self.entity).select_related():
            child_meta = child.current_version.metadata if child.current_version else {}
            rows.extend(
                changed_policy.check_as_upstream(self.entity, self.merged, child, child_meta)
            )

        for parent in upstream(self.entity).select_related():
            entity_policy = orchestrator.get_policy_for_kind(self.entity.kind)
            rows.extend(
                entity_policy.check_as_downstream(
                    self.entity, self.entity.current_version.metadata, parent, self.merged
                )
            )

        can_apply = not any(r.impact == 'conflict' for r in rows)
        return ImpactPlan(
            entity=self.entity,
            change_summary=self._build_change_summary(),
            impacts=rows,
            can_apply=can_apply,
        )

    def _build_change_summary(self) -> list[dict]:
        current = self.entity.current_version.metadata
        return [
            {'field': k, 'from': current.get(k), 'to': v}
            for k, v in self.proposed.items()
            if current.get(k) != v
        ]
```

- [ ] **Step 6: Run all impact tests**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_impact pipes.family.contrib.default.tests.test_policies --settings pipes.settings.local
```

Expected: `OK`

- [ ] **Step 7: Commit**

```bash
git add pipes/domain/impact.py pipes/domain/tests/test_impact.py pipes/family/contrib/default/policies/ProjectUpdatePolicy.py pipes/family/contrib/default/policies/ProjectRunUpdatePolicy.py
git commit -m "feat: implement ImpactAnalyzer with date containment warnings"
```

---

## Task 5: `ImpactAnalyzeAPI` and `ImpactApplyAPI`

**Files:**
- Create: `pipes/myspace/apis/ImpactAnalyzeAPI.py`
- Create: `pipes/myspace/apis/ImpactApplyAPI.py`
- Modify: `pipes/myspace/urls.py`
- Create: `pipes/myspace/tests/test_impact_apis.py`

**Interfaces:**
- Consumes: `ImpactAnalyzer` from `pipes/domain/impact.py`; `get_validator_class` from `pipes/family/utils.py`; `user_has_role_on_object` from `pipes/access/utils.py`
- Produces:
  - `POST /api/pipeline/impact/<entity_pk>/` → JSON impact plan
  - `POST /api/pipeline/apply/<entity_pk>/` → `{ entity_id, entity_name, metadata }`

- [ ] **Step 1: Write failing API tests**

```python
# pipes/myspace/tests/test_impact_apis.py
import json
from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.models import Family
from django.contrib.contenttypes.models import ContentType

User = get_user_model()


def make_entity(kind='project', name='E', metadata=None):
    e = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(
        entity=e, version=1,
        metadata=metadata or {'name': name},
        is_current=True,
    )
    return e


def bind_editor(user, entity):
    role, _ = AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
    ct = ContentType.objects.get_for_model(Entity)
    UserResourceBinding.objects.create(
        user=user, content_type=ct, object_id=entity.pk, role=role
    )


def ensure_default_family():
    Family.objects.get_or_create(
        name='default',
        defaults={
            'display_name': 'Default',
            'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
        }
    )


class ImpactAnalyzeAPITest(TestCase):
    def setUp(self):
        ensure_default_family()
        self.user = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        self.project = make_entity(
            kind='project', name='P',
            metadata={'name': 'P', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        bind_editor(self.user, self.project)
        self.client.login(username='ed', password='pass')

    def test_returns_200_with_no_impacts(self):
        resp = self.client.post(
            reverse('api_pipeline_impact', args=[self.project.pk]),
            data=json.dumps({'proposed_changes': {'scheduled_end': '2028-01-01'}}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['entity_id'], self.project.pk)
        self.assertTrue(data['can_apply'])
        self.assertEqual(data['impacts'], [])

    def test_returns_403_for_viewer(self):
        viewer = User.objects.create_user(username='v', password='pass', email='v@x.com')
        role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.project.pk, role=role
        )
        self.client.login(username='v', password='pass')
        resp = self.client.post(
            reverse('api_pipeline_impact', args=[self.project.pk]),
            data=json.dumps({'proposed_changes': {'scheduled_end': '2028-01-01'}}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 403)

    def test_returns_warning_when_child_out_of_range(self):
        run = make_entity(
            kind='project_run', name='Run',
            metadata={'name': 'Run', 'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01'},
        )
        EntityRelationship.objects.create(source=self.project, target=run, label='runs')
        resp = self.client.post(
            reverse('api_pipeline_impact', args=[self.project.pk]),
            data=json.dumps({'proposed_changes': {'scheduled_end': '2026-11-01'}}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data['impacts']), 1)
        self.assertEqual(data['impacts'][0]['impact'], 'warning')
        self.assertTrue(data['can_apply'])  # warnings don't block


class ImpactApplyAPITest(TestCase):
    def setUp(self):
        ensure_default_family()
        self.user = User.objects.create_user(username='ed2', password='pass', email='ed2@x.com')
        self.project = make_entity(
            kind='project', name='Proj',
            metadata={
                'name': 'Proj', 'title': '', 'description': '',
                'owner': {'name': 'Alice', 'email': 'alice@x.com', 'organization': 'NREL'},
                'assumptions': [], 'requirements': [], 'scenarios': [],
                'sensitivities': [], 'milestones': [],
                'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01',
            },
        )
        bind_editor(self.user, self.project)
        self.client.login(username='ed2', password='pass')

    def test_apply_mutates_metadata_in_place(self):
        new_meta = dict(self.project.current_version.metadata)
        new_meta['scheduled_end'] = '2028-01-01'
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[self.project.pk]),
            data=json.dumps({'metadata': new_meta}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.project.refresh_from_db()
        self.assertEqual(
            self.project.current_version.metadata['scheduled_end'], '2028-01-01'
        )

    def test_apply_syncs_entity_name(self):
        new_meta = dict(self.project.current_version.metadata)
        new_meta['name'] = 'Proj Renamed'
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[self.project.pk]),
            data=json.dumps({'metadata': new_meta}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'Proj Renamed')

    def test_apply_returns_403_for_viewer(self):
        viewer = User.objects.create_user(username='vv', password='pass', email='vv@x.com')
        role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.project.pk, role=role
        )
        self.client.login(username='vv', password='pass')
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[self.project.pk]),
            data=json.dumps({'metadata': {}}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 403)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.myspace.tests.test_impact_apis --settings pipes.settings.local
```

Expected: `NoReverseMatch` or `ImportError`

- [ ] **Step 3: Implement `ImpactAnalyzeAPI`**

```python
# pipes/myspace/apis/ImpactAnalyzeAPI.py
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.domain.impact import ImpactAnalyzer
from pipes.domain.models import Entity


class ImpactAnalyzeAPI(APIView):
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, entity_pk):
        entity = get_object_or_404(Entity, pk=entity_pk)

        if not request.user.is_superuser and not user_has_role_on_object(
            request.user, entity, min_level=3
        ):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        proposed_changes = request.data.get('proposed_changes')
        if not isinstance(proposed_changes, dict):
            return Response(
                {'error': "'proposed_changes' must be a dict."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        plan = ImpactAnalyzer(entity, proposed_changes).analyze()
        return Response(plan.to_dict())
```

- [ ] **Step 4: Implement `ImpactApplyAPI`**

```python
# pipes/myspace/apis/ImpactApplyAPI.py
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.domain.impact import ImpactAnalyzer
from pipes.domain.models import Entity
from pipes.family.utils import get_validator_class


class ImpactApplyAPI(APIView):
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, entity_pk):
        entity = get_object_or_404(Entity, pk=entity_pk)

        if not request.user.is_superuser and not user_has_role_on_object(
            request.user, entity, min_level=3
        ):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        proposed_metadata = request.data.get('metadata')
        if not isinstance(proposed_metadata, dict):
            return Response(
                {'error': "'metadata' must be a dict."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        current_meta = entity.current_version.metadata
        proposed_changes = {
            k: v for k, v in proposed_metadata.items()
            if current_meta.get(k) != v
        }

        # Server-side guard: re-run impact analysis
        plan = ImpactAnalyzer(entity, proposed_changes).analyze()
        if not plan.can_apply:
            return Response(plan.to_dict(), status=status.HTTP_409_CONFLICT)

        # Pydantic schema validation
        try:
            validator_cls = get_validator_class(entity.family)
        except Exception:
            validator_cls = None

        if validator_cls:
            # Use the per-kind sub-validator from the family's validator module
            # For the default family, we need the kind-specific schema
            # We validate by instantiating the schema directly from family/contrib
            import importlib
            try:
                schema_module = importlib.import_module(
                    f'pipes.family.contrib.{entity.family}.schemas.{entity.kind}'
                )
                # Find the schema class: e.g. ProjectSchemaV1
                schema_cls = None
                for attr in dir(schema_module):
                    if attr.lower().startswith(entity.kind.replace('_', '')) and 'schema' in attr.lower():
                        schema_cls = getattr(schema_module, attr)
                        break
                if schema_cls:
                    schema_cls(**proposed_metadata)
            except Exception as e:
                return Response(
                    {'errors': [str(e)]},
                    status=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )

        version = entity.current_version
        version.metadata = proposed_metadata
        version.save(update_fields=['metadata'])

        new_name = proposed_metadata.get('name')
        if new_name and new_name != entity.name:
            entity.name = new_name
            entity.save(update_fields=['name'])

        return Response({
            'entity_id':   entity.pk,
            'entity_name': entity.name,
            'metadata':    version.metadata,
        })
```

- [ ] **Step 5: Register URLs in `pipes/myspace/urls.py`**

Add these imports and patterns to the existing file:

```python
# Add to imports section:
from pipes.myspace.apis.ImpactAnalyzeAPI import ImpactAnalyzeAPI
from pipes.myspace.apis.ImpactApplyAPI import ImpactApplyAPI

# Add to urlpatterns (after the existing metadata URL):
path("api/pipeline/impact/<int:entity_pk>/",
     ImpactAnalyzeAPI.as_view(), name="api_pipeline_impact"),
path("api/pipeline/apply/<int:entity_pk>/",
     ImpactApplyAPI.as_view(), name="api_pipeline_apply"),
```

- [ ] **Step 6: Run all tests**

```bash
docker compose exec app python manage.py test pipes.myspace.tests.test_impact_apis pipes.domain.tests.test_impact pipes.family.contrib.default.tests.test_policies --settings pipes.settings.local
```

Expected: `OK`

- [ ] **Step 7: Commit**

```bash
git add pipes/myspace/apis/ImpactAnalyzeAPI.py pipes/myspace/apis/ImpactApplyAPI.py pipes/myspace/urls.py pipes/myspace/tests/test_impact_apis.py
git commit -m "feat: add ImpactAnalyzeAPI and ImpactApplyAPI endpoints"
```

---

## Task 6: `BaseNode.jsx` — `_highlight` prop

**Files:**
- Modify: `reactflow/src/common/nodes/BaseNode.jsx`

**Interfaces:**
- Produces: `data._highlight` value of `'warning'` or `'conflict'` applies border/shadow override; absent or `null` → normal rendering

- [ ] **Step 1: Update `BaseNode.jsx`**

```jsx
// reactflow/src/common/nodes/BaseNode.jsx
import React from 'react';
import { Handle, Position } from '@xyflow/react';

const NODE_SIZE = 140;

const handleStyle = {
  width: 2,
  height: 2,
  minWidth: 2,
  minHeight: 2,
  background: '#adb5bd',
  border: 'none',
  borderRadius: '50%',
};

const HIGHLIGHT_STYLES = {
  conflict: {
    border: '2px solid #dc3545',
    boxShadow: '0 0 0 2px rgba(220,53,69,0.25)',
  },
  warning: {
    border: '2px solid #ffc107',
    boxShadow: '0 0 0 2px rgba(255,193,7,0.25)',
  },
};

export default function BaseNode({ data, selected, color, icon, label }) {
  const highlight = HIGHLIGHT_STYLES[data._highlight] || {};
  return (
    <div style={{
      width: NODE_SIZE,
      height: NODE_SIZE,
      background: '#fff',
      border: highlight.border || `1.5px solid ${selected ? '#0079C2' : '#dee2e6'}`,
      borderRadius: 6,
      boxShadow: highlight.boxShadow || (selected ? '0 0 0 2px rgba(0,121,194,0.25)' : '0 1px 3px rgba(0,0,0,0.10)'),
      display: 'flex',
      flexDirection: 'column',
      overflow: 'hidden',
    }}>
      <Handle type="target" position={Position.Top}    style={handleStyle} />
      <Handle type="source" position={Position.Bottom} style={handleStyle} />
      <Handle type="target" position={Position.Left}   style={handleStyle} />
      <Handle type="source" position={Position.Right}  style={handleStyle} />

      <div style={{
        background: color,
        color: '#fff',
        padding: '5px 8px',
        fontSize: '0.55rem',
        fontWeight: 600,
        letterSpacing: '0.03em',
        textTransform: 'uppercase',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: 5,
        flexShrink: 0,
      }}>
        <i className={icon} style={{ fontSize: '0.6rem' }} />
        {label}
      </div>

      <div style={{
        flex: 1,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '4px 8px',
        fontSize: '0.58rem',
        fontWeight: 400,
        color: '#343a40',
        textAlign: 'center',
        wordBreak: 'break-word',
        lineHeight: 1.35,
      }}>
        {data.name}
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Rebuild webpack**

```bash
docker compose exec webpack sh -c "cd /app/reactflow && node_modules/.bin/webpack --config webpack.config.js --mode development"
```

Expected: `compiled successfully`

- [ ] **Step 3: Commit**

```bash
git add reactflow/src/common/nodes/BaseNode.jsx static/bundles/projectPipeline.js static/bundles/projectRunPipeline.js static/bundles/reactflow.js
git commit -m "feat: add _highlight border override to BaseNode"
```

---

## Task 7: `AttributePanel.jsx` — three-mode state machine

**Files:**
- Modify: `reactflow/src/common/AttributePanel.jsx`

This is the largest frontend task. Replace the entire file with the three-mode implementation.

**Interfaces:**
- Consumes: `impactUrl`, `applyUrl`, `onHighlightsChange(map)`, `onNodeDataUpdated(entityId, metadata)` props
- Produces: `view | edit | impact` mode driven by user action; calls `onHighlightsChange` on impact entry/exit; calls `onNodeDataUpdated` after successful Apply

- [ ] **Step 1: Replace `AttributePanel.jsx`**

```jsx
// reactflow/src/common/AttributePanel.jsx
import React, { useState, useEffect, useCallback } from 'react';

// ─── Helpers ────────────────────────────────────────────────────────────────

function toLabel(key) {
  return key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function isIsoDate(val) {
  return typeof val === 'string' && /^\d{4}-\d{2}-\d{2}/.test(val);
}

function deepClone(obj) {
  return JSON.parse(JSON.stringify(obj));
}

// ─── RecursiveFieldEditor ────────────────────────────────────────────────────

function PrimitiveFieldInput({ fieldKey, value, onChange }) {
  if (isIsoDate(value)) {
    return (
      <input
        type="date"
        className="form-control form-control-sm"
        value={String(value).slice(0, 10)}
        onChange={e => onChange(fieldKey, e.target.value)}
      />
    );
  }
  if (typeof value === 'boolean') {
    return (
      <select
        className="form-select form-select-sm"
        value={value ? 'true' : 'false'}
        onChange={e => onChange(fieldKey, e.target.value === 'true')}
      >
        <option value="true">Yes</option>
        <option value="false">No</option>
      </select>
    );
  }
  if (typeof value === 'number') {
    return (
      <input
        type="number"
        className="form-control form-control-sm"
        value={value}
        onChange={e => onChange(fieldKey, Number(e.target.value))}
      />
    );
  }
  // string
  const str = value == null ? '' : String(value);
  if (str.length > 60) {
    return (
      <textarea
        className="form-control form-control-sm"
        rows={Math.min(6, Math.ceil(str.length / 60))}
        value={str}
        onChange={e => onChange(fieldKey, e.target.value)}
        style={{ resize: 'vertical' }}
      />
    );
  }
  return (
    <input
      type="text"
      className="form-control form-control-sm"
      value={str}
      onChange={e => onChange(fieldKey, e.target.value)}
    />
  );
}

function ArrayPrimitiveInput({ fieldKey, value, onChange }) {
  const text = Array.isArray(value) ? value.join('\n') : '';
  return (
    <textarea
      className="form-control form-control-sm"
      rows={Math.max(2, value.length + 1)}
      value={text}
      onChange={e => {
        const lines = e.target.value.split('\n').filter(l => l.trim() !== '');
        onChange(fieldKey, lines);
      }}
      placeholder="One item per line"
      style={{ resize: 'vertical' }}
    />
  );
}

function NestedObjectSection({ fieldKey, value, onChange }) {
  const entries = Object.entries(value);
  return (
    <details style={{ marginBottom: 4 }}>
      <summary className="small text-muted" style={{ cursor: 'pointer', userSelect: 'none' }}>
        {toLabel(fieldKey)}
      </summary>
      <div style={{ paddingLeft: 12, borderLeft: '2px solid #e9ecef', marginTop: 4 }}>
        <table className="table table-sm mb-0">
          <tbody>
            {entries.map(([k, v]) => (
              <tr key={k}>
                <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '35%', verticalAlign: 'top' }}>
                  {toLabel(k)}
                </td>
                <td className="small" style={{ verticalAlign: 'top' }}>
                  {typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean' || isIsoDate(v) ? (
                    <PrimitiveFieldInput
                      fieldKey={k}
                      value={v}
                      onChange={(subKey, newVal) => {
                        onChange(fieldKey, { ...value, [subKey]: newVal });
                      }}
                    />
                  ) : (
                    <span className="text-muted small">{JSON.stringify(v)}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function RecursiveFieldEditor({ draft, original, onChange }) {
  const { _kind_label, _version, _highlight, name, ...fields } = draft;
  return (
    <table className="table table-sm table-striped mb-0">
      <tbody>
        {Object.entries(fields).map(([key, value]) => {
          if (Array.isArray(value)) {
            if (value.length === 0 || typeof value[0] !== 'object') {
              return (
                <tr key={key}>
                  <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '30%', verticalAlign: 'top' }}>{toLabel(key)}</td>
                  <td className="small" style={{ verticalAlign: 'top' }}>
                    <ArrayPrimitiveInput fieldKey={key} value={value} onChange={onChange} />
                  </td>
                </tr>
              );
            }
            // array of objects — read-only Phase 2
            return (
              <tr key={key}>
                <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '30%', verticalAlign: 'top' }}>{toLabel(key)}</td>
                <td className="small text-muted" style={{ verticalAlign: 'top' }}>{value.length} item{value.length !== 1 ? 's' : ''} (read-only)</td>
              </tr>
            );
          }
          if (value !== null && typeof value === 'object') {
            return (
              <tr key={key}>
                <td colSpan={2} style={{ padding: 0 }}>
                  <NestedObjectSection fieldKey={key} value={value} onChange={onChange} />
                </td>
              </tr>
            );
          }
          return (
            <tr key={key}>
              <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '30%', verticalAlign: 'top' }}>{toLabel(key)}</td>
              <td className="small" style={{ verticalAlign: 'top' }}>
                <PrimitiveFieldInput fieldKey={key} value={value} onChange={onChange} />
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

// ─── ReadOnlyPanel (view mode) ───────────────────────────────────────────────

function renderValue(value) {
  if (value === null || value === undefined) return <span className="text-muted">—</span>;
  if (typeof value === 'boolean') {
    return <span className="badge" style={{ background: value ? '#7DA544' : '#626D72', color: '#fff' }}>{value ? 'Yes' : 'No'}</span>;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-muted">—</span>;
    if (typeof value[0] !== 'object') return value.join(', ');
    return <span className="text-muted small">{value.length} item{value.length !== 1 ? 's' : ''}</span>;
  }
  if (typeof value === 'object') {
    return <span className="text-muted small">{JSON.stringify(value).slice(0, 60)}</span>;
  }
  if (isIsoDate(String(value))) return String(value).slice(0, 10);
  return String(value);
}

function ReadOnlyFields({ nodeData }) {
  const { _kind_label, _version, _highlight, name, ...fields } = nodeData;
  return (
    <table className="table table-sm table-striped mb-0">
      <tbody>
        {Object.entries(fields).map(([key, value]) => (
          <tr key={key}>
            <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '30%', verticalAlign: 'top' }}>{toLabel(key)}</td>
            <td className="small" style={{ verticalAlign: 'top' }}>{renderValue(value)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// ─── ImpactPlanPanel ─────────────────────────────────────────────────────────

const IMPACT_ICON = { conflict: '●', warning: '▲' };
const IMPACT_COLOR = { conflict: '#dc3545', warning: '#ffc107' };

function ImpactPlanPanel({ plan, onBack, onApply, applying }) {
  const sorted = [...plan.impacts].sort((a, b) => {
    const order = { conflict: 0, warning: 1 };
    return (order[a.impact] ?? 2) - (order[b.impact] ?? 2);
  });

  return (
    <div className="d-flex flex-column h-100">
      <div className="p-3 border-bottom" style={{ background: '#f8f9fa' }}>
        <div className="small text-muted text-uppercase fw-semibold" style={{ fontSize: '0.65rem', letterSpacing: '0.05em' }}>
          Impact Plan
        </div>
        <div className="fw-semibold" style={{ fontSize: '0.85rem' }}>
          {plan.entity_kind ? toLabel(plan.entity_kind) : ''} · {plan.entity_name}
        </div>
      </div>

      <div className="flex-grow-1 overflow-auto p-3">
        {plan.change_summary && plan.change_summary.length > 0 && (
          <div className="mb-3">
            <div className="small text-muted text-uppercase fw-semibold mb-1" style={{ fontSize: '0.65rem' }}>Changes</div>
            {plan.change_summary.map((c, i) => (
              <div key={i} className="small d-flex gap-2" style={{ fontSize: '0.75rem' }}>
                <span className="text-muted" style={{ minWidth: 110 }}>{toLabel(c.field)}</span>
                <span>{String(c.from || '—').slice(0, 10)}</span>
                <span className="text-muted">→</span>
                <span className="fw-semibold">{String(c.to || '—').slice(0, 10)}</span>
              </div>
            ))}
          </div>
        )}

        {sorted.length === 0 ? (
          <p className="small text-muted">No conflicts or warnings detected.</p>
        ) : (
          <>
            <div className="small text-muted text-uppercase fw-semibold mb-2" style={{ fontSize: '0.65rem' }}>
              Affected Entities ({sorted.length})
            </div>
            {sorted.map((row, i) => (
              <div key={i} className="mb-2 p-2" style={{ borderLeft: `3px solid ${IMPACT_COLOR[row.impact]}`, background: '#fafafa', borderRadius: '0 4px 4px 0' }}>
                <div className="small fw-semibold" style={{ color: IMPACT_COLOR[row.impact], fontSize: '0.75rem' }}>
                  {IMPACT_ICON[row.impact]} {row.entity_name}
                </div>
                <div className="text-muted" style={{ fontSize: '0.68rem' }}>{toLabel(row.kind)} · {row.direction}</div>
                {row.message && <div className="small mt-1" style={{ fontSize: '0.70rem' }}>{row.message}</div>}
              </div>
            ))}
          </>
        )}
      </div>

      <div className="p-3 border-top d-flex gap-2">
        <button className="btn btn-sm btn-outline-secondary flex-shrink-0" onClick={onBack} disabled={applying}>
          Back
        </button>
        <button
          className="btn btn-sm flex-grow-1"
          style={{ background: plan.can_apply ? '#0079C2' : '#dee2e6', color: plan.can_apply ? '#fff' : '#6c757d' }}
          onClick={onApply}
          disabled={!plan.can_apply || applying}
        >
          {applying ? 'Applying…' : 'Apply'}
        </button>
      </div>
    </div>
  );
}

// ─── HandoffPanel (edge selected) ────────────────────────────────────────────

function HandoffPanel({ edge }) {
  const handoffs = edge.data?.handoffs || [];
  return (
    <div className="d-flex flex-column h-100">
      <div className="p-3 border-bottom" style={{ background: '#f8f9fa' }}>
        <div className="small text-muted text-uppercase fw-semibold" style={{ fontSize: '0.65rem', letterSpacing: '0.05em' }}>Handoff</div>
        <div className="fw-semibold" style={{ fontSize: '0.85rem' }}>{handoffs.length} handoff{handoffs.length !== 1 ? 's' : ''}</div>
      </div>
      <div className="flex-grow-1 overflow-auto p-3">
        {handoffs.length === 0 ? (
          <p className="text-muted small">No handoffs defined for this edge.</p>
        ) : (
          <table className="table table-sm table-striped mb-0">
            <thead>
              <tr>
                <th className="small">Description</th>
                <th className="small" style={{ whiteSpace: 'nowrap' }}>Start</th>
                <th className="small" style={{ whiteSpace: 'nowrap' }}>End</th>
                <th className="small">Notes</th>
              </tr>
            </thead>
            <tbody>
              {handoffs.map((h, i) => (
                <tr key={i}>
                  <td className="small">{h.description || '—'}</td>
                  <td className="small text-muted" style={{ whiteSpace: 'nowrap' }}>{h.scheduled_start ? h.scheduled_start.slice(0, 10) : '—'}</td>
                  <td className="small text-muted" style={{ whiteSpace: 'nowrap' }}>{h.scheduled_end ? h.scheduled_end.slice(0, 10) : '—'}</td>
                  <td className="small text-muted">{h.notes || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

// ─── AttributePanel ──────────────────────────────────────────────────────────

export default function AttributePanel({
  selectedNode,
  selectedEdge,
  csrfToken,
  impactUrl,
  applyUrl,
  onHighlightsChange,
  onNodeDataUpdated,
}) {
  const [mode, setMode] = useState('view');   // 'view' | 'edit' | 'impact'
  const [draft, setDraft] = useState(null);
  const [original, setOriginal] = useState(null);
  const [isDirty, setIsDirty] = useState(false);
  const [impactPlan, setImpactPlan] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [applying, setApplying] = useState(false);

  // Reset to view mode whenever selected node changes
  useEffect(() => {
    if (selectedNode) {
      const clone = deepClone(selectedNode.data);
      setDraft(clone);
      setOriginal(deepClone(selectedNode.data));
      setIsDirty(false);
      setMode('view');
      setImpactPlan(null);
      if (onHighlightsChange) onHighlightsChange({});
    }
  }, [selectedNode?.id]);

  const handleFieldChange = useCallback((key, value) => {
    setDraft(prev => ({ ...prev, [key]: value }));
    setIsDirty(true);
    if (mode === 'view') setMode('edit');
  }, [mode]);

  const handleSubmit = async () => {
    if (!selectedNode || !impactUrl) return;
    setSubmitting(true);
    // Build proposed_changes: diff draft vs original
    const proposedChanges = {};
    for (const key of Object.keys(draft)) {
      if (key.startsWith('_')) continue;
      if (JSON.stringify(draft[key]) !== JSON.stringify(original[key])) {
        proposedChanges[key] = draft[key];
      }
    }
    const url = impactUrl.replace('__entity_pk__', selectedNode.id);
    const resp = await fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
      body: JSON.stringify({ proposed_changes: proposedChanges }),
    });
    const plan = await resp.json();
    setImpactPlan(plan);
    setSubmitting(false);
    setMode('impact');
    if (onHighlightsChange) {
      const map = {};
      (plan.impacts || []).forEach(row => { map[String(row.entity_id)] = row.impact; });
      onHighlightsChange(map);
    }
  };

  const handleBack = () => {
    setMode('edit');
    setImpactPlan(null);
    if (onHighlightsChange) onHighlightsChange({});
  };

  const handleApply = async () => {
    if (!selectedNode || !applyUrl) return;
    setApplying(true);
    const url = applyUrl.replace('__entity_pk__', selectedNode.id);
    const resp = await fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
      body: JSON.stringify({ metadata: draft }),
    });
    const result = await resp.json();
    setApplying(false);
    if (resp.ok) {
      if (onNodeDataUpdated) onNodeDataUpdated(selectedNode.id, result.metadata);
      if (onHighlightsChange) onHighlightsChange({});
      setMode('view');
      setIsDirty(false);
      setImpactPlan(null);
      // Refresh draft with saved data
      setDraft(deepClone(result.metadata));
      setOriginal(deepClone(result.metadata));
    }
  };

  // Edge selected
  if (selectedEdge) return <HandoffPanel edge={selectedEdge} />;

  // Nothing selected
  if (!selectedNode) {
    return (
      <div className="p-4 text-muted small d-flex align-items-center justify-content-center h-100">
        <div className="text-center">
          <i className="fa-solid fa-arrow-pointer fa-2x mb-2 d-block" style={{ color: '#D1D5D8' }} />
          Select a node or edge to view its details.
        </div>
      </div>
    );
  }

  const { _kind_label, name } = selectedNode.data;
  const isDefaultNode = selectedNode.id === '__project__' || selectedNode.id === '__run__';

  // Impact mode
  if (mode === 'impact' && impactPlan) {
    return <ImpactPlanPanel plan={impactPlan} onBack={handleBack} onApply={handleApply} applying={applying} />;
  }

  return (
    <div className="d-flex flex-column h-100">
      <div className="p-3 border-bottom" style={{ background: '#f8f9fa' }}>
        <div className="small text-muted text-uppercase fw-semibold" style={{ fontSize: '0.65rem', letterSpacing: '0.05em' }}>
          {_kind_label || selectedNode.type}
        </div>
        <div className="fw-semibold">{name}</div>
      </div>

      <div className="flex-grow-1 overflow-auto p-3">
        {isDefaultNode || mode === 'view' ? (
          <ReadOnlyFields nodeData={draft || selectedNode.data} />
        ) : (
          <RecursiveFieldEditor
            draft={draft}
            original={original}
            onChange={handleFieldChange}
          />
        )}
      </div>

      {!isDefaultNode && (
        <div className="p-3 border-top">
          {mode === 'view' ? (
            <button
              className="btn btn-sm btn-outline-secondary w-100"
              style={{ fontSize: '0.78rem' }}
              onClick={() => setMode('edit')}
            >
              Edit
            </button>
          ) : (
            <div className="d-flex gap-2">
              <button
                className="btn btn-sm btn-outline-secondary flex-shrink-0"
                onClick={() => {
                  setDraft(deepClone(original));
                  setIsDirty(false);
                  setMode('view');
                }}
              >
                Cancel
              </button>
              <button
                className="btn btn-sm flex-grow-1"
                style={{ background: isDirty ? '#0079C2' : '#dee2e6', color: isDirty ? '#fff' : '#6c757d' }}
                onClick={handleSubmit}
                disabled={!isDirty || submitting}
              >
                {submitting ? 'Checking…' : 'Submit'}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Rebuild webpack**

```bash
docker compose exec webpack sh -c "cd /app/reactflow && node_modules/.bin/webpack --config webpack.config.js --mode development"
```

Expected: `compiled successfully`

- [ ] **Step 3: Commit**

```bash
git add reactflow/src/common/AttributePanel.jsx static/bundles/projectPipeline.js static/bundles/projectRunPipeline.js static/bundles/reactflow.js
git commit -m "feat: AttributePanel three-mode state machine with RecursiveFieldEditor and ImpactPlanPanel"
```

---

## Task 8: Viewer wiring — `nodeHighlights`, `onHighlightsChange`, `onNodeDataUpdated`

**Files:**
- Modify: `reactflow/src/project-pipeline/ProjectPipelineViewer.jsx`
- Modify: `reactflow/src/project-run-pipeline/ProjectRunPipelineViewer.jsx`

**Interfaces:**
- Consumes: `AttributePanel` props `impactUrl`, `applyUrl`, `onHighlightsChange`, `onNodeDataUpdated`
- Produces: nodes array with `_highlight` merged from `nodeHighlights` state; `handleNodeDataUpdated(entityId, newMetadata)` patches node data

- [ ] **Step 1: Update `ProjectPipelineViewer.jsx`**

Replace `ProjectPipelineViewerInner`:

```jsx
function ProjectPipelineViewerInner({ loadUrl, saveUrl, csrfToken, attrPanelEl, toolbarEl, projectMeta }) {
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [selectedNode, setSelectedNode] = useState(null);
  const [selectedEdge, setSelectedEdge] = useState(null);
  const [isDirty, setIsDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [nodeHighlights, setNodeHighlights] = useState({});
  const attrRootRef = useRef(null);
  const toolbarRootRef = useRef(null);
  const { toObject, setViewport } = useReactFlow();

  useEffect(() => {
    fetch(loadUrl, { credentials: 'same-origin' })
      .then(r => r.json())
      .then(async data => {
        const decorateEdges = edges => edges.map(e => ({ ...EDGE_DEFAULTS, ...e }));
        if (data.has_data) {
          setNodes(data.nodes || []);
          setEdges(decorateEdges(data.edges || []));
          if (data.viewport) setViewport(data.viewport);
        } else {
          const laid = await applyElkLayout(data.nodes || [], data.edges || []);
          setNodes(laid);
          setEdges(decorateEdges(data.edges || []));
        }
      });
  }, [loadUrl]);

  const onNodeClick = useCallback((_, node) => {
    setSelectedNode(node);
    setSelectedEdge(null);
  }, []);

  const onEdgeClick = useCallback((_, edge) => {
    setSelectedEdge(edge);
    setSelectedNode(null);
  }, []);

  const onPaneClick = useCallback(() => {
    setSelectedNode(null);
    setSelectedEdge(null);
  }, []);

  const handleNodesChange = useCallback((changes) => {
    onNodesChange(changes);
    const hasDrag = changes.some(c => c.type === 'position' && c.dragging === false);
    if (hasDrag) setIsDirty(true);
  }, [onNodesChange]);

  const handleSave = async () => {
    setSaving(true);
    await fetch(saveUrl, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
      body: JSON.stringify(toObject()),
    });
    setSaving(false);
    setIsDirty(false);
  };

  const handleNodeDataUpdated = useCallback((entityId, newMetadata) => {
    setNodes(prev => prev.map(n =>
      n.id === String(entityId)
        ? { ...n, data: { ...n.data, ...newMetadata } }
        : n
    ));
    setSelectedNode(prev =>
      prev && prev.id === String(entityId)
        ? { ...prev, data: { ...prev.data, ...newMetadata } }
        : prev
    );
  }, []);

  const highlightedNodes = nodes.map(n => {
    const status = nodeHighlights[n.id];
    if (!status) return n;
    return { ...n, data: { ...n.data, _highlight: status } };
  });

  const defaultNode = projectMeta
    ? { id: '__project__', type: 'project', data: { _kind_label: 'Project', ...projectMeta } }
    : null;

  const metadataSaveUrl = saveUrl.replace('/save/', '/metadata/__entity_pk__/');
  const impactUrl = '/api/pipeline/impact/__entity_pk__/';
  const applyUrl = '/api/pipeline/apply/__entity_pk__/';

  const panel = (
    <AttributePanel
      selectedNode={selectedNode || defaultNode}
      selectedEdge={selectedEdge}
      csrfToken={csrfToken}
      impactUrl={impactUrl}
      applyUrl={applyUrl}
      onHighlightsChange={setNodeHighlights}
      onNodeDataUpdated={handleNodeDataUpdated}
    />
  );

  useEffect(() => {
    if (!attrPanelEl) return;
    if (!attrRootRef.current) attrRootRef.current = createRoot(attrPanelEl);
    attrRootRef.current.render(panel);
  }, [selectedNode, selectedEdge, nodeHighlights, attrPanelEl]);

  useEffect(() => {
    if (!toolbarEl) return;
    if (!toolbarRootRef.current) toolbarRootRef.current = createRoot(toolbarEl);
    toolbarRootRef.current.render(
      <button
        className={`btn btn-sm ${isDirty ? 'btn-warning' : 'btn-outline-secondary'}`}
        style={{ fontSize: '0.78rem', minWidth: '72px', marginLeft: 'auto', borderRadius: 0, border: 'none', borderLeft: '1px solid #dee2e6', alignSelf: 'stretch' }}
        onClick={handleSave}
        disabled={!isDirty || saving}
      >
        {saving ? 'Saving…' : isDirty ? '· Unsaved' : 'Saved'}
      </button>
    );
  }, [isDirty, saving, toolbarEl]);

  return (
    <div style={{ width: '100%', height: '100%', position: 'relative' }}>
      <ReactFlow
        nodes={highlightedNodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={handleNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={onNodeClick}
        onEdgeClick={onEdgeClick}
        onPaneClick={onPaneClick}
        fitView
      >
        <Controls />
        <MiniMap />
        <Background variant="dots" gap={12} size={1} />
      </ReactFlow>
    </div>
  );
}
```

- [ ] **Step 2: Apply same additions to `ProjectRunPipelineViewer.jsx`**

Add `nodeHighlights`, `setNodeHighlights`, `handleNodeDataUpdated`, `highlightedNodes`,
`impactUrl`, `applyUrl` using the identical pattern. Pass them to `AttributePanel`.
Change `nodes={nodes}` to `nodes={highlightedNodes}` in the ReactFlow component.

The `impactUrl` and `applyUrl` are identical constants:
```jsx
const impactUrl = '/api/pipeline/impact/__entity_pk__/';
const applyUrl  = '/api/pipeline/apply/__entity_pk__/';
```

Also add `nodeHighlights` to the `useEffect` dependency array for the attr panel render:
```jsx
}, [selectedNode, selectedEdge, nodeHighlights, attrPanelEl]);
```

- [ ] **Step 3: Rebuild webpack**

```bash
docker compose exec webpack sh -c "cd /app/reactflow && node_modules/.bin/webpack --config webpack.config.js --mode development"
```

Expected: `compiled successfully`

- [ ] **Step 4: Commit**

```bash
git add reactflow/src/project-pipeline/ProjectPipelineViewer.jsx reactflow/src/project-run-pipeline/ProjectRunPipelineViewer.jsx static/bundles/projectPipeline.js static/bundles/projectRunPipeline.js
git commit -m "feat: wire nodeHighlights, onHighlightsChange, onNodeDataUpdated in both pipeline viewers"
```

---

## Task 9: End-to-end smoke test

- [ ] **Step 1: Run the full backend test suite**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_impact pipes.family.contrib.default.tests.test_policies pipes.myspace.tests.test_impact_apis --settings pipes.settings.local
```

Expected: All pass, `OK`

- [ ] **Step 2: Manual smoke test — project pipeline**

1. Open `http://localhost:8000`, log in as an Editor
2. Navigate to any project → Pipeline
3. Click a node — panel shows read-only fields + "Edit" button
4. Click "Edit" — fields become editable
5. Change `scheduled_end` to a date *earlier* than a child run's `scheduled_end`
6. Click "Submit" — panel transitions to Impact Plan showing a warning row
7. Verify the child node has an amber border on the canvas
8. Click "Back" — returns to edit mode with the draft value restored
9. Click "Submit" again, then "Apply" — panel returns to view mode with updated data
10. Verify the canvas node reflects the new value

- [ ] **Step 3: Manual smoke test — project run pipeline**

1. Navigate to any project → Runs → a project run detail page
2. Click a model node — panel shows fields + "Edit" button
3. Change any text field and click "Submit"
4. Verify Impact Plan appears (likely no impacts for a model text field)
5. Click "Apply" — panel returns to view mode

- [ ] **Step 4: Final commit**

```bash
git add .
git commit -m "feat: ADR 0015 update impact plan — complete implementation"
```
