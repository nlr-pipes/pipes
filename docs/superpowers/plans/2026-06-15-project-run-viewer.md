# Project Run Viewer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a ProjectRunDetailView that displays a ReactFlow diagram of model nodes and handoff edges for a specific project run, backed by new `ModelHandoff`/`ModelTopology` schemas, `EntityRelationship.metadata`, and config submission topology handling.

**Architecture:** Five independent tasks in dependency order: (1) schemas + migration, (2) config submission topology, (3) Django view + APIs, (4) React frontend, (5) template wiring. The React bundle `projectrun.js` reuses `ModelNode` and extends `AttributePanel` to support edge selection for displaying handoff lists.

**Tech Stack:** Django 6.0.x, Pydantic v2, Django REST Framework, ReactFlow (`@xyflow/react`), elkjs, Webpack 5, Bootstrap 5

---

## File Map

| Action | File |
|--------|------|
| Modify | `pipes/family/contrib/default/schemas/model.py` |
| Modify | `pipes/family/contrib/default/schemas/project_run.py` |
| Modify | `pipes/domain/models.py` |
| New migration | `pipes/domain/migrations/0002_entityrelationship_metadata.py` |
| Modify | `pipes/config/apis/ConfigSubmitAPI.py` |
| Modify | `pipes/config/views/ConfigRecordCreateView.py` |
| New | `pipes/family/views/project/ProjectRunDetailView.py` |
| Modify | `pipes/family/views/project/__init__.py` |
| Modify | `pipes/family/urls.py` |
| New | `pipes/family/templates/project/project-run-detail.html` |
| New | `pipes/family/apis/ProjectRunLoadAPI.py` |
| New | `pipes/family/apis/ProjectRunSaveAPI.py` |
| New | `pipes/family/tests/test_project_run_viewer.py` |
| New | `reactflow/src/projectrun/index.jsx` |
| New | `reactflow/src/projectrun/ProjectRunViewer.jsx` |
| Modify | `reactflow/src/pipeline/AttributePanel.jsx` |
| Modify | `reactflow/webpack.config.js` |

---

## Task 1: Schema additions + EntityRelationship.metadata migration

**Files:**
- Modify: `pipes/family/contrib/default/schemas/model.py`
- Modify: `pipes/family/contrib/default/schemas/project_run.py`
- Modify: `pipes/domain/models.py`
- New migration: `pipes/domain/migrations/0002_entityrelationship_metadata.py`
- Test: `pipes/family/tests/test_project_run_viewer.py` (partial — schema tests only)

- [ ] **Step 1: Write failing schema tests**

Create `pipes/family/tests/test_project_run_viewer.py`:

```python
from django.test import TestCase
from pipes.family.contrib.default.schemas.model import ModelHandoff, ModelTopology
from pipes.family.contrib.default.schemas.project_run import ProjectRunSchemaV1


class ModelHandoffSchemaTest(TestCase):

    def test_valid_handoff(self):
        h = ModelHandoff(description='Load profiles', scheduled_end='2023-06-30')
        self.assertEqual(h.description, 'Load profiles')
        self.assertEqual(h.scheduled_end, '2023-06-30')
        self.assertEqual(h.scheduled_start, '')
        self.assertEqual(h.notes, '')

    def test_handoff_requires_description(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ModelHandoff(scheduled_end='2023-06-30')

    def test_handoff_requires_scheduled_end(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ModelHandoff(description='Load profiles')


class ModelTopologySchemaTest(TestCase):

    def test_valid_topology(self):
        t = ModelTopology(from_model='dsgrid', to_model='rpm')
        self.assertEqual(t.from_model, 'dsgrid')
        self.assertEqual(t.to_model, 'rpm')
        self.assertEqual(t.handoffs, [])

    def test_topology_with_handoffs(self):
        t = ModelTopology(
            from_model='dsgrid',
            to_model='rpm',
            handoffs=[ModelHandoff(description='EV locations', scheduled_end='2023-07-10')],
        )
        self.assertEqual(len(t.handoffs), 1)
        self.assertEqual(t.handoffs[0].description, 'EV locations')

    def test_topology_requires_from_model(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ModelTopology(to_model='rpm')

    def test_topology_requires_to_model(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ModelTopology(from_model='dsgrid')


class ProjectRunSchemaTopologyTest(TestCase):

    def test_topology_defaults_to_empty(self):
        pr = ProjectRunSchemaV1(
            name='Run1',
            scheduled_start='2024-01-01',
            scheduled_end='2024-12-31',
        )
        self.assertEqual(pr.topology, [])

    def test_topology_is_parsed(self):
        pr = ProjectRunSchemaV1(
            name='Run1',
            scheduled_start='2024-01-01',
            scheduled_end='2024-12-31',
            topology=[
                {'from_model': 'dsgrid', 'to_model': 'rpm', 'handoffs': []}
            ],
        )
        self.assertEqual(len(pr.topology), 1)
        self.assertEqual(pr.topology[0].from_model, 'dsgrid')
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_run_viewer --settings pipes.settings.local 2>&1 | tail -10
```

Expected: `ImportError` — `ModelHandoff` and `ModelTopology` not yet defined.

- [ ] **Step 3: Add ModelHandoff and ModelTopology to model.py**

Edit `pipes/family/contrib/default/schemas/model.py`:

