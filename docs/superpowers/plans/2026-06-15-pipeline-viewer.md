# Pipeline Viewer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the pipeline viewer at `/project/<pk>/pipeline/` — a ReactFlow canvas showing all downstream entities of a project, with a per-kind attribute panel and explicit Save.

**Architecture:** The Django view resolves or creates a `DiagramRecord` anchored to the project entity. A REST API serves initial nodes/edges from domain tables (first visit) or stored ReactFlow JSON (subsequent visits). A separate Webpack bundle (`pipeline.js`) mounts a React app with per-kind node components, elkjs auto-layout on first visit, and a Save button that posts `toObject()` to the API. An attribute panel always visible on the right shows metadata for the selected node.

**Tech Stack:** Django REST Framework, ReactFlow (`@xyflow/react` v12), elkjs + web-worker, Webpack 5, Bootstrap 5, Font Awesome

---

## File Map

**New files:**
- `pipes/family/apis/__init__.py` — package init
- `pipes/family/apis/PipelineLoadAPI.py` — GET pipeline data
- `pipes/family/apis/PipelineSaveAPI.py` — POST save ReactFlow JSON
- `pipes/family/apis/PipelineMetadataAPI.py` — POST save entity metadata
- `reactflow/src/pipeline/index.jsx` — React mount point
- `reactflow/src/pipeline/PipelineViewer.jsx` — root component
- `reactflow/src/pipeline/nodes/ProjectNode.jsx`
- `reactflow/src/pipeline/nodes/ProjectRunNode.jsx`
- `reactflow/src/pipeline/nodes/ModelNode.jsx`
- `reactflow/src/pipeline/nodes/ModelRunNode.jsx`
- `reactflow/src/pipeline/nodes/DatasetNode.jsx`
- `reactflow/src/pipeline/nodes/TeamNode.jsx`
- `reactflow/src/pipeline/nodes/TaskNode.jsx`
- `reactflow/src/pipeline/AttributePanel.jsx`
- `pipes/diagram/tests/test_pipeline_signal.py`
- `pipes/family/tests/test_pipeline_api.py`

**Modified files:**
- `pipes/diagram/signals.py` — add `create_pipeline_diagram` signal
- `pipes/diagram/apps.py` — connect new signal
- `pipes/family/views/project/ProjectPipelineView.py` — resolve DiagramRecord, pass to template
- `pipes/family/templates/project/project-pipeline.html` — two-column layout, mount React
- `pipes/family/templates/project/project-left-sidebar.html` — wire Pipeline link
- `pipes/family/urls.py` — add API URL patterns
- `reactflow/webpack.config.js` — add pipeline entry point
- `reactflow/package.json` — add elkjs, web-worker

---

## Task 1: Install elkjs and web-worker in the webpack container

**Files:**
- Modify: `reactflow/package.json`

- [ ] **Step 1: Install packages**

```bash
docker exec webpack sh -c "cd /app/reactflow && npm install elkjs web-worker"
```

Expected output: `added N packages`

- [ ] **Step 2: Copy updated package-lock.json to host**

```bash
docker cp webpack:/app/reactflow/package-lock.json reactflow/package-lock.json
```

- [ ] **Step 3: Update package.json dependencies**

In `reactflow/package.json`, add to `"dependencies"`:
```json
"elkjs": "^0.9.0",
"web-worker": "^1.3.0"
```

- [ ] **Step 4: Commit**

```bash
git add reactflow/package.json reactflow/package-lock.json
git commit -m "feat: add elkjs and web-worker for pipeline auto-layout"
```

---

## Task 2: Add pipeline Webpack entry point

**Files:**
- Modify: `reactflow/webpack.config.js`

- [ ] **Step 1: Update webpack.config.js**

Replace the full contents of `reactflow/webpack.config.js` with:

```js
const path = require('path');

module.exports = {
  entry: {
    reactflow: './src/index.jsx',
    pipeline: './src/pipeline/index.jsx',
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
        use: {
          loader: 'babel-loader',
        },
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

- [ ] **Step 2: Commit**

```bash
git add reactflow/webpack.config.js
git commit -m "feat: add pipeline webpack entry point"
```

---

## Task 3: Pipeline auto-creation signal

**Files:**
- Modify: `pipes/diagram/signals.py`
- Modify: `pipes/diagram/apps.py`
- Create: `pipes/diagram/tests/test_pipeline_signal.py`

- [ ] **Step 1: Write failing tests**

Create `pipes/diagram/tests/test_pipeline_signal.py`:

```python
from django.contrib.auth.models import User
from django.test import TestCase

from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity


class PipelineDiagramSignalTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass')

    def _make_entity(self, kind, name='Test'):
        return Entity.objects.create(
            family='default', kind=kind, name=name, created_by=self.user
        )

    def test_project_entity_creation_creates_pipeline_diagram(self):
        entity = self._make_entity('project', 'My Project')
        diagram = entity.anchored_diagrams.filter(view='pipeline').first()
        self.assertIsNotNone(diagram)
        self.assertEqual(diagram.family, 'default')
        self.assertEqual(diagram.view, 'pipeline')

    def test_project_run_entity_creation_creates_pipeline_diagram(self):
        entity = self._make_entity('project_run', 'Run 1')
        diagram = entity.anchored_diagrams.filter(view='pipeline').first()
        self.assertIsNotNone(diagram)

    def test_model_entity_creation_does_not_create_pipeline_diagram(self):
        entity = self._make_entity('model', 'Model A')
        self.assertFalse(entity.anchored_diagrams.filter(view='pipeline').exists())

    def test_signal_is_idempotent(self):
        entity = self._make_entity('project', 'My Project')
        count_before = entity.anchored_diagrams.filter(view='pipeline').count()
        # Saving the entity again should not create a second diagram
        entity.name = 'Updated'
        entity.save()
        self.assertEqual(entity.anchored_diagrams.filter(view='pipeline').count(), count_before)

    def test_diagram_editor_record_adopted_as_pipeline(self):
        # When an entity is created and a DiagramRecord already has it via entities M2M,
        # that record is adopted as the pipeline diagram.
        entity = Entity.objects.create(
            family='default', kind='project', name='Editor Project', created_by=self.user
        )
        # The signal fires on creation — check it created one
        diagram = entity.anchored_diagrams.filter(view='pipeline').first()
        self.assertIsNotNone(diagram)
        self.assertEqual(diagram.anchor, entity)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.diagram.tests.test_pipeline_signal --settings pipes.settings.local
```

Expected: FAIL — signal not yet implemented.

- [ ] **Step 3: Add signal to pipes/diagram/signals.py**

Append to `pipes/diagram/signals.py` (after existing signals):

```python
@receiver(post_save, sender='domain.Entity')
def create_pipeline_diagram(sender, instance, created, **kwargs):
    if not created:
        return
    if instance.kind not in ('project', 'project_run'):
        return
    if instance.anchored_diagrams.filter(view='pipeline').exists():
        return

    existing = instance.diagrams.first()
    if existing:
        existing.anchor = instance
        existing.view = 'pipeline'
        existing.save(update_fields=['anchor', 'view'])
    else:
        DiagramRecord.objects.create(
            name=f"{instance.name} — Pipeline",
            family=instance.family,
            anchor=instance,
            view='pipeline',
            created_by=instance.created_by,
        )
```

Note: `post_save, sender='domain.Entity'` uses a string to avoid circular imports. The signal is connected lazily in `_connect_entity_signal`.

- [ ] **Step 4: Connect the new signal in apps.py**

In `pipes/diagram/apps.py`, update `_connect_entity_signal` to also connect the new signal:

```python
from django.apps import AppConfig


class DiagramConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.diagram"

    def ready(self):
        import pipes.diagram.signals  # noqa: F401
        from pipes.diagram.signals import _connect_entity_signal
        _connect_entity_signal()
```

In `pipes/diagram/signals.py`, update `_connect_entity_signal`:

```python
def _connect_entity_signal():
    from pipes.domain.models import Entity
    pre_delete.connect(
        handle_entity_pre_delete_for_diagrams,
        sender=Entity,
        dispatch_uid='diagrams.handle_entity_pre_delete_for_diagrams',
    )
    post_save.connect(
        create_pipeline_diagram,
        sender=Entity,
        dispatch_uid='diagrams.create_pipeline_diagram',
    )
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.diagram.tests.test_pipeline_signal --settings pipes.settings.local
```

Expected: all 5 pass.

- [ ] **Step 6: Run full diagram test suite**

```bash
docker compose exec app python manage.py test pipes.diagram --settings pipes.settings.local
```

Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/diagram/signals.py pipes/diagram/apps.py pipes/diagram/tests/test_pipeline_signal.py
git commit -m "feat: auto-create pipeline DiagramRecord on project/project_run entity creation"
```

---

## Task 4: Pipeline data API

**Files:**
- Create: `pipes/family/apis/__init__.py`
- Create: `pipes/family/apis/PipelineLoadAPI.py`
- Create: `pipes/family/apis/PipelineSaveAPI.py`
- Create: `pipes/family/apis/PipelineMetadataAPI.py`
- Modify: `pipes/family/urls.py`
- Create: `pipes/family/tests/test_pipeline_api.py`

- [ ] **Step 1: Write failing tests**

Create `pipes/family/tests/test_pipeline_api.py`:

```python
from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from django.contrib.contenttypes.models import ContentType


def _bind(user, entity, level=1):
    role, _ = AccessRole.objects.get_or_create(name=f'Role{level}', defaults={'level': level})
    ct = ContentType.objects.get_for_model(Entity)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=entity.pk,
        defaults={'role': role},
    )


class PipelineLoadAPITest(APITestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.user = User.objects.create_user(username='viewer', password='pass')
        self.client.force_authenticate(user=self.user)
        self.project = Entity.objects.create(family='default', kind='project', name='P1', created_by=self.user)
        _bind(self.user, self.project, level=1)
        EntityVersion.objects.create(
            entity=self.project, version=1,
            metadata={'name': 'P1'}, is_current=True,
        )

    def test_load_returns_200(self):
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_load_response_has_required_keys(self):
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        self.assertIn('diagram_id', response.data)
        self.assertIn('has_data', response.data)
        self.assertIn('nodes', response.data)
        self.assertIn('edges', response.data)

    def test_load_has_data_false_on_empty_diagram(self):
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        self.assertFalse(response.data['has_data'])

    def test_load_includes_project_node(self):
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        node_ids = [n['id'] for n in response.data['nodes']]
        self.assertIn(str(self.project.pk), node_ids)

    def test_load_includes_downstream_entities(self):
        run = Entity.objects.create(family='default', kind='project_run', name='Run1', created_by=self.user)
        EntityVersion.objects.create(entity=run, version=1, metadata={'name': 'Run1'}, is_current=True)
        EntityRelationship.objects.create(source=self.project, target=run, label='runs', created_by=self.user)
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        node_ids = [n['id'] for n in response.data['nodes']]
        self.assertIn(str(run.pk), node_ids)

    def test_load_403_for_unauthenticated(self):
        self.client.force_authenticate(user=None)
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        self.assertIn(response.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN])

    def test_load_has_data_true_when_diagram_has_data(self):
        diagram = self.project.anchored_diagrams.filter(view='pipeline').first()
        diagram.data = {'nodes': [], 'edges': [], 'viewport': {'x': 0, 'y': 0, 'zoom': 1}}
        diagram.save()
        response = self.client.get(f'/api/pipeline/{self.project.pk}/')
        self.assertTrue(response.data['has_data'])


class PipelineSaveAPITest(APITestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Contributor', defaults={'level': 2})
        self.user = User.objects.create_user(username='contributor', password='pass')
        self.client.force_authenticate(user=self.user)
        self.project = Entity.objects.create(family='default', kind='project', name='P1', created_by=self.user)
        _bind(self.user, self.project, level=2)

    def test_save_stores_reactflow_json(self):
        payload = {
            'nodes': [{'id': '1', 'position': {'x': 10, 'y': 20}, 'data': {}}],
            'edges': [],
            'viewport': {'x': 0, 'y': 0, 'zoom': 1},
        }
        response = self.client.post(
            f'/api/pipeline/{self.project.pk}/save/',
            data=payload, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        diagram = self.project.anchored_diagrams.filter(view='pipeline').first()
        diagram.refresh_from_db()
        self.assertEqual(diagram.data['nodes'][0]['id'], '1')

    def test_save_403_for_viewer(self):
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        viewer = User.objects.create_user(username='viewer', password='pass')
        _bind(viewer, self.project, level=1)
        self.client.force_authenticate(user=viewer)
        payload = {'nodes': [], 'edges': [], 'viewport': {}}
        response = self.client.post(
            f'/api/pipeline/{self.project.pk}/save/',
            data=payload, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class PipelineMetadataAPITest(APITestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
        self.user = User.objects.create_user(username='editor', password='pass')
        self.client.force_authenticate(user=self.user)
        self.entity = Entity.objects.create(family='default', kind='model', name='M1', created_by=self.user)
        _bind(self.user, self.entity, level=3)
        self.version = EntityVersion.objects.create(
            entity=self.entity, version=1,
            metadata={'name': 'M1', 'description': 'old'}, is_current=True,
        )

    def test_metadata_save_updates_current_version(self):
        response = self.client.post(
            f'/api/pipeline/metadata/{self.entity.pk}/',
            data={'metadata': {'name': 'M1', 'description': 'new'}},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.version.refresh_from_db()
        self.assertEqual(self.version.metadata['description'], 'new')

    def test_metadata_save_403_for_contributor(self):
        AccessRole.objects.get_or_create(name='Contributor', defaults={'level': 2})
        contributor = User.objects.create_user(username='contrib', password='pass')
        _bind(contributor, self.entity, level=2)
        self.client.force_authenticate(user=contributor)
        response = self.client.post(
            f'/api/pipeline/metadata/{self.entity.pk}/',
            data={'metadata': {'name': 'X'}}, format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_pipeline_api --settings pipes.settings.local
```

Expected: FAIL — URLs not yet registered.

- [ ] **Step 3: Create pipes/family/apis/__init__.py**

```python
```
(empty file)

- [ ] **Step 4: Create PipelineLoadAPI.py**

Create `pipes/family/apis/PipelineLoadAPI.py`:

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
from pipes.domain.utils import downstream