```python
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pipes.family.common.utils import parse_datetime

__all__ = ["ModelSchemaV1", "ScenarioMapping", "ModelHandoff", "ModelTopology"]


class ScenarioMapping(BaseModel):
    """Mapping model scenario to project scenarios."""

    model_scenario: str = Field(title="model_scenario", description="The model scenario name")
    project_scenarios: list[str] = Field(title="project_scenarios", description="List of project scenario names that the model scenario maps to")
    description: Optional[str] = Field(title="description", default="", description="Model scenario mapping description")
    other: dict = Field(title="other", default={}, description="other metadata info about the model scenario mapping in dictionary")

    model_config = ConfigDict(protected_namespaces=())


class ModelHandoff(BaseModel):
    """A single data handoff between two models.

    Attributes:
        description: What data is being handed off.
        scheduled_start: Handoff scheduled start date (YYYY-MM-DD). Optional.
        scheduled_end: Handoff scheduled end date (YYYY-MM-DD). Required.
        notes: Additional notes about this handoff.
    """

    description: str = Field(title="description", description="What data is being handed off")
    scheduled_start: Optional[str] = Field(title="scheduled_start", default="", description="Handoff scheduled start date")
    scheduled_end: str = Field(title="scheduled_end", description="Handoff scheduled end date")
    notes: str = Field(title="notes", default="", description="Additional notes")


class ModelTopology(BaseModel):
    """Directed handoff relationship between two models in a project run.

    Attributes:
        from_model: Name of the source model.
        to_model: Name of the target model.
        handoffs: List of data handoffs from from_model to to_model.
    """

    from_model: str = Field(title="from_model", description="Name of the source model")
    to_model: str = Field(title="to_model", description="Name of the target model")
    handoffs: list[ModelHandoff] = Field(title="handoffs", default=[], description="List of data handoffs")


class ModelSchemaV1(BaseModel):
    """Model schema."""

    name: str = Field(title="model", min_length=1, description="the model name")
    display_name: str | None = Field(title="display_name", default=None, description="Display name for this model.")
    type: str = Field(title="type", description="Type of model to use in graphic headers (e.g, 'Capacity Expansion')")
    description: str = Field(title="description", description="Description of the model")
    modeling_team: str = Field(title="modeling_team", description="Which modeling team to link this model to.")
    assumptions: list[str] = Field(title="assumptions", description="List of model assumptions", default=[])
    requirements: dict = Field(title="requirements", default={}, description="Model specific requirements (if different from Project and Project-Run)")
    scheduled_start: datetime = Field(title="scheduled_start", description="Schedule model start date in YYYY-MM-DD format")
    scheduled_end: datetime = Field(title="scheduled_end", description="Schedule model end date in YYYY-MM-DD format")
    expected_scenarios: list[str] = Field(title="expected_scenarios", description="List of expected model scenarios", default=[])
    scenario_mappings: list[ScenarioMapping] = Field(title="scenario_mappings", description="Model scenarios (if different) and how they map to the project scenarios", default=[])
    other: dict = Field(title="other", default={}, description="other metadata info about the model in dictionary")

    @field_validator("scheduled_start", mode="before")
    @classmethod
    def validate_scheduled_start(cls, value):
        try:
            value = parse_datetime(value)
        except Exception as e:
            raise ValueError(f"Invalid scheduled_start value: {value}; Error: {e}")
        return value

    @field_validator("scheduled_end", mode="before")
    @classmethod
    def validate_scheduled_end(cls, value):
        try:
            value = parse_datetime(value)
        except Exception as e:
            raise ValueError(f"Invalid scheduled_end value: {value}; Error: {e}")
        return value
```

- [ ] **Step 4: Add topology field to ProjectRunSchemaV1**

Edit `pipes/family/contrib/default/schemas/project_run.py`:

```python
from datetime import datetime

from pydantic import BaseModel, Field, field_validator
from pipes.family.common.utils import parse_datetime
from pipes.family.contrib.default.schemas.model import ModelTopology

__all__ = ["ProjectRunSchemaV1"]


class ProjectRunSchemaV1(BaseModel):
    """Project run creation schema."""

    name: str = Field(title="name", min_length=1, description="Project run name")
    description: str = Field(title="description", description="the description of this project run", default="")
    assumptions: list[str] = Field(title="assumptions", description="Assumptions associated with project run that differ from project", default=[])
    requirements: dict = Field(title="requirements", description="Requirements of the project run that differ from the project", default={})
    scenarios: list[str] = Field(title="scenarios", description="the scenarios of this project run", default=[])
    scheduled_start: datetime = Field(title="scheduled_start", description="Schedule project run start date in YYYY-MM-DD format")
    scheduled_end: datetime = Field(title="scheduled_end", description="Schedule project run end date in YYYY-MM-DD format")
    topology: list[ModelTopology] = Field(title="topology", default=[], description="Directed handoff relationships between models in this project run")

    @field_validator("scheduled_start", mode="before")
    @classmethod
    def validate_scheduled_start(cls, value):
        try:
            value = parse_datetime(value)
        except Exception as e:
            raise ValueError(f"Invalid scheduled_start value: {value}; Error: {e}")
        return value

    @field_validator("scheduled_end", mode="before")
    @classmethod
    def validate_scheduled_end(cls, value):
        try:
            value = parse_datetime(value)
        except Exception as e:
            raise ValueError(f"Invalid scheduled_end value: {value}; Error: {e}")
        return value
```

- [ ] **Step 5: Run schema tests — should pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_run_viewer --settings pipes.settings.local 2>&1 | tail -10
```

Expected: all 8 schema tests pass.

- [ ] **Step 6: Add metadata field to EntityRelationship**

Edit `pipes/domain/models.py` — add `metadata` field to `EntityRelationship` after the `label` field:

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
    metadata = models.JSONField(default=dict, blank=True, verbose_name='Metadata')

    # Audit fields
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Created At')
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )

    class Meta:
        verbose_name = 'Entity Relationship'
        verbose_name_plural = 'Entity Relationships'
        db_table = 'pipes_domain_entity_relationships'
        ordering = ['source', 'target']
        unique_together = [('source', 'target')]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(source=models.F('target')),
                name='domain_er_no_self_loop',
            ),
        ]
        indexes = [
            models.Index(fields=['source', 'label'], name='domain_er_source_label_idx'),
            models.Index(fields=['target', 'label'], name='domain_er_target_label_idx'),
        ]

    def __str__(self):
        label_str = f' [{self.label}]' if self.label else ''
        return f"{self.source} → {self.target}{label_str}"
```

- [ ] **Step 7: Generate and apply the migration**

```bash
docker compose exec app python manage.py makemigrations domain --name entityrelationship_metadata --settings pipes.settings.local
docker compose exec app python manage.py migrate --settings pipes.settings.local
```

Expected: migration file created at `pipes/domain/migrations/0002_entityrelationship_metadata.py` and applied cleanly.

- [ ] **Step 8: Run full test suite to check no regressions**

```bash
docker compose exec app python manage.py test pipes.family pipes.config pipes.domain --settings pipes.settings.local 2>&1 | tail -10
```

Expected: all tests pass.

- [ ] **Step 9: Commit**

```bash
git add pipes/family/contrib/default/schemas/model.py \
        pipes/family/contrib/default/schemas/project_run.py \
        pipes/domain/models.py \
        pipes/domain/migrations/0002_entityrelationship_metadata.py \
        pipes/family/tests/test_project_run_viewer.py
git commit -m "feat: add ModelHandoff, ModelTopology schemas, topology to ProjectRunSchemaV1, EntityRelationship.metadata"
```

---

## Task 2: Config submission — handoff edge creation

**Files:**
- Modify: `pipes/config/apis/ConfigSubmitAPI.py`
- Modify: `pipes/config/views/ConfigRecordCreateView.py`
- Test: `pipes/family/tests/test_project_run_viewer.py` (extend with submission tests)

- [ ] **Step 1: Write failing tests**

Add to `pipes/family/tests/test_project_run_viewer.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion, EntityRelationship


def _bind(user, entity, level=1):
    role, _ = AccessRole.objects.get_or_create(name=f'Role{level}', defaults={'level': level})
    ct = ContentType.objects.get_for_model(Entity)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=entity.pk,
        defaults={'role': role},
    )


TOML_WITH_TOPOLOGY = """
[project]
name = "Test Project"
title = ""
description = "A test project"
scheduled_start = "2024-01-01"
scheduled_end = "2024-12-31"

[project.owner]
first_name = "Alice"
last_name = "Smith"
email = "alice@example.com"
organization = "NLR"

[[project_runs]]
name = "Run1"
description = "First run"
scheduled_start = "2024-01-01"
scheduled_end = "2024-12-31"

  [[project_runs.topology]]
  from_model = "ModelA"
  to_model = "ModelB"

    [[project_runs.topology.handoffs]]
    description = "Load profiles"
    scheduled_start = ""
    scheduled_end = "2024-06-30"
    notes = ""

[[models]]
name = "ModelA"
type = "Capacity Expansion"
description = "Model A"
modeling_team = "TeamA"
scheduled_start = "2024-01-01"
scheduled_end = "2024-06-30"
project_run = "Run1"

[[models]]
name = "ModelB"
type = "Production Cost"
description = "Model B"
modeling_team = "TeamA"
scheduled_start = "2024-03-01"
scheduled_end = "2024-12-31"
project_run = "Run1"

[[teams]]
name = "TeamA"
description = "Team A"
"""


class ConfigSubmitTopologyTest(APITestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.user = User.objects.create_user(username='admin', password='pass')
        self.client.force_authenticate(user=self.user)

    def test_submit_creates_handoff_relationships(self):
        response = self.client.post(
            '/api/configs/create',
            data={'content': TOML_WITH_TOPOLOGY, 'format': 'TOML', 'name': 'test-config'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        model_a = Entity.objects.get(kind='model', name='ModelA')
        model_b = Entity.objects.get(kind='model', name='ModelB')
        rel = EntityRelationship.objects.get(source=model_a, target=model_b, label='handoff')
        self.assertIsNotNone(rel)
        self.assertEqual(len(rel.metadata['handoffs']), 1)
        self.assertEqual(rel.metadata['handoffs'][0]['description'], 'Load profiles')
        self.assertEqual(rel.metadata['handoffs'][0]['scheduled_end'], '2024-06-30')

    def test_submit_with_empty_topology_creates_no_handoff_edges(self):
        toml_no_topology = TOML_WITH_TOPOLOGY.replace(
            "  [[project_runs.topology]]\n  from_model = \"ModelA\"\n  to_model = \"ModelB\"\n\n    [[project_runs.topology.handoffs]]\n    description = \"Load profiles\"\n    scheduled_start = \"\"\n    scheduled_end = \"2024-06-30\"\n    notes = \"\"\n\n",
            "",
        )
        response = self.client.post(
            '/api/configs/create',
            data={'content': toml_no_topology, 'format': 'TOML', 'name': 'test-config-2'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertFalse(EntityRelationship.objects.filter(label='handoff').exists())
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_run_viewer.ConfigSubmitTopologyTest --settings pipes.settings.local 2>&1 | tail -10
```

Expected: tests fail — no `handoff` edges created yet.

- [ ] **Step 3: Add topology handling to ConfigSubmitAPI**

Edit `pipes/config/apis/ConfigSubmitAPI.py`. After the teams section (after line 119 — the `affiliated` link), add the handoff creation block:

```python
                # Handoffs — model 'handoff' model (per project_run topology)
                for run_instance in vd['project_runs']:
                    run_model_entities = {
                        name: ent for name, ent in model_entities.items()
                        if name in [m.name for m in validator._run_models.get(run_instance.name, [])]
                    }
                    for entry in run_instance.topology:
                        from_entity = run_model_entities.get(entry.from_model)
                        to_entity = run_model_entities.get(entry.to_model)
                        if from_entity and to_entity:
                            EntityRelationship.objects.create(
                                source=from_entity,
                                target=to_entity,
                                label='handoff',
                                metadata={"handoffs": [h.model_dump() for h in entry.handoffs]},
                                created_by=request.user,
                            )
```

The full `ConfigSubmitAPI.py` after the change (showing the relevant section):

```python
                # Teams — team 'affiliated' model + project '_contains' team
                team_entities = {}
                for t in vd['teams']:
                    team_entity = _create_entity('team', t)
                    team_entities[t.name] = team_entity
                    _link(project_entity, '_contains', team_entity)

                for model_instance, model_entity in model_entities.items():
                    model_schema = next(
                        (m for m in vd['models'] if m.name == model_instance), None
                    )
                    if model_schema and model_schema.modeling_team in team_entities:
                        _link(team_entities[model_schema.modeling_team], 'affiliated', model_entity)

                # Handoffs — model 'handoff' model (per project_run topology)
                for run_instance in vd['project_runs']:
                    run_model_entities = {
                        name: ent for name, ent in model_entities.items()
                        if name in [m.name for m in validator._run_models.get(run_instance.name, [])]
                    }
                    for entry in run_instance.topology:
                        from_entity = run_model_entities.get(entry.from_model)
                        to_entity = run_model_entities.get(entry.to_model)
                        if from_entity and to_entity:
                            EntityRelationship.objects.create(
                                source=from_entity,
                                target=to_entity,
                                label='handoff',
                                metadata={"handoffs": [h.model_dump() for h in entry.handoffs]},
                                created_by=request.user,
                            )

                return Response(
                    {'id': config_record.pk, 'entity_id': project_entity.pk},
                    status=status.HTTP_201_CREATED,
                )
```