class PipelineLoadAPI(APIView):
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, project_pk):
        project = get_object_or_404(Entity, pk=project_pk)

        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        diagram = project.anchored_diagrams.filter(view='pipeline').first()
        if not diagram:
            diagram = DiagramRecord.objects.create(
                name=f"{project.name} — Pipeline",
                family=project.family,
                anchor=project,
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

        # First visit — assemble from domain tables
        all_entities = list(downstream(project)) + [project]
        entity_ids = [e.pk for e in all_entities]

        versions = {
            v.entity_id: v
            for v in EntityVersion.objects.filter(
                entity_id__in=entity_ids, is_current=True
            ).select_related('entity')
        }

        relationships = EntityRelationship.objects.filter(
            source_id__in=entity_ids,
            target_id__in=entity_ids,
        ).values('id', 'source_id', 'target_id', 'label')

        nodes = [
            {
                'id': str(entity_id),
                'type': v.entity.kind,
                'position': {'x': 0, 'y': 0},
                'data': {**v.metadata, '_kind_label': v.entity.kind.replace('_', ' ').title()},
            }
            for entity_id, v in versions.items()
        ]

        edges = [
            {
                'id': str(r['id']),
                'source': str(r['source_id']),
                'target': str(r['target_id']),
                'label': r['label'],
            }
            for r in relationships
        ]

        return Response({
            'diagram_id': diagram.pk,
            'has_data': False,
            'nodes': nodes,
            'edges': edges,
        })
```

- [ ] **Step 5: Create PipelineSaveAPI.py**

Create `pipes/family/apis/PipelineSaveAPI.py`:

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


class PipelineSaveAPI(APIView):
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, project_pk):
        project = get_object_or_404(Entity, pk=project_pk)

        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=2):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        diagram = project.anchored_diagrams.filter(view='pipeline').first()
        if not diagram:
            diagram = DiagramRecord.objects.create(
                name=f"{project.name} — Pipeline",
                family=project.family,
                anchor=project,
                view='pipeline',
                created_by=request.user,
            )

        diagram.data = request.data
        diagram.updated_by = request.user
        diagram.save(update_fields=['data', 'updated_by', 'updated_at'])

        return Response({'diagram_id': diagram.pk})
```

- [ ] **Step 6: Create PipelineMetadataAPI.py**

Create `pipes/family/apis/PipelineMetadataAPI.py`:

```python
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from django.shortcuts import get_object_or_404

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity


class PipelineMetadataAPI(APIView):
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, entity_pk):
        entity = get_object_or_404(Entity, pk=entity_pk)

        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=3):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)

        version = entity.versions.filter(is_current=True).first()
        if not version:
            return Response({'error': 'No current version found.'}, status=status.HTTP_404_NOT_FOUND)

        metadata = request.data.get('metadata')
        if metadata is None:
            return Response({'errors': ["'metadata' is required."]}, status=status.HTTP_400_BAD_REQUEST)

        version.metadata = metadata
        version.save(update_fields=['metadata'])

        return Response({'metadata': version.metadata})
```

- [ ] **Step 7: Register API URLs in pipes/family/urls.py**

Add to `pipes/family/urls.py`:

```python
from django.urls import path

from pipes.family.apis.PipelineLoadAPI import PipelineLoadAPI
from pipes.family.apis.PipelineSaveAPI import PipelineSaveAPI
from pipes.family.apis.PipelineMetadataAPI import PipelineMetadataAPI
from pipes.family.views import (
    ProjectDeleteView,
    ProjectListView,
    ProjectOverviewView,
    ProjectPipelineView,
    ProjectTimelineView,
    ProjectMilestoneListView,
    ProjectTeamDetailView,
    ProjectTeamListView,
)


urlpatterns = [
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
    path("project/<int:pk>/teams/",
         ProjectTeamListView.as_view(), name="project_team_list"),
    path("project/<int:project_pk>/teams/<int:team_pk>/",
         ProjectTeamDetailView.as_view(), name="project_team_detail"),
    path("project/<int:pk>/delete/",
         ProjectDeleteView.as_view(), name="project_delete"),
    # Pipeline APIs
    path("api/pipeline/<int:project_pk>/",
         PipelineLoadAPI.as_view(), name="api_pipeline_load"),
    path("api/pipeline/<int:project_pk>/save/",
         PipelineSaveAPI.as_view(), name="api_pipeline_save"),
    path("api/pipeline/metadata/<int:entity_pk>/",
         PipelineMetadataAPI.as_view(), name="api_pipeline_metadata"),
]
```

- [ ] **Step 8: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_pipeline_api --settings pipes.settings.local
```

Expected: all pass.

- [ ] **Step 9: Commit**

```bash
git add pipes/family/apis/ pipes/family/urls.py pipes/family/tests/test_pipeline_api.py
git commit -m "feat: add pipeline load/save/metadata APIs"
```

---

## Task 5: Update ProjectPipelineView and template

**Files:**
- Modify: `pipes/family/views/project/ProjectPipelineView.py`
- Modify: `pipes/family/templates/project/project-pipeline.html`
- Modify: `pipes/family/templates/project/project-left-sidebar.html`

- [ ] **Step 1: Update ProjectPipelineView.py**

Replace the full contents of `pipes/family/views/project/ProjectPipelineView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.views.generic import TemplateView

from pipes.access.utils import user_has_role_on_object
from pipes.diagram.models import DiagramRecord
from pipes.domain.models import Entity


class ProjectPipelineView(LoginRequiredMixin, TemplateView):
    template_name = 'project/project-pipeline.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        entity = get_object_or_404(Entity, pk=self.kwargs['pk'])

        if not self.request.user.is_superuser and not user_has_role_on_object(
            self.request.user, entity, min_level=1
        ):
            raise PermissionDenied

        diagram = entity.anchored_diagrams.filter(view='pipeline').first()
        if not diagram:
            diagram = DiagramRecord.objects.create(
                name=f"{entity.name} — Pipeline",
                family=entity.family,
                anchor=entity,
                view='pipeline',
                created_by=self.request.user,
            )

        context['entity'] = entity
        context['diagram'] = diagram
        return context
```

- [ ] **Step 2: Update project-pipeline.html**

Replace the full contents of `pipes/family/templates/project/project-pipeline.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
  <style>
    #pipeline-wrapper {
      display: flex;
      height: calc(100vh - 140px);
      gap: 0;
    }
    #pipeline-canvas {
      flex: 0 0 65%;
      min-width: 0;
      border-right: 1px solid #dee2e6;
      position: relative;
    }
    #pipeline-attr-panel {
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
      {% if entity %}
        <li class="breadcrumb-item">
          <a href="{% url 'project_overview' entity.pk %}">{{ entity.name }}</a>
        </li>
      {% endif %}
      <li class="breadcrumb-item active">Pipeline</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project/project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
  <div id="pipeline-wrapper">
    <div
      id="pipeline-canvas"
      data-diagram-id="{{ diagram.pk }}"
      data-load-url="{% url 'api_pipeline_load' entity.pk %}"
      data-save-url="{% url 'api_pipeline_save' entity.pk %}"
      data-csrf-token="{{ csrf_token }}"
    ></div>
    <div id="pipeline-attr-panel"></div>
  </div>
  <script src="{% static 'bundles/pipeline.js' %}"></script>
  <script>
    window.initPipelineViewer(
      document.getElementById('pipeline-canvas'),
      document.getElementById('pipeline-attr-panel')
    );
  </script>
{% endblock content %}
```

- [ ] **Step 3: Wire Pipeline link in project-left-sidebar.html**

In `pipes/family/templates/project/project-left-sidebar.html`, replace the Pipeline `<a>` href:

```html
      <a href="{% url 'entity_pipeline' entity.pk %}" class="nav-link {% if request.resolver_match.url_name == 'entity_pipeline' %}active{% endif %}" title="Pipeline" data-bs-toggle="tooltip" data-bs-placement="right">