- [ ] **Step 4: Add topology handling to ConfigRecordCreateView**

Edit `pipes/config/views/ConfigRecordCreateView.py`. After the affiliated link block (after line 302 — the `affiliated` link), add the same handoff block:

```python
                    # Handoffs — model 'handoff' model (per project_run topology)
                    for run_instance in vd['project_runs']:
                        run_model_entities = {
                            name: ent for name, ent in model_entities.items()
                            if name in [m.name for m in validator._run_models.get(run_instance.name, [])]
                        }
                        for entry in run_instance.topology:
                            from_entity = run_model_entities.get(entry.from_model)
                            to_entity = run_model_entities.get(entry.to_model)
                            if from_entity and to_entity:
                                EntityRelationship.objects.create(
                                    source=from_entity,
                                    target=to_entity,
                                    label='handoff',
                                    metadata={"handoffs": [h.model_dump() for h in entry.handoffs]},
                                    created_by=request.user,
                                )
```

- [ ] **Step 5: Run topology tests — should pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_run_viewer.ConfigSubmitTopologyTest --settings pipes.settings.local 2>&1 | tail -10
```

Expected: 2/2 pass.

- [ ] **Step 6: Run full test suite — no regressions**

```bash
docker compose exec app python manage.py test pipes.family pipes.config --settings pipes.settings.local 2>&1 | tail -10
```

Expected: all tests pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/config/apis/ConfigSubmitAPI.py \
        pipes/config/views/ConfigRecordCreateView.py \
        pipes/family/tests/test_project_run_viewer.py
git commit -m "feat: create handoff EntityRelationship edges from project_run topology on config submission"
```

---

## Task 3: ProjectRunDetailView + ProjectRunLoadAPI + ProjectRunSaveAPI

**Files:**
- New: `pipes/family/views/project/ProjectRunDetailView.py`
- Modify: `pipes/family/views/project/__init__.py`
- Modify: `pipes/family/urls.py`
- New: `pipes/family/templates/project/project-run-detail.html`
- New: `pipes/family/apis/ProjectRunLoadAPI.py`
- New: `pipes/family/apis/ProjectRunSaveAPI.py`
- Test: `pipes/family/tests/test_project_run_viewer.py` (extend)

- [ ] **Step 1: Write failing API tests**

Add to `pipes/family/tests/test_project_run_viewer.py`:

```python
from pipes.diagram.models import DiagramRecord


def _make_run(project, user):
    run = Entity.objects.create(family='default', kind='project_run', name='Run1', created_by=user)
    EntityVersion.objects.create(entity=run, version=1, metadata={'name': 'Run1'}, is_current=True)
    EntityRelationship.objects.create(source=project, target=run, label='runs', created_by=user)
    return run


def _make_model(name, user):
    m = Entity.objects.create(family='default', kind='model', name=name, created_by=user)
    EntityVersion.objects.create(entity=m, version=1, metadata={'name': name, 'type': 'CE'}, is_current=True)
    return m


class ProjectRunLoadAPITest(APITestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.user = User.objects.create_user(username='viewer2', password='pass')
        self.client.force_authenticate(user=self.user)
        self.project = Entity.objects.create(family='default', kind='project', name='P1', created_by=self.user)
        _bind(self.user, self.project, level=1)
        EntityVersion.objects.create(entity=self.project, version=1, metadata={'name': 'P1'}, is_current=True)
        self.run = _make_run(self.project, self.user)

    def test_load_returns_200(self):
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        self.assertEqual(response.status_code, 200)

    def test_load_returns_required_keys(self):
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        for key in ['diagram_id', 'has_data', 'nodes', 'edges']:
            self.assertIn(key, response.data)

    def test_load_returns_only_model_nodes(self):
        model_a = _make_model('ModelA', self.user)
        model_b = _make_model('ModelB', self.user)
        EntityRelationship.objects.create(source=self.run, target=model_a, label='requires', created_by=self.user)
        EntityRelationship.objects.create(source=self.run, target=model_b, label='requires', created_by=self.user)
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        node_types = [n['type'] for n in response.data['nodes']]
        self.assertNotIn('project_run', node_types)
        self.assertNotIn('project', node_types)
        self.assertIn('model', node_types)
        self.assertEqual(len(response.data['nodes']), 2)

    def test_load_returns_handoff_edges_with_metadata(self):
        model_a = _make_model('ModelA', self.user)
        model_b = _make_model('ModelB', self.user)
        EntityRelationship.objects.create(source=self.run, target=model_a, label='requires', created_by=self.user)
        EntityRelationship.objects.create(source=self.run, target=model_b, label='requires', created_by=self.user)
        EntityRelationship.objects.create(
            source=model_a, target=model_b, label='handoff',
            metadata={"handoffs": [{"description": "Load profiles", "scheduled_end": "2024-06-30", "scheduled_start": "", "notes": ""}]},
            created_by=self.user,
        )
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        edges = response.data['edges']
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]['label'], 'handoff')
        self.assertIn('data', edges[0])
        self.assertEqual(edges[0]['data']['handoffs'][0]['description'], 'Load profiles')

    def test_load_returns_no_non_handoff_edges(self):
        model_a = _make_model('ModelA', self.user)
        EntityRelationship.objects.create(source=self.run, target=model_a, label='requires', created_by=self.user)
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        edge_labels = [e['label'] for e in response.data['edges']]
        self.assertNotIn('requires', edge_labels)

    def test_load_403_for_unauthenticated(self):
        self.client.force_authenticate(user=None)
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        self.assertIn(response.status_code, [401, 403])

    def test_load_has_data_true_when_diagram_populated(self):
        diagram = self.run.anchored_diagrams.filter(view='pipeline').first()
        diagram.data = {'nodes': [], 'edges': [], 'viewport': {'x': 0, 'y': 0, 'zoom': 1}}
        diagram.save()
        response = self.client.get(f'/api/projectrun/{self.run.pk}/')
        self.assertTrue(response.data['has_data'])


class ProjectRunSaveAPITest(APITestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Contributor', defaults={'level': 2})
        self.user = User.objects.create_user(username='contrib2', password='pass')
        self.client.force_authenticate(user=self.user)
        self.project = Entity.objects.create(family='default', kind='project', name='P2', created_by=self.user)
        _bind(self.user, self.project, level=2)
        EntityVersion.objects.create(entity=self.project, version=1, metadata={'name': 'P2'}, is_current=True)
        self.run = _make_run(self.project, self.user)

    def test_save_stores_diagram_data(self):
        payload = {'nodes': [{'id': '1'}], 'edges': [], 'viewport': {'x': 0, 'y': 0, 'zoom': 1}}
        response = self.client.post(f'/api/projectrun/{self.run.pk}/save/', data=payload, format='json')
        self.assertEqual(response.status_code, 200)
        diagram = self.run.anchored_diagrams.filter(view='pipeline').first()
        diagram.refresh_from_db()
        self.assertEqual(diagram.data['nodes'][0]['id'], '1')

    def test_save_403_for_viewer(self):
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        viewer = User.objects.create_user(username='viewer3', password='pass')
        _bind(viewer, self.project, level=1)
        self.client.force_authenticate(user=viewer)
        response = self.client.post(f'/api/projectrun/{self.run.pk}/save/', data={}, format='json')
        self.assertEqual(response.status_code, 403)
```

- [ ] **Step 2: Run API tests to confirm they fail (URLs not yet defined)**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_run_viewer.ProjectRunLoadAPITest pipes.family.tests.test_project_run_viewer.ProjectRunSaveAPITest --settings pipes.settings.local 2>&1 | tail -10
```

Expected: 404 errors — URLs not yet registered.

- [ ] **Step 3: Create ProjectRunLoadAPI**

Create `pipes/family/apis/ProjectRunLoadAPI.py`:

```python
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.domain.utils import downstream, upstream


class ProjectRunLoadAPI(APIView):
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, run_pk):
        run = get_object_or_404(Entity, pk=run_pk, kind='project_run')

        project = upstream(run).filter(kind='project').first()
        if not project:
            return Response({'error': 'Project not found.'}, status=status.HTTP_404_NOT_FOUND)

        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        diagram = run.anchored_diagrams.filter(view='pipeline').first()
        if not diagram:
            diagram = DiagramRecord.objects.create(
                name=f"{run.name} — Project Run",
                family=run.family,
                anchor=run,
                view='pipeline',
                created_by=request.user,
            )

        has_data = bool(diagram.data)

        if has_data:
            return Response({
                'diagram_id': diagram.pk,
                'has_data': True,
                **diagram.data,
            })

        # First visit — assemble model nodes and handoff edges
        model_entities = list(downstream(run).filter(kind='model'))
        model_ids = [m.pk for m in model_entities]

        versions = {
            v.entity_id: v
            for v in EntityVersion.objects.filter(
                entity_id__in=model_ids, is_current=True
            ).select_related('entity')
        }

        handoff_rels = EntityRelationship.objects.filter(
            source_id__in=model_ids,
            target_id__in=model_ids,
            label='handoff',
        ).values('id', 'source_id', 'target_id', 'label', 'metadata')

        nodes = [
            {
                'id': str(entity_id),
                'type': 'model',
                'position': {'x': 0, 'y': 0},
                'data': {**v.metadata, '_kind_label': 'Model'},
            }
            for entity_id, v in versions.items()
        ]

        edges = [
            {
                'id': str(r['id']),
                'source': str(r['source_id']),
                'target': str(r['target_id']),
                'label': r['label'],
                'data': r['metadata'],
            }
            for r in handoff_rels
        ]

        return Response({
            'diagram_id': diagram.pk,
            'has_data': False,
            'nodes': nodes,
            'edges': edges,
        })
```

- [ ] **Step 4: Create ProjectRunSaveAPI**

Create `pipes/family/apis/ProjectRunSaveAPI.py`:

```python
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity
from pipes.domain.utils import upstream


class ProjectRunSaveAPI(APIView):
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, run_pk):
        run = get_object_or_404(Entity, pk=run_pk, kind='project_run')

        project = upstream(run).filter(kind='project').first()
        if not project:
            return Response({'error': 'Project not found.'}, status=status.HTTP_404_NOT_FOUND)

        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=2):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        diagram = run.anchored_diagrams.filter(view='pipeline').first()
        if not diagram:
            diagram = DiagramRecord.objects.create(
                name=f"{run.name} — Project Run",
                family=run.family,
                anchor=run,
                view='pipeline',
                created_by=request.user,
            )

        diagram.data = request.data
        diagram.save(update_fields=['data'])

        return Response({'diagram_id': diagram.pk})
```

- [ ] **Step 5: Create ProjectRunDetailView**

Create `pipes/family/views/project/ProjectRunDetailView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.views.generic import TemplateView

from pipes.access.utils import user_has_role_on_object
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity
from pipes.domain.utils import downstream


class ProjectRunDetailView(LoginRequiredMixin, TemplateView):
    template_name = 'project/project-run-detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        project = get_object_or_404(Entity, pk=self.kwargs['project_pk'])

        if not self.request.user.is_superuser and not user_has_role_on_object(
            self.request.user, project, min_level=1
        ):
            raise PermissionDenied

        run = get_object_or_404(
            downstream(project).filter(kind='project_run'),
            pk=self.kwargs['run_pk'],
        )

        diagram = run.anchored_diagrams.filter(view='pipeline').first()
        if not diagram:
            diagram = DiagramRecord.objects.create(
                name=f"{run.name} — Project Run",
                family=run.family,
                anchor=run,
                view='pipeline',
                created_by=self.request.user,
            )

        context['entity'] = project
        context['run_entity'] = run
        context['diagram'] = diagram
        return context
```

- [ ] **Step 6: Register views and URLs**

Edit `pipes/family/views/project/__init__.py`:

```python
from .ProjectDeleteView import ProjectDeleteView
from .ProjectListView import ProjectListView
from .ProjectMilestoneListView import ProjectMilestoneListView
from .ProjectModelDetailView import ProjectModelDetailView
from .ProjectModelListView import ProjectModelListView
from .ProjectOverviewView import ProjectOverviewView
from .ProjectPipelineView import ProjectPipelineView
from .ProjectRunDetailView import ProjectRunDetailView
from .ProjectTeamDetailView import ProjectTeamDetailView
from .ProjectTeamListView import ProjectTeamListView
from .ProjectTimelineView import ProjectTimelineView
```

Edit `pipes/family/urls.py` — full updated file:

```python
from django.urls import path