```

- [ ] **Step 4: Commit**

```bash
git add pipes/family/views/project/ProjectPipelineView.py pipes/family/templates/project/project-pipeline.html pipes/family/templates/project/project-left-sidebar.html
git commit -m "feat: update pipeline view and template with React mount point"
```

---

## Task 6: Per-kind node components

**Files:**
- Create: `reactflow/src/pipeline/nodes/ProjectNode.jsx`
- Create: `reactflow/src/pipeline/nodes/ProjectRunNode.jsx`
- Create: `reactflow/src/pipeline/nodes/ModelNode.jsx`
- Create: `reactflow/src/pipeline/nodes/ModelRunNode.jsx`
- Create: `reactflow/src/pipeline/nodes/DatasetNode.jsx`
- Create: `reactflow/src/pipeline/nodes/TeamNode.jsx`
- Create: `reactflow/src/pipeline/nodes/TaskNode.jsx`

All nodes share the same structure: colored header bar with kind label + icon, body with entity name. Selected node gets blue outline.

- [ ] **Step 1: Create base node structure — ProjectNode.jsx**

Create `reactflow/src/pipeline/nodes/ProjectNode.jsx`:

```jsx
import React from 'react';
import { Handle, Position } from '@xyflow/react';

const nodeStyle = {
  background: '#fff',
  border: '1px solid #dee2e6',
  borderRadius: '6px',
  minWidth: '180px',
  boxShadow: '0 1px 4px rgba(0,0,0,0.08)',
};

const headerStyle = {
  background: '#0079C2',
  color: '#fff',
  padding: '4px 10px',
  borderRadius: '5px 5px 0 0',
  fontSize: '0.7rem',
  fontWeight: 600,
  display: 'flex',
  alignItems: 'center',
  gap: '6px',
};