from pipes.family.apis.PipelineLoadAPI import PipelineLoadAPI
from pipes.family.apis.PipelineSaveAPI import PipelineSaveAPI
from pipes.family.apis.PipelineMetadataAPI import PipelineMetadataAPI
from pipes.family.apis.ProjectRunLoadAPI import ProjectRunLoadAPI
from pipes.family.apis.ProjectRunSaveAPI import ProjectRunSaveAPI
from pipes.family.views import (
    ProjectDeleteView,
    ProjectListView,
    ProjectModelDetailView,
    ProjectModelListView,
    ProjectOverviewView,
    ProjectPipelineView,
    ProjectRunDetailView,
    ProjectTimelineView,
    ProjectMilestoneListView,
    ProjectTeamDetailView,
    ProjectTeamListView,
)


urlpatterns = [
    path("api/pipeline/<int:project_pk>/",
         PipelineLoadAPI.as_view(), name="api_pipeline_load"),
    path("api/pipeline/<int:project_pk>/save/",
         PipelineSaveAPI.as_view(), name="api_pipeline_save"),
    path("api/pipeline/metadata/<int:entity_pk>/",
         PipelineMetadataAPI.as_view(), name="api_pipeline_metadata"),

    path("api/projectrun/<int:run_pk>/",
         ProjectRunLoadAPI.as_view(), name="api_projectrun_load"),
    path("api/projectrun/<int:run_pk>/save/",
         ProjectRunSaveAPI.as_view(), name="api_projectrun_save"),

    path("myproject/projects/",
         ProjectListView.as_view(), name="project_list",
         kwargs={'family': 'default', 'kind': 'project'}),
    path("myproject/milestones/",
         ProjectMilestoneListView.as_view(), name="project_milestone_list"),
    path("project/<int:pk>/overview/",
         ProjectOverviewView.as_view(), name="project_overview"),
    path("project/<int:pk>/pipeline/",
         ProjectPipelineView.as_view(), name="entity_pipeline"),
    path("project/<int:pk>/timeline/",
         ProjectTimelineView.as_view(), name="entity_timeline"),
    path("project/<int:pk>/models/",
         ProjectModelListView.as_view(), name="project_model_list"),
    path("project/<int:project_pk>/models/<int:model_pk>/",
         ProjectModelDetailView.as_view(), name="project_model_detail"),
    path("project/<int:pk>/teams/",
         ProjectTeamListView.as_view(), name="project_team_list"),
    path("project/<int:project_pk>/teams/<int:team_pk>/",
         ProjectTeamDetailView.as_view(), name="project_team_detail"),
    path("project/<int:project_pk>/runs/<int:run_pk>/",
         ProjectRunDetailView.as_view(), name="project_run_detail"),
    path("project/<int:pk>/delete/",
         ProjectDeleteView.as_view(), name="project_delete"),
]
```

- [ ] **Step 7: Run API tests — expect TemplateDoesNotExist for view test, API tests should pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_run_viewer.ProjectRunLoadAPITest pipes.family.tests.test_project_run_viewer.ProjectRunSaveAPITest --settings pipes.settings.local 2>&1 | tail -10
```

Expected: all API tests pass.

- [ ] **Step 8: Create the template**

Create `pipes/family/templates/project/project-run-detail.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
  <style>
    #projectrun-wrapper {
      display: flex;
      height: calc(100vh - 140px);
      gap: 0;
    }
    #projectrun-canvas {
      flex: 0 0 65%;
      min-width: 0;
      border-right: 1px solid #dee2e6;
      position: relative;
    }
    #projectrun-attr-panel {
      flex: 0 0 35%;
      min-width: 0;
      overflow-y: auto;
    }
  </style>
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">{{ entity.name }}</a></li>
      <li class="breadcrumb-item active" aria-current="page">Project Run({{ run_entity.name }})</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project/project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
  <div id="projectrun-wrapper">
    <div
      id="projectrun-canvas"
      data-diagram-id="{{ diagram.pk }}"
      data-load-url="{% url 'api_projectrun_load' run_entity.pk %}"
      data-save-url="{% url 'api_projectrun_save' run_entity.pk %}"
      data-csrf-token="{{ csrf_token }}"
    ></div>
    <div id="projectrun-attr-panel"></div>
  </div>
  <script src="{% static 'bundles/projectrun.js' %}"></script>
  <script>
    window.initProjectRunViewer(
      document.getElementById('projectrun-canvas'),
      document.getElementById('projectrun-attr-panel')
    );
  </script>
{% endblock content %}
```

- [ ] **Step 9: Run full test suite**

```bash
docker compose exec app python manage.py test pipes.family pipes.config --settings pipes.settings.local 2>&1 | tail -10
```

Expected: all tests pass.

- [ ] **Step 10: Commit**

```bash
git add pipes/family/apis/ProjectRunLoadAPI.py \
        pipes/family/apis/ProjectRunSaveAPI.py \
        pipes/family/views/project/ProjectRunDetailView.py \
        pipes/family/views/project/__init__.py \
        pipes/family/urls.py \
        pipes/family/templates/project/project-run-detail.html \
        pipes/family/tests/test_project_run_viewer.py
git commit -m "feat: add ProjectRunDetailView, ProjectRunLoadAPI, ProjectRunSaveAPI"
```

---

## Task 4: React frontend — ProjectRunViewer + extended AttributePanel

**Files:**
- New: `reactflow/src/projectrun/index.jsx`
- New: `reactflow/src/projectrun/ProjectRunViewer.jsx`
- Modify: `reactflow/src/pipeline/AttributePanel.jsx`
- Modify: `reactflow/webpack.config.js`

- [ ] **Step 1: Add projectrun entry point to webpack.config.js**

Edit `reactflow/webpack.config.js`:

```js
const path = require('path');

module.exports = {
  entry: {
    reactflow: './src/index.jsx',
    pipeline:   './src/pipeline/index.jsx',
    projectrun: './src/projectrun/index.jsx',
  },
  output: {
    path: path.resolve(__dirname, 'dist'),
    filename: '[name].js',
  },
  module: {
    rules: [
      {
        test: /\.(js|jsx)$/,
        exclude: /node_modules/,
        use: { loader: 'babel-loader' },
      },
      {
        test: /\.css$/,
        use: ['style-loader', 'css-loader'],
      },
    ],
  },
  resolve: {
    extensions: ['.js', '.jsx'],
  },
};
```