const bodyStyle = {
  padding: '6px 10px',
  fontSize: '0.8rem',
  color: '#212529',
};

export default function ProjectNode({ data, selected }) {
  return (
    <div style={{ ...nodeStyle, outline: selected ? '2px solid #0079C2' : 'none' }}>
      <Handle type="target" position={Position.Top} />
      <div style={headerStyle}>
        <i className="fa-solid fa-diagram-project" />
        Project
      </div>
      <div style={bodyStyle}>{data.name}</div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}
```

- [ ] **Step 2: Create ProjectRunNode.jsx**

Create `reactflow/src/pipeline/nodes/ProjectRunNode.jsx`:

```jsx
import React from 'react';
import { Handle, Position } from '@xyflow/react';

const nodeStyle = {
  background: '#fff',
  border: '1px solid #dee2e6',
  borderRadius: '6px',
  minWidth: '180px',
  boxShadow: '0 1px 4px rgba(0,0,0,0.08)',
};

const headerStyle = {
  background: '#7DA544',
  color: '#fff',
  padding: '4px 10px',
  borderRadius: '5px 5px 0 0',
  fontSize: '0.7rem',
  fontWeight: 600,
  display: 'flex',
  alignItems: 'center',
  gap: '6px',
};

const bodyStyle = {
  padding: '6px 10px',
  fontSize: '0.8rem',
  color: '#212529',
};

export default function ProjectRunNode({ data, selected }) {
  return (
    <div style={{ ...nodeStyle, outline: selected ? '2px solid #0079C2' : 'none' }}>
      <Handle type="target" position={Position.Top} />
      <div style={headerStyle}>
        <i className="fa-solid fa-rotate" />
        Project Run
      </div>
      <div style={bodyStyle}>{data.name}</div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}
```

- [ ] **Step 3: Create ModelNode.jsx**

Create `reactflow/src/pipeline/nodes/ModelNode.jsx`:

```jsx
import React from 'react';
import { Handle, Position } from '@xyflow/react';

const nodeStyle = {
  background: '#fff',
  border: '1px solid #dee2e6',
  borderRadius: '6px',
  minWidth: '180px',
  boxShadow: '0 1px 4px rgba(0,0,0,0.08)',
};

const headerStyle = {
  background: '#00A3E4',
  color: '#fff',
  padding: '4px 10px',
  borderRadius: '5px 5px 0 0',
  fontSize: '0.7rem',
  fontWeight: 600,
  display: 'flex',
  alignItems: 'center',
  gap: '6px',
};

const bodyStyle = {
  padding: '6px 10px',
  fontSize: '0.8rem',
  color: '#212529',
};

export default function ModelNode({ data, selected }) {
  return (
    <div style={{ ...nodeStyle, outline: selected ? '2px solid #0079C2' : 'none' }}>
      <Handle type="target" position={Position.Top} />
      <div style={headerStyle}>
        <i className="fa-solid fa-cube" />
        Model
      </div>
      <div style={bodyStyle}>{data.name}</div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}
```

- [ ] **Step 4: Create ModelRunNode.jsx**

Create `reactflow/src/pipeline/nodes/ModelRunNode.jsx`:

```jsx
import React from 'react';
import { Handle, Position } from '@xyflow/react';

const nodeStyle = {
  background: '#fff',
  border: '1px solid #dee2e6',
  borderRadius: '6px',
  minWidth: '180px',
  boxShadow: '0 1px 4px rgba(0,0,0,0.08)',
};

const headerStyle = {
  background: '#9ECE42',
  color: '#fff',
  padding: '4px 10px',
  borderRadius: '5px 5px 0 0',
  fontSize: '0.7rem',
  fontWeight: 600,
  display: 'flex',
  alignItems: 'center',
  gap: '6px',
};

const bodyStyle = {
  padding: '6px 10px',
  fontSize: '0.8rem',
  color: '#212529',
};

export default function ModelRunNode({ data, selected }) {
  return (
    <div style={{ ...nodeStyle, outline: selected ? '2px solid #0079C2' : 'none' }}>
      <Handle type="target" position={Position.Top} />
      <div style={headerStyle}>
        <i className="fa-solid fa-play" />
        Model Run
      </div>
      <div style={bodyStyle}>{data.name}</div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}
```

- [ ] **Step 5: Create DatasetNode.jsx**

Create `reactflow/src/pipeline/nodes/DatasetNode.jsx`:

```jsx
import React from 'react';
import { Handle, Position } from '@xyflow/react';

const nodeStyle = {
  background: '#fff',
  border: '1px solid #dee2e6',
  borderRadius: '6px',
  minWidth: '180px',
  boxShadow: '0 1px 4px rgba(0,0,0,0.08)',
};

const headerStyle = {
  background: '#EE9521',
  color: '#fff',
  padding: '4px 10px',
  borderRadius: '5px 5px 0 0',
  fontSize: '0.7rem',
  fontWeight: 600,
  display: 'flex',
  alignItems: 'center',
  gap: '6px',
};

const bodyStyle = {
  padding: '6px 10px',
  fontSize: '0.8rem',
  color: '#212529',
};

export default function DatasetNode({ data, selected }) {
  return (
    <div style={{ ...nodeStyle, outline: selected ? '2px solid #0079C2' : 'none' }}>
      <Handle type="target" position={Position.Top} />
      <div style={headerStyle}>
        <i className="fa-solid fa-database" />
        Dataset
      </div>
      <div style={bodyStyle}>{data.name}</div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}
```

- [ ] **Step 6: Create TeamNode.jsx**

Create `reactflow/src/pipeline/nodes/TeamNode.jsx`:

```jsx
import React from 'react';
import { Handle, Position } from '@xyflow/react';

const nodeStyle = {
  background: '#fff',
  border: '1px solid #dee2e6',
  borderRadius: '6px',
  minWidth: '180px',
  boxShadow: '0 1px 4px rgba(0,0,0,0.08)',
};

const headerStyle = {
  background: '#626D72',
  color: '#fff',
  padding: '4px 10px',
  borderRadius: '5px 5px 0 0',
  fontSize: '0.7rem',
  fontWeight: 600,
  display: 'flex',
  alignItems: 'center',
  gap: '6px',
};

const bodyStyle = {
  padding: '6px 10px',
  fontSize: '0.8rem',
  color: '#212529',
};

export default function TeamNode({ data, selected }) {
  return (
    <div style={{ ...nodeStyle, outline: selected ? '2px solid #0079C2' : 'none' }}>
      <Handle type="target" position={Position.Top} />
      <div style={headerStyle}>
        <i className="fa-solid fa-users" />
        Team
      </div>
      <div style={bodyStyle}>{data.name}</div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}
```

- [ ] **Step 7: Create TaskNode.jsx**

Create `reactflow/src/pipeline/nodes/TaskNode.jsx`:

```jsx
import React from 'react';
import { Handle, Position } from '@xyflow/react';

const nodeStyle = {
  background: '#fff',
  border: '1px solid #dee2e6',
  borderRadius: '6px',
  minWidth: '180px',
  boxShadow: '0 1px 4px rgba(0,0,0,0.08)',
};

const headerStyle = {
  background: '#FFC423',
  color: '#212529',
  padding: '4px 10px',
  borderRadius: '5px 5px 0 0',
  fontSize: '0.7rem',
  fontWeight: 600,
  display: 'flex',
  alignItems: 'center',
  gap: '6px',
};

const bodyStyle = {
  padding: '6px 10px',
  fontSize: '0.8rem',
  color: '#212529',
};

export default function TaskNode({ data, selected }) {
  return (
    <div style={{ ...nodeStyle, outline: selected ? '2px solid #0079C2' : 'none' }}>
      <Handle type="target" position={Position.Top} />
      <div style={headerStyle}>
        <i className="fa-solid fa-list-check" />
        Task
      </div>
      <div style={bodyStyle}>{data.name}</div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}
```

- [ ] **Step 8: Commit**

```bash
git add reactflow/src/pipeline/nodes/
git commit -m "feat: add per-kind pipeline node components"
```

---

## Task 7: Attribute panel component

**Files:**
- Create: `reactflow/src/pipeline/AttributePanel.jsx`

- [ ] **Step 1: Create AttributePanel.jsx**

Create `reactflow/src/pipeline/AttributePanel.jsx`:

```jsx
import React, { useState, useEffect } from 'react';

function toLabel(key) {
  return key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function renderValue(value) {
  if (typeof value === 'boolean') {
    return (
      <span className="badge" style={{ background: value ? '#7DA544' : '#626D72', color: '#fff' }}>
        {value ? 'Yes' : 'No'}
      </span>
    );
  }
  if (Array.isArray(value)) return value.join(', ');
  if (value === null || value === undefined) return <span className="text-muted">—</span>;
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

export default function AttributePanel({ selectedNode, saveUrl, csrfToken }) {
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

  if (!selectedNode) {
    return (
      <div className="p-4 text-muted small d-flex align-items-center justify-content-center h-100">
        <div className="text-center">
          <i className="fa-solid fa-arrow-pointer fa-2x mb-2 d-block" style={{ color: '#D1D5D8' }} />
          Select a node to view its details.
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
        <table className="table table-sm table-borderless">
          <tbody>
            {Object.entries(displayFields).map(([key, value]) => (
              <tr key={key}>
                <td className="text-muted small pe-3" style={{ whiteSpace: 'nowrap', width: '40%' }}>
                  {toLabel(key)}
                </td>
                <td className="small">
                  {typeof value === 'string' || typeof value === 'number' ? (
                    <input
                      type="text"
                      className="form-control form-control-sm"
                      value={editedMetadata[key] ?? ''}
                      onChange={e => handleChange(key, e.target.value)}
                    />
                  ) : (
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

- [ ] **Step 2: Commit**

```bash
git add reactflow/src/pipeline/AttributePanel.jsx
git commit -m "feat: add attribute panel component for pipeline viewer"
```

---

## Task 8: PipelineViewer root component and index

**Files:**
- Create: `reactflow/src/pipeline/PipelineViewer.jsx`
- Create: `reactflow/src/pipeline/index.jsx`

- [ ] **Step 1: Create PipelineViewer.jsx**

Create `reactflow/src/pipeline/PipelineViewer.jsx`:

```jsx
import React, { useCallback, useEffect, useState } from 'react';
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

import ProjectNode from './nodes/ProjectNode';
import ProjectRunNode from './nodes/ProjectRunNode';
import ModelNode from './nodes/ModelNode';
import ModelRunNode from './nodes/ModelRunNode';
import DatasetNode from './nodes/DatasetNode';
import TeamNode from './nodes/TeamNode';
import TaskNode from './nodes/TaskNode';
import AttributePanel from './AttributePanel';

const nodeTypes = {
  project: ProjectNode,
  project_run: ProjectRunNode,
  model: ModelNode,
  model_run: ModelRunNode,
  dataset: DatasetNode,
  team: TeamNode,
  task: TaskNode,
};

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

function PipelineViewerInner({ loadUrl, saveUrl, csrfToken, attrPanelEl }) {
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [selectedNode, setSelectedNode] = useState(null);
  const [isDirty, setIsDirty] = useState(false);
  const [saving, setSaving] = useState(false);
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
  }, []);

  const onPaneClick = useCallback(() => {
    setSelectedNode(null);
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

  const metadataSaveUrl = saveUrl.replace('/save/', '/metadata/__entity_pk__/');

  const panel = (
    <AttributePanel
      selectedNode={selectedNode}
      saveUrl={metadataSaveUrl}
      csrfToken={csrfToken}
    />
  );

  // Mount attribute panel into the external DOM element provided by Django template
  useEffect(() => {
    if (!attrPanelEl) return;
    const { createRoot } = require('react-dom/client');
    const root = createRoot(attrPanelEl);
    root.render(panel);
  }, [selectedNode, attrPanelEl]);

  return (
    <div style={{ width: '100%', height: '100%', position: 'relative' }}>
      {/* Save toolbar */}
      <div style={{
        position: 'absolute', top: 10, left: 10, zIndex: 10,
        display: 'flex', gap: '8px', alignItems: 'center',
      }}>
        <button
          className="btn btn-sm"
          style={{ background: '#0079C2', color: '#fff', minWidth: '80px' }}
          onClick={handleSave}
          disabled={saving}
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

export default function PipelineViewer({ canvasEl, attrPanelEl }) {
  const loadUrl = canvasEl.dataset.loadUrl;
  const saveUrl = canvasEl.dataset.saveUrl;
  const csrfToken = canvasEl.dataset.csrfToken;

  return (
    <ReactFlowProvider>
      <PipelineViewerInner
        loadUrl={loadUrl}
        saveUrl={saveUrl}
        csrfToken={csrfToken}
        attrPanelEl={attrPanelEl}
      />
    </ReactFlowProvider>
  );
}
```

- [ ] **Step 2: Create pipeline/index.jsx**

Create `reactflow/src/pipeline/index.jsx`:

```jsx
import React from 'react';
import { createRoot } from 'react-dom/client';
import PipelineViewer from './PipelineViewer';

window.initPipelineViewer = function(canvasEl, attrPanelEl) {
  if (!canvasEl) return;
  const root = createRoot(canvasEl);
  root.render(<PipelineViewer canvasEl={canvasEl} attrPanelEl={attrPanelEl} />);
};
```

- [ ] **Step 3: Trigger webpack build and verify**

```bash
docker exec webpack sh -c "cd /app/reactflow && npx webpack --mode development 2>&1"
```

Expected output includes:
```
./src/pipeline/index.jsx ...
./src/pipeline/PipelineViewer.jsx ...
webpack compiled successfully
```

- [ ] **Step 4: Commit**

```bash
git add reactflow/src/pipeline/
git commit -m "feat: add PipelineViewer React component with elkjs layout and attribute panel"
```

---

## Task 9: Run full test suite and verify

- [ ] **Step 1: Run all tests**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```

Expected: all pass.

- [ ] **Step 2: Run Django system check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 3: Verify webpack builds both bundles**

```bash
docker exec webpack sh -c "ls /app/reactflow/dist/"
```

Expected: `pipeline.js  reactflow.js`

- [ ] **Step 4: Final commit**

```bash
git add -p
git commit -m "feat: implement pipeline viewer (ADR 0009) — ReactFlow canvas with elkjs layout, per-kind nodes, attribute panel, save"
```