- [ ] **Step 2: Create the projectrun directory**

```bash
mkdir -p /Users/jgu2/Workspace/pipes/pipes/reactflow/src/projectrun
```

- [ ] **Step 3: Create ProjectRunViewer.jsx**

Create `reactflow/src/projectrun/ProjectRunViewer.jsx`:

```jsx
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  useReactFlow,
  ReactFlowProvider,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import ELK from 'elkjs/lib/elk.bundled.js';

import ModelNode from '../pipeline/nodes/ModelNode';
import AttributePanel from '../pipeline/AttributePanel';

const nodeTypes = { model: ModelNode };

const ELK_OPTIONS = {
  'elk.algorithm': 'layered',
  'elk.direction': 'DOWN',
  'elk.layered.spacing.nodeNodeBetweenLayers': '80',
  'elk.spacing.nodeNode': '40',
};

async function applyElkLayout(nodes, edges) {
  const elk = new ELK();
  const graph = {
    id: 'root',
    layoutOptions: ELK_OPTIONS,
    children: nodes.map(n => ({ id: n.id, width: 200, height: 70 })),
    edges: edges.map(e => ({ id: e.id, sources: [e.source], targets: [e.target] })),
  };
  const layout = await elk.layout(graph);
  return nodes.map(n => {
    const pos = layout.children.find(c => c.id === n.id);
    return { ...n, position: { x: pos.x, y: pos.y } };
  });
}

function ProjectRunViewerInner({ loadUrl, saveUrl, csrfToken, attrPanelEl }) {
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [selectedNode, setSelectedNode] = useState(null);
  const [selectedEdge, setSelectedEdge] = useState(null);
  const [isDirty, setIsDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const attrRootRef = useRef(null);
  const { toObject, setViewport } = useReactFlow();

  useEffect(() => {
    fetch(loadUrl, { credentials: 'same-origin' })
      .then(r => r.json())
      .then(async data => {
        if (data.has_data) {
          setNodes(data.nodes || []);
          setEdges(data.edges || []);
          if (data.viewport) setViewport(data.viewport);
        } else {
          const laid = await applyElkLayout(data.nodes || [], data.edges || []);
          setNodes(laid);
          setEdges(data.edges || []);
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

  const metadataSaveUrl = saveUrl.replace('/save/', '/metadata/__entity_pk__/').replace('/projectrun/', '/pipeline/');

  const panel = (
    <AttributePanel
      selectedNode={selectedNode}
      selectedEdge={selectedEdge}
      saveUrl={metadataSaveUrl}
      csrfToken={csrfToken}
    />
  );

  useEffect(() => {
    if (!attrPanelEl) return;
    if (!attrRootRef.current) {
      attrRootRef.current = createRoot(attrPanelEl);
    }
    attrRootRef.current.render(panel);
  }, [selectedNode, selectedEdge, attrPanelEl]);

  return (
    <div style={{ width: '100%', height: '100%', position: 'relative' }}>
      <div style={{
        position: 'absolute', top: 10, left: 10, zIndex: 10,
        display: 'flex', gap: '8px', alignItems: 'center',
      }}>
        <button
          className="btn btn-sm"
          style={{ background: '#0079C2', color: '#fff', minWidth: '80px' }}
          onClick={handleSave}
          disabled={!isDirty || saving}
        >
          {saving ? 'Saving…' : isDirty ? '● Save' : 'Save'}
        </button>
      </div>

      <ReactFlow
        nodes={nodes}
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

export default function ProjectRunViewer({ canvasEl, attrPanelEl }) {
  const loadUrl = canvasEl.dataset.loadUrl;
  const saveUrl = canvasEl.dataset.saveUrl;
  const csrfToken = canvasEl.dataset.csrfToken;

  return (
    <ReactFlowProvider>
      <ProjectRunViewerInner
        loadUrl={loadUrl}
        saveUrl={saveUrl}
        csrfToken={csrfToken}
        attrPanelEl={attrPanelEl}
      />
    </ReactFlowProvider>
  );
}
```

- [ ] **Step 4: Create the entry point**

Create `reactflow/src/projectrun/index.jsx`:

```jsx
import React from 'react';
import { createRoot } from 'react-dom/client';
import ProjectRunViewer from './ProjectRunViewer';

window.initProjectRunViewer = function(canvasEl, attrPanelEl) {
  if (!canvasEl) return;
  const root = createRoot(canvasEl);
  root.render(<ProjectRunViewer canvasEl={canvasEl} attrPanelEl={attrPanelEl} />);
};
```

- [ ] **Step 5: Extend AttributePanel to support selectedEdge**

Edit `reactflow/src/pipeline/AttributePanel.jsx`. The full updated file:

```jsx
import React, { useState, useEffect } from 'react';

function toLabel(key) {
  return key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function renderValue(value) {
  if (value === null || value === undefined) {
    return <span className="text-muted">—</span>;
  }
  if (typeof value === 'boolean') {
    return (
      <span className="badge" style={{ background: value ? '#7DA544' : '#626D72', color: '#fff' }}>
        {value ? 'Yes' : 'No'}
      </span>
    );
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-muted">—</span>;
    return (
      <ul className="mb-0" style={{ fontSize: '0.78rem', paddingLeft: '1rem', listStylePosition: 'inside' }}>
        {value.map((item, i) => (
          <li key={i} style={{ paddingTop: '1px', paddingBottom: '1px' }}>{renderValue(item)}</li>
        ))}
      </ul>
    );
  }
  if (typeof value === 'object') {
    const entries = Object.entries(value);
    if (entries.length === 0) return <span className="text-muted">—</span>;
    return (
      <div style={{
        background: '#fff',
        border: '1px solid #e9ecef',
        borderRadius: '4px',
        padding: '4px 6px',
        fontSize: '0.75rem',
      }}>
        {entries.map(([k, v]) => (
          <div key={k} style={{ display: 'flex', gap: '6px', padding: '1px 0' }}>
            <span className="text-muted" style={{ whiteSpace: 'nowrap', minWidth: '35%', flexShrink: 0 }}>
              {toLabel(k)}
            </span>
            <span style={{ wordBreak: 'break-word' }}>{renderValue(v)}</span>
          </div>
        ))}
      </div>
    );
  }
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}(T|$)/.test(value)) {
    return value.slice(0, 10);
  }
  return String(value);
}

function HandoffPanel({ edge }) {
  const handoffs = edge.data?.handoffs || [];

  return (
    <div className="d-flex flex-column h-100">
      <div className="p-3 border-bottom" style={{ background: '#f8f9fa' }}>
        <div className="small text-muted text-uppercase fw-semibold" style={{ fontSize: '0.65rem', letterSpacing: '0.05em' }}>
          Handoff
        </div>
        <div className="fw-semibold" style={{ fontSize: '0.85rem' }}>
          {handoffs.length} handoff{handoffs.length !== 1 ? 's' : ''}
        </div>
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
                  <td className="small text-muted" style={{ whiteSpace: 'nowrap' }}>
                    {h.scheduled_start ? h.scheduled_start.slice(0, 10) : '—'}
                  </td>
                  <td className="small text-muted" style={{ whiteSpace: 'nowrap' }}>
                    {h.scheduled_end ? h.scheduled_end.slice(0, 10) : '—'}
                  </td>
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

export default function AttributePanel({ selectedNode, selectedEdge, saveUrl, csrfToken }) {
  const [editedMetadata, setEditedMetadata] = useState({});
  const [isDirty, setIsDirty] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (selectedNode) {
      setEditedMetadata({ ...selectedNode.data });
      setIsDirty(false);
    }
  }, [selectedNode?.id]);

  const handleChange = (key, value) => {
    setEditedMetadata(prev => ({ ...prev, [key]: value }));
    setIsDirty(true);
  };

  const handleSave = async () => {
    setSaving(true);
    await fetch(saveUrl.replace('__entity_pk__', selectedNode.id), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrfToken,
      },
      body: JSON.stringify({ metadata: editedMetadata }),
    });
    setSaving(false);
    setIsDirty(false);
  };

  if (selectedEdge) {
    return <HandoffPanel edge={selectedEdge} />;
  }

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

  const { _kind_label, _version, name, ...displayFields } = selectedNode.data;

  return (
    <div className="d-flex flex-column h-100">
      <div className="p-3 border-bottom" style={{ background: '#f8f9fa' }}>
        <div className="small text-muted text-uppercase fw-semibold" style={{ fontSize: '0.65rem', letterSpacing: '0.05em' }}>
          {_kind_label || selectedNode.type}
        </div>
        <div className="fw-semibold">{name}</div>
      </div>

      <div className="flex-grow-1 overflow-auto p-3">
        <table className="table table-sm table-striped mb-0">
          <tbody>
            {Object.entries(displayFields).map(([key, value]) => (
              <tr key={key}>
                <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '28%', verticalAlign: 'top' }}>
                  {toLabel(key)}
                </td>
                <td className="small" style={{ verticalAlign: 'top' }}>
                  {typeof value === 'string' || typeof value === 'number' ? (() => {
                    const displayVal = typeof editedMetadata[key] === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(editedMetadata[key])
                      ? editedMetadata[key].slice(0, 10)
                      : (editedMetadata[key] ?? '');
                    const isLong = typeof displayVal === 'string' && displayVal.length > 60;
                    return isLong ? (
                      <textarea
                        className="form-control form-control-sm"
                        rows={Math.min(6, Math.ceil(displayVal.length / 60))}
                        value={displayVal}
                        onChange={e => handleChange(key, e.target.value)}
                        style={{ resize: 'vertical' }}
                      />
                    ) : (
                      <input
                        type="text"
                        className="form-control form-control-sm"
                        value={displayVal}
                        onChange={e => handleChange(key, e.target.value)}
                      />
                    );
                  })() : (
                    renderValue(value)
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="p-3 border-top">
        <button
          className="btn btn-sm w-100"
          style={{ background: '#0079C2', color: '#fff' }}
          onClick={handleSave}
          disabled={!isDirty || saving}
        >
          {saving ? 'Saving…' : isDirty ? '● Save' : 'Save'}
        </button>
      </div>
    </div>
  );
}
```

- [ ] **Step 6: Build the frontend**

```bash
cd /Users/jgu2/Workspace/pipes/pipes/reactflow && npm run build 2>&1 | tail -20
```

Expected: build succeeds, `dist/projectrun.js` is produced alongside `dist/pipeline.js`.

- [ ] **Step 7: Verify pipeline page is unaffected**

The `PipelineViewer` passes `selectedNode` but not `selectedEdge` to `AttributePanel`. Verify the pipeline still builds and `AttributePanel` handles `selectedEdge={undefined}` correctly — the `if (selectedEdge)` guard treats `undefined` as falsy, so it falls through to the node/empty logic. No change needed.

- [ ] **Step 8: Commit**

```bash
git add reactflow/src/projectrun/index.jsx \
        reactflow/src/projectrun/ProjectRunViewer.jsx \
        reactflow/src/pipeline/AttributePanel.jsx \
        reactflow/webpack.config.js
git commit -m "feat: add ProjectRunViewer React component and extend AttributePanel for edge selection"
```

---

## Task 5: Wire project run links from the project overview

**Files:**
- Modify: `pipes/family/templates/project/project-overview.html`

The project overview page already lists project runs in a table. The run names are currently plain text or have no link. This task wires each run name to `project_run_detail`.

- [ ] **Step 1: Find the project runs table in the overview template**

```bash
grep -n "run\|project_run" /Users/jgu2/Workspace/pipes/pipes/pipes/family/templates/project/project-overview.html | head -20
```

- [ ] **Step 2: Add link to each project run row**

Locate the run name cell in the project runs table. Replace the plain text with a link:

```html
<a href="{% url 'project_run_detail' entity.pk run.entity.pk %}">{{ run.name }}</a>
```

The exact edit depends on the current template content found in Step 1. The pattern is: wherever `run.name` is rendered as plain text in the runs table, wrap it in the URL tag above. The context variable `entity` is the project; `run.entity` (or `run.pk` depending on the view context) is the project run entity.

- [ ] **Step 3: Run full test suite**

```bash
docker compose exec app python manage.py test pipes.family --settings pipes.settings.local 2>&1 | tail -10
```

Expected: all tests pass.

- [ ] **Step 4: Commit**

```bash
git add pipes/family/templates/project/project-overview.html
git commit -m "feat: link project run names on project overview to ProjectRunDetailView"
```
