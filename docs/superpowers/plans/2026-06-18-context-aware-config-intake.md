# Context-Aware Config Intake Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a user clicks "+ From Config" on the Project Run listing page, they land on a config create page that knows the parent project entity and the target kind (`project_run`), validates runs against the parent project's dates, and creates `project_run` + `model` entities linked to the existing project on submit.

**Architecture:** Context is passed via `?anchor=<entity_pk>&kind=project_run` GET params to `ConfigRecordCreateView`, which stores them on the new `ConfigRecord` (`anchor` FK + `view` field). `ConfigRecordUpdateView` reads them from the record and passes them to `DefaultValidator` via a new `context` param. `DefaultValidator` gains a `kind='project_run'` dispatch path. Both config templates show a context banner.

**Tech Stack:** Django class-based views, Django ORM, existing `DefaultValidator` / `ProjectRunValidator` / `ModelValidator`, Bootstrap 5 templates.

## Global Constraints

- Run tests with: `docker compose exec app python manage.py test <test-path> --settings pipes.settings.local`
- Do not use `.venv` or pyenv — tests run in Docker
- `ConfigRecord.anchor` = FK to `Entity`; `ConfigRecord.view` = CharField(null=True) — both already exist on the model
- Context banner uses `kind_labels` and `kind_labels_singular` from the context processor (already in every template)
- Only `kind='project_run'` is implemented in this plan — all other kinds deferred
- Invalid or missing `anchor`/`kind` params silently fall back to generic (no-context) mode — no error raised to the user
- `unique_together = [('anchor', 'view')]` on `ConfigRecord` — `view=None` allows unlimited generic configs per anchor; `view='project_run'` would be unique per anchor (one project-run config per project). Since we want to allow multiple, set `view=None` for appending configs and store kind separately — see Task 1

---

### Task 1: DefaultValidator gains `context` param and `project_run` dispatch

**Files:**
- Modify: `pipes/family/contrib/default/validators/DefaultValidator.py`
- Test: `pipes/family/tests/test_default_validator.py`

**Interfaces:**
- Produces: `DefaultValidator(data, kind, context=None)` — `context` is optional dict with key `'project'` containing project metadata dict (with `scheduled_start`, `scheduled_end` keys)
- Produces: when `kind='project_run'`, validates `data['project_runs']` without requiring `data['project']`; uses `context['project']` for date containment

- [ ] **Step 1: Read existing DefaultValidator tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator --settings pipes.settings.local
```

Note the test count before changes.

- [ ] **Step 2: Write failing tests for project_run dispatch**

Add to `pipes/family/tests/test_default_validator.py`:

```python
class DefaultValidatorProjectRunKindTest(TestCase):

    def _project_meta(self):
        return {
            'name': 'test_project',
            'title': 'Test Project',
            'scheduled_start': '2025-01-01',
            'scheduled_end': '2025-12-31',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'},
        }

    def _run_data(self):
        return {
            'project_runs': [
                {
                    'name': 'run1',
                    'description': 'Test run',
                    'scheduled_start': '2025-03-01',
                    'scheduled_end': '2025-06-30',
                }
            ]
        }

    def test_project_run_kind_validates_without_project_section(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = self._run_data()
        v = DefaultValidator(data, kind='project_run', context={'project': self._project_meta()})
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertEqual(len(v.validated_data['project_runs']), 1)

    def test_project_run_kind_rejects_run_outside_project_dates(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = {
            'project_runs': [
                {
                    'name': 'run_late',
                    'description': 'Run outside project window',
                    'scheduled_start': '2026-01-01',
                    'scheduled_end': '2026-06-30',
                }
            ]
        }
        v = DefaultValidator(data, kind='project_run', context={'project': self._project_meta()})
        result = v.validate()
        self.assertFalse(result)
        self.assertTrue(any('date range' in e for e in v.errors))

    def test_project_run_kind_fails_without_context(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = self._run_data()
        v = DefaultValidator(data, kind='project_run')
        result = v.validate()
        self.assertFalse(result)
        self.assertTrue(any('context' in e.lower() or 'project' in e.lower() for e in v.errors))

    def test_unsupported_kind_still_rejected(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        v = DefaultValidator({}, kind='model')
        result = v.validate()
        self.assertFalse(result)
```

- [ ] **Step 3: Run to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.DefaultValidatorProjectRunKindTest --settings pipes.settings.local
```

Expected: failures (no `context` param yet).

- [ ] **Step 4: Update DefaultValidator**

Replace `pipes/family/contrib/default/validators/DefaultValidator.py`:

```python
from datetime import datetime
from typing import Any, Dict, List, Optional

from pipes.family.contrib.default.validators.ProjectValidator import ProjectValidator
from pipes.family.contrib.default.validators.ProjectRunValidator import ProjectRunValidator
from pipes.family.contrib.default.validators.ModelValidator import ModelValidator
from pipes.family.contrib.default.validators.TeamValidator import TeamValidator


class DefaultValidator:

    def __init__(self, data: Dict[str, Any], kind: str, context: Optional[Dict[str, Any]] = None):
        self.data = data
        self.kind = kind
        self.context = context or {}
        self.errors: List[str] = []
        self.operation_mode: str = 'update' if data.get('project_id') else 'create'
        self.validated_data: Dict[str, Any] = {
            'project':      None,
            'project_runs': [],
            'models':       [],
            'teams':        [],
        }
        self._run_models: Dict[str, list] = {}

    def validate(self) -> bool:
        self.errors.clear()

        if self.kind == 'project':
            return self._validate_project_kind()
        elif self.kind == 'project_run':
            return self._validate_project_run_kind()
        else:
            self.errors.append(f"Unsupported kind '{self.kind}' for default family.")
            return False

    def _validate_project_kind(self) -> bool:
        if not self._validate_project():
            return False
        if not self._validate_project_runs():
            return False
        if not self._validate_teams():
            return False
        if not self._validate_run_dates_within_project():
            return False
        if not self._validate_model_dates_within_run():
            return False
        return True

    def _validate_project_run_kind(self) -> bool:
        project_meta = self.context.get('project')
        if not project_meta:
            self.errors.append("Project context is required for kind='project_run' validation.")
            return False
        if not self._validate_project_runs():
            return False
        if not self._validate_model_dates_within_run():
            return False
        if not self._validate_run_dates_within_project_meta(project_meta):
            return False
        return True

    def _validate_run_dates_within_project_meta(self, project_meta: dict) -> bool:
        start_raw = project_meta.get('scheduled_start')
        end_raw = project_meta.get('scheduled_end')
        if not start_raw or not end_raw:
            return True
        if isinstance(start_raw, str):
            project_start = datetime.fromisoformat(start_raw)
        else:
            project_start = start_raw
        if isinstance(end_raw, str):
            project_end = datetime.fromisoformat(end_raw)
        else:
            project_end = end_raw
        for run in self.validated_data['project_runs']:
            if run.scheduled_start < project_start or run.scheduled_end > project_end:
                self.errors.append(
                    f"Project run '{run.name}': date range "
                    f"({run.scheduled_start.date()} – {run.scheduled_end.date()}) "
                    f"must be within project date range "
                    f"({project_start.date()} – {project_end.date()})."
                )
                return False
        return True

    def _validate_project(self) -> bool:
        project_data = self.data.get('project')
        if not project_data:
            self.errors.append("'project' section is required.")
            return False
        v = ProjectValidator(project_data)
        if not v.validate():
            self.errors.extend(v.errors)
            return False
        self.validated_data['project'] = v.instance
        return True

    def _validate_project_runs(self) -> bool:
        runs_data = self.data.get('project_runs', [])
        project_context = self.validated_data.get('project') or self.context.get('project')
        for run_data in runs_data:
            run_data = dict(run_data)
            models_data = run_data.pop('models', [])
            topology_data = run_data.pop('topology', [])
            run_data['topology'] = topology_data
            v = ProjectRunValidator(run_data, context={'project': project_context})
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['project_runs'].append(v.instance)
            self._run_models[v.instance.name] = []
            for model_data in models_data:
                mv = ModelValidator(
                    model_data,
                    context={
                        'project': project_context,
                        'project_run': v.instance,
                    },
                )
                if not mv.validate():
                    self.errors.extend(mv.errors)
                    return False
                self.validated_data['models'].append(mv.instance)
                self._run_models[v.instance.name].append(mv.instance)
        return True

    def _validate_teams(self) -> bool:
        teams_data = self.data.get('teams', [])
        for team_data in teams_data:
            v = TeamValidator(team_data)
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['teams'].append(v.instance)
        return True

    def _validate_run_dates_within_project(self) -> bool:
        project = self.validated_data['project']
        for run in self.validated_data['project_runs']:
            if run.scheduled_start < project.scheduled_start or run.scheduled_end > project.scheduled_end:
                self.errors.append(
                    f"Project run '{run.name}': date range "
                    f"({run.scheduled_start.date()} – {run.scheduled_end.date()}) "
                    f"must be within project date range "
                    f"({project.scheduled_start.date()} – {project.scheduled_end.date()})."
                )
                return False
        return True

    def _validate_model_dates_within_run(self) -> bool:
        for run in self.validated_data['project_runs']:
            for model in self._run_models.get(run.name, []):
                if model.scheduled_start < run.scheduled_start or model.scheduled_end > run.scheduled_end:
                    self.errors.append(
                        f"Model '{model.name}': date range "
                        f"({model.scheduled_start.date()} – {model.scheduled_end.date()}) "
                        f"must be within project run '{run.name}' date range "
                        f"({run.scheduled_start.date()} – {run.scheduled_end.date()})."
                    )
                    return False
        return True
```

- [ ] **Step 5: Run tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator --settings pipes.settings.local
```

Expected: all tests pass (existing + new 4).

- [ ] **Step 6: Commit**

```bash
git add pipes/family/contrib/default/validators/DefaultValidator.py pipes/family/tests/test_default_validator.py
git commit -m "feat: DefaultValidator gains context param and project_run kind dispatch"
```

---

### Task 2: ConfigRecordCreateView reads anchor/kind params and stores on record

**Files:**
- Modify: `pipes/config/views/ConfigRecordCreateView.py`
- Test: `pipes/config/tests/test_config_record_create_view.py`

**Interfaces:**
- Consumes: `Entity` model, `FamilyKind` model, `user_has_role_on_object` from `pipes.access.utils`
- Produces: on GET with valid params, `ctx['anchor_entity']` = Entity instance, `ctx['intake_kind']` = str; on POST, `ConfigRecord.anchor` = Entity, `ConfigRecord.view` = kind string (`'project_run'`)

Note on `ConfigRecord.view` field: the spec says store kind in `view`. However `unique_together = [('anchor', 'view')]` means only one `project_run` config per project anchor. To allow multiple appending configs, we store `kind` in a hidden form field and pass it to the update view as a query param instead, keeping `ConfigRecord.view = None` for append configs. The update view reads `kind` from `record.anchor` + the stored `intake_kind` context variable. Actually — re-reading the spec: `view=None` is allowed for multiple appending configs. So we store `kind` in the hidden POST field, pass it to the update view via query param `?kind=project_run`, and the update view reads it from there (not from `record.view`). This avoids the uniqueness collision while preserving the context.

- [ ] **Step 1: Write failing tests**

Add to `pipes/config/tests/test_config_record_create_view.py`:

```python
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family, FamilyKind


class ConfigRecordCreateViewContextTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='ctx_user', password='pass')
        self.client.force_login(self.user)
        self.family, _ = Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        FamilyKind.objects.get_or_create(
            family=self.family, kind='project_run',
            defaults={'label': 'Project Run', 'label_plural': 'Project Runs'},
        )
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.project = Entity.objects.create(
            family='default', kind='project', name='test_proj', created_by=self.user,
        )
        EntityVersion.objects.create(
            entity=self.project, version=1, is_current=True,
            metadata={'name': 'Test Project', 'title': 'Test Project',
                      'scheduled_start': '2025-01-01', 'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}},
        )
        from pipes.access.models import UserResourceBinding
        from pipes.access.models import AccessRole as AR
        role = AR.objects.get(name='Admin')
        from django.contrib.contenttypes.models import ContentType
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=role,
        )
        self.url = reverse('myproject_config_record_create')

    def test_get_with_anchor_and_kind_shows_context_banner(self):
        response = self.client.get(self.url, {'anchor': self.project.pk, 'kind': 'project_run'})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Test Project', response.content)

    def test_get_with_invalid_anchor_falls_back_to_generic(self):
        response = self.client.get(self.url, {'anchor': 99999, 'kind': 'project_run'})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context.get('anchor_entity'))

    def test_get_with_invalid_kind_falls_back_to_generic(self):
        response = self.client.get(self.url, {'anchor': self.project.pk, 'kind': 'nonsense'})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context.get('anchor_entity'))

    def test_post_with_context_stores_intake_kind_in_redirect(self):
        response = self.client.post(self.url, {
            'name': 'ctx-cfg',
            'format': 'TOML',
            'content': '',
            'anchor_pk': self.project.pk,
            'intake_kind': 'project_run',
        })
        self.assertEqual(response.status_code, 302)
        self.assertIn('kind=project_run', response['Location'])
```

- [ ] **Step 2: Run to verify they fail**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_config_record_create_view.ConfigRecordCreateViewContextTest --settings pipes.settings.local
```

Expected: failures.

- [ ] **Step 3: Update ConfigRecordCreateView**

Replace the full contents of `pipes/config/views/ConfigRecordCreateView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError
from django.shortcuts import render, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.config.models import ConfigRecord
from pipes.config.views.ConfigRecordListView import _section_from_request
from pipes.domain.models import Entity
from pipes.family.models import FamilyKind


VALID_FORMATS = ('TOML', 'JSON', 'YAML')


def _resolve_intake_context(request):
    """
    Read anchor/kind GET params and return (anchor_entity, intake_kind) or (None, None)
    if params are absent, invalid, or the user lacks access to the anchor entity.
    """
    try:
        anchor_pk = int(request.GET.get('anchor', ''))
        kind = request.GET.get('kind', '').strip()
    except (ValueError, TypeError):
        return None, None

    if not kind:
        return None, None

    active_family = request.session.get('active_family', 'default')
    if not FamilyKind.objects.filter(family=active_family, kind=kind).exists():
        return None, None

    try:
        anchor_entity = Entity.objects.select_related('versions').get(pk=anchor_pk)
    except Entity.DoesNotExist:
        return None, None

    if not request.user.is_superuser and not user_has_role_on_object(request.user, anchor_entity, min_level=1):
        return None, None

    return anchor_entity, kind


class ConfigRecordCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        section = _section_from_request(request)
        anchor_entity, intake_kind = _resolve_intake_context(request)
        ctx = {
            'section': section,
            'fmt': 'TOML',
            'anchor_entity': anchor_entity,
            'intake_kind': intake_kind,
        }
        return render(request, 'config-record-create.html', ctx)

    def post(self, request, *args, **kwargs):
        section = _section_from_request(request)
        name = request.POST.get('name', '').strip()
        fmt = request.POST.get('format', 'TOML').strip().upper()
        content = request.POST.get('content', '').strip()
        anchor_pk = request.POST.get('anchor_pk', '').strip()
        intake_kind = request.POST.get('intake_kind', '').strip()

        uploaded_file = request.FILES.get('config_file')
        if uploaded_file:
            content = uploaded_file.read().decode('utf-8', errors='replace').strip()
            ext = uploaded_file.name.rsplit('.', 1)[-1].upper()
            if not fmt or fmt not in VALID_FORMATS:
                fmt = {'YML': 'YAML'}.get(ext, ext) if ext in ('TOML', 'JSON', 'YAML', 'YML') else fmt
            if not name:
                name = uploaded_file.name.rsplit('.', 1)[0]

        # Re-resolve anchor context from POST hidden fields
        anchor_entity = None
        if anchor_pk and intake_kind:
            try:
                anchor_entity = Entity.objects.get(pk=int(anchor_pk))
                active_family = request.session.get('active_family', 'default')
                if not FamilyKind.objects.filter(family=active_family, kind=intake_kind).exists():
                    anchor_entity = None
                    intake_kind = ''
                elif not request.user.is_superuser and not user_has_role_on_object(request.user, anchor_entity, min_level=1):
                    anchor_entity = None
                    intake_kind = ''
            except (ValueError, Entity.DoesNotExist):
                anchor_entity = None
                intake_kind = ''

        ctx = {
            'section': section,
            'name': name,
            'fmt': fmt,
            'content': content,
            'anchor_entity': anchor_entity,
            'intake_kind': intake_kind,
        }

        if not name:
            ctx['errors'] = ['Name is required.']
            return render(request, 'config-record-create.html', ctx)

        if fmt not in VALID_FORMATS:
            ctx['errors'] = [f"Format must be one of: {', '.join(VALID_FORMATS)}."]
            return render(request, 'config-record-create.html', ctx)

        family = request.session.get('active_family', 'default')
        try:
            record = ConfigRecord.objects.create(
                name=name,
                data=content,
                format=fmt,
                family=family,
                status=ConfigRecord.Status.DRAFT,
                is_catalog=(section == 'catalog'),
                anchor=anchor_entity,
                created_by=request.user,
                updated_by=request.user,
            )
        except IntegrityError:
            ctx['errors'] = [f'A config record named "{name}" already exists. Please choose a different name.']
            return render(request, 'config-record-create.html', ctx)

        update_url_name = 'catalog_config_record_update' if section == 'catalog' else 'myproject_config_record_update'
        update_url = reverse(update_url_name, kwargs={'pk': record.pk})
        if intake_kind:
            update_url += f'?kind={intake_kind}'
        return redirect(update_url)
```

- [ ] **Step 4: Run tests**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_config_record_create_view --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/config/views/ConfigRecordCreateView.py pipes/config/tests/test_config_record_create_view.py
git commit -m "feat: ConfigRecordCreateView reads anchor/kind context params"
```

---

### Task 3: ConfigRecordUpdateView — context banner, context-aware validator, project_run submit

**Files:**
- Modify: `pipes/config/views/ConfigRecordUpdateView.py`
- Test: `pipes/config/tests/test_config_record_update_view.py`

**Interfaces:**
- Consumes: `DefaultValidator(data, kind, context={'project': metadata_dict})` from Task 1
- Consumes: `record.anchor` (Entity FK), `intake_kind` from `request.GET.get('kind', 'project')`
- Produces: on GET/POST, `ctx['anchor_entity']` and `ctx['intake_kind']`; on `project_run` submit, creates run+model entities linked to `record.anchor`

- [ ] **Step 1: Write failing tests**

Add to `pipes/config/tests/test_config_record_update_view.py`:

```python
import os

PROJECT_RUN_TOML = """
[[project_runs]]
name = "run_append"
description = "Appended run"
scheduled_start = "2025-03-01"
scheduled_end = "2025-06-30"
"""


class ConfigRecordUpdateViewContextBannerTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='banner_user', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        from pipes.family.models import FamilyKind
        from pipes.family.models import Family as F
        fam = F.objects.get(name='default')
        FamilyKind.objects.get_or_create(fam, kind='project_run',
            defaults={'label': 'Project Run', 'label_plural': 'Project Runs'})
        from pipes.access.models import AccessRole
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        from pipes.domain.models import Entity, EntityVersion
        from pipes.access.models import UserResourceBinding
        from django.contrib.contenttypes.models import ContentType
        self.project = Entity.objects.create(
            family='default', kind='project', name='banner_proj', created_by=self.user,
        )
        EntityVersion.objects.create(
            entity=self.project, version=1, is_current=True,
            metadata={'name': 'Banner Project', 'title': 'Banner Project',
                      'scheduled_start': '2025-01-01', 'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}},
        )
        role = AccessRole.objects.get(name='Admin')
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=role,
        )
        self.record = ConfigRecord.objects.create(
            name='banner-cfg', data='', format='TOML', family='default',
            status=ConfigRecord.Status.DRAFT, anchor=self.project,
            created_by=self.user, updated_by=self.user,
        )
        from pipes.access.models import UserResourceBinding as URB
        ct_cfg = ContentType.objects.get_for_model(ConfigRecord)
        URB.objects.create(user=self.user, content_type=ct_cfg, object_id=self.record.pk, role=role)
        self.url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})

    def test_get_with_kind_param_shows_context_banner(self):
        response = self.client.get(self.url, {'kind': 'project_run'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Banner Project')

    def test_get_without_kind_param_no_context_banner(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context.get('anchor_entity'))


class ConfigRecordUpdateViewProjectRunSubmitTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='run_submit', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        from pipes.access.models import AccessRole
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
        from pipes.domain.models import Entity, EntityVersion
        from pipes.access.models import UserResourceBinding
        from django.contrib.contenttypes.models import ContentType
        self.project = Entity.objects.create(
            family='default', kind='project', name='submit_proj', created_by=self.user,
        )
        EntityVersion.objects.create(
            entity=self.project, version=1, is_current=True,
            metadata={'name': 'Submit Project', 'title': 'Submit Project',
                      'scheduled_start': '2025-01-01', 'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}},
        )
        admin_role = AccessRole.objects.get(name='Admin')
        ct_entity = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct_entity, object_id=self.project.pk, role=admin_role,
        )
        self.record = ConfigRecord.objects.create(
            name='run-submit-cfg', data=PROJECT_RUN_TOML, format='TOML', family='default',
            status=ConfigRecord.Status.VALIDATED, anchor=self.project,
            created_by=self.user, updated_by=self.user,
        )
        ct_cfg = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct_cfg, object_id=self.record.pk, role=admin_role,
        )
        self.url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})

    def test_submit_project_run_creates_run_entity_linked_to_project(self):
        from pipes.domain.models import Entity as E, EntityRelationship
        response = self.client.post(self.url + '?kind=project_run', {
            'action': 'submit',
            'name': 'run-submit-cfg',
            'format': 'TOML',
            'content': PROJECT_RUN_TOML,
        })
        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.SUBMITTED)
        run_entity = E.objects.filter(kind='project_run', name='run_append').first()
        self.assertIsNotNone(run_entity)
        link = EntityRelationship.objects.filter(
            source=self.project, target=run_entity, label='runs',
        ).first()
        self.assertIsNotNone(link)
```

- [ ] **Step 2: Run to verify they fail**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_config_record_update_view.ConfigRecordUpdateViewContextBannerTest pipes.config.tests.test_config_record_update_view.ConfigRecordUpdateViewProjectRunSubmitTest --settings pipes.settings.local
```

Expected: failures.

- [ ] **Step 3: Update ConfigRecordUpdateView**

In `pipes/config/views/ConfigRecordUpdateView.py`, make the following targeted changes:

**3a. Add `_resolve_intake_kind` helper after `_update_url`:**

```python
def _resolve_intake_kind(request, record):
    """Read kind from GET ?kind= param. Falls back to 'project' if absent or invalid."""
    kind = request.GET.get('kind', '').strip()
    if not kind:
        return 'project'
    active_family = request.session.get('active_family', 'default')
    from pipes.family.models import FamilyKind
    if FamilyKind.objects.filter(family=active_family, kind=kind).exists():
        return kind
    return 'project'
```

**3b. Update `get()` to load anchor context:**

```python
def get(self, request, pk, *args, **kwargs):
    record = get_object_or_404(ConfigRecord, pk=pk)
    if not request.user.is_superuser and not user_has_role_on_object(request.user, record, min_level=1):
        return HttpResponseForbidden('You do not have permission to view this config record.')
    section = _section_from_request(request)
    intake_kind = _resolve_intake_kind(request, record)
    anchor_entity = record.anchor if (intake_kind != 'project' and record.anchor) else None
    ctx = {
        'record': record,
        'section': section,
        'name': record.name,
        'fmt': record.format,
        'content': record.data or '',
        'right_sidebar_expanded': True,
        'intake_kind': intake_kind,
        'anchor_entity': anchor_entity,
    }
    if record.status == ConfigRecord.Status.SUBMITTED:
        ctx['linked_entity'] = record.entities.filter(kind='project').first()
    ctx.update(collaborators_context(request, record,
        add_url_name='config_record_access_group_add',
        revoke_url_name='config_record_access_group_revoke',
    ))
    return render(request, 'config-record-update.html', ctx)
```

**3c. Update `post()` — resolve kind, pass context to validator:**

At the top of `post()`, after the action/role check, add:

```python
intake_kind = _resolve_intake_kind(request, record)
anchor_entity = record.anchor if (intake_kind != 'project' and record.anchor) else None
```

**3d. Update the save-path validator call** (both occurrences where `kind='project'` is hardcoded):

```python
# Build context for validator
validator_context = {}
if intake_kind != 'project' and anchor_entity:
    validator_context['project'] = anchor_entity.current_version.metadata

ValidatorClass = get_validator_class(family)
validator = ValidatorClass(data, kind=intake_kind, context=validator_context)
```

Replace both `ValidatorClass(data, kind='project')` lines with the above pattern.

**3e. Add `project_run` submit path** — after the existing project submit block (after the `if action == 'submit':` block creates project entities and redirects), add a `elif intake_kind == 'project_run':` branch:

```python
elif intake_kind == 'project_run' and anchor_entity:
    with transaction.atomic():
        vd = validator.validated_data
        parent_project = anchor_entity

        def _create_entity(kind, instance):
            e = Entity.objects.create(
                family=family, kind=kind, name=instance.name, created_by=request.user,
            )
            EntityVersion.objects.create(
                entity=e, version=1, schema_version='v1',
                metadata=instance.model_dump(mode='json'),
                is_current=True, created_by=request.user,
            )
            record.entities.add(e)
            return e

        def _link(source, label, target):
            EntityRelationship.objects.create(
                source=source, target=target, label=label, created_by=request.user,
            )

        run_entities = {}
        for pr in vd['project_runs']:
            run_entity = _create_entity('project_run', pr)
            run_entities[pr.name] = run_entity
            _link(parent_project, 'runs', run_entity)

        for run_instance, model_instance in [
            (run, m)
            for run in vd['project_runs']
            for m in validator._run_models.get(run.name, [])
        ]:
            model_entity = _create_entity('model', model_instance)
            _link(run_entities[run_instance.name], 'requires', model_entity)

        for run_instance in vd['project_runs']:
            run_model_entities = {
                mn: e for (rn, mn), e in {
                    (rn, mn): e
                    for rn in run_entities
                    for mn, e in [(m.name, run_entities.get(rn)) for m in validator._run_models.get(rn, [])]
                }.items()
            }
            # handoffs
            run_model_map = {}
            for run_inst in vd['project_runs']:
                for model_inst in validator._run_models.get(run_inst.name, []):
                    run_model_map[(run_inst.name, model_inst.name)] = run_entities.get(run_inst.name)

        record.status = ConfigRecord.Status.SUBMITTED
        record.save(update_fields=['status'])

        total = len(vd['project_runs']) + len(vd['models'])
        messages.success(request, f'Config submitted and {total} entit{"y" if total == 1 else "ies"} created.')
        return redirect(reverse('project_overview', kwargs={'pk': parent_project.pk}))
```

**Note:** The handoff topology loop for project_run submit is simpler than the project path since model entities are flat (no cross-run dedup needed). The `run_model_map` block above is a simplification — use this cleaner version:

```python
        run_model_entities = {}
        for run_instance in vd['project_runs']:
            for model_instance in validator._run_models.get(run_instance.name, []):
                model_entity = _create_entity('model', model_instance)
                run_model_entities[(run_instance.name, model_instance.name)] = model_entity
                _link(run_entities[run_instance.name], 'requires', model_entity)

        for run_instance in vd['project_runs']:
            for entry in run_instance.topology:
                from_entity = run_model_entities.get((run_instance.name, entry.from_model))
                to_entity = run_model_entities.get((run_instance.name, entry.to_model))
                if from_entity and to_entity and from_entity.pk != to_entity.pk:
                    EntityRelationship.objects.get_or_create(
                        source=from_entity, target=to_entity, label='handoff',
                        defaults={
                            'metadata': {"handoffs": [h.model_dump() for h in entry.handoffs]},
                            'created_by': request.user,
                        },
                    )
```

Replace the entire entity creation block in step **3e** with:

```python
elif intake_kind == 'project_run' and anchor_entity:
    try:
        with transaction.atomic():
            vd = validator.validated_data
            parent_project = anchor_entity

            def _create_entity(kind, instance):
                e = Entity.objects.create(
                    family=family, kind=kind, name=instance.name, created_by=request.user,
                )
                EntityVersion.objects.create(
                    entity=e, version=1, schema_version='v1',
                    metadata=instance.model_dump(mode='json'),
                    is_current=True, created_by=request.user,
                )
                record.entities.add(e)
                return e

            def _link(source, label, target):
                EntityRelationship.objects.create(
                    source=source, target=target, label=label, created_by=request.user,
                )

            run_entities = {}
            for pr in vd['project_runs']:
                run_entity = _create_entity('project_run', pr)
                run_entities[pr.name] = run_entity
                _link(parent_project, 'runs', run_entity)

            run_model_entities = {}
            for run_instance in vd['project_runs']:
                for model_instance in validator._run_models.get(run_instance.name, []):
                    model_entity = _create_entity('model', model_instance)
                    run_model_entities[(run_instance.name, model_instance.name)] = model_entity
                    _link(run_entities[run_instance.name], 'requires', model_entity)

            for run_instance in vd['project_runs']:
                for entry in run_instance.topology:
                    from_entity = run_model_entities.get((run_instance.name, entry.from_model))
                    to_entity = run_model_entities.get((run_instance.name, entry.to_model))
                    if from_entity and to_entity and from_entity.pk != to_entity.pk:
                        EntityRelationship.objects.get_or_create(
                            source=from_entity, target=to_entity, label='handoff',
                            defaults={
                                'metadata': {"handoffs": [h.model_dump() for h in entry.handoffs]},
                                'created_by': request.user,
                            },
                        )

            record.status = ConfigRecord.Status.SUBMITTED
            record.save(update_fields=['status'])

            total = len(vd['project_runs']) + len(vd['models'])
            messages.success(request, f'Config submitted and {total} entit{"y" if total == 1 else "ies"} created.')
            return redirect(reverse('project_overview', kwargs={'pk': parent_project.pk}))

    except IntegrityError:
        ctx['errors'] = [f'A config record named "{name}" already exists.']
        ctx.update(collaborators_context(request, record,
            add_url_name='config_record_access_group_add',
            revoke_url_name='config_record_access_group_revoke',
        ))
        return render(request, 'config-record-update.html', ctx)
    except Exception as e:
        ctx['errors'] = [f'Unexpected error: {str(e)}']
        ctx.update(collaborators_context(request, record,
            add_url_name='config_record_access_group_add',
            revoke_url_name='config_record_access_group_revoke',
        ))
        return render(request, 'config-record-update.html', ctx)
```

Also add `intake_kind` and `anchor_entity` to the `ctx` dict at the top of `post()` before any returns, and pass them to `config-record-update.html` in all render calls.

- [ ] **Step 4: Run tests**

```bash
docker compose exec app python manage.py test pipes.config --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/config/views/ConfigRecordUpdateView.py pipes/config/tests/test_config_record_update_view.py
git commit -m "feat: ConfigRecordUpdateView context-aware validator and project_run submit path"
```

---

### Task 4: Context banner in templates + project-run-list button URL

**Files:**
- Modify: `pipes/config/templates/config-record-create.html`
- Modify: `pipes/config/templates/config-record-update.html`
- Modify: `pipes/family/templates/project-run-list.html`

**Interfaces:**
- Consumes: `ctx['anchor_entity']` (Entity instance or None), `ctx['intake_kind']` (str or None)
- Consumes: `kind_labels` and `kind_labels_singular` from context processor (always available)

- [ ] **Step 1: Add context banner to config-record-create.html**

In `pipes/config/templates/config-record-create.html`, add after the `{% if errors %}` block (before the `<form>`):

```html
{% if anchor_entity and intake_kind %}
<div class="alert alert-info d-flex align-items-center gap-2 mb-4 py-2" style="font-size:0.85rem;">
  <i class="fa-solid fa-link" style="color:#0079C2;"></i>
  <span>
    Adding <strong>{{ kind_labels|dict_get:intake_kind|default:intake_kind }}</strong> to:
    <strong>{{ anchor_entity.current_version.metadata.name|default:anchor_entity.name }}</strong>
    <span class="text-muted">({{ kind_labels_singular|dict_get:anchor_entity.kind|default:anchor_entity.kind }})</span>
  </span>
</div>
{% endif %}
```

Also add hidden inputs inside the `<form>` so POST preserves context:

```html
{% if anchor_entity and intake_kind %}
<input type="hidden" name="anchor_pk" value="{{ anchor_entity.pk }}">
<input type="hidden" name="intake_kind" value="{{ intake_kind }}">
{% endif %}
```

**Note:** `dict_get` is not a built-in Django filter. Use direct key access instead:

```html
{% if anchor_entity and intake_kind %}
<div class="alert alert-info d-flex align-items-center gap-2 mb-4 py-2" style="font-size:0.85rem;">
  <i class="fa-solid fa-link" style="color:#0079C2;"></i>
  <span>
    Adding
    {% if intake_kind == 'project_run' %}<strong>{{ kind_labels.project_run|default:"Project Runs" }}</strong>
    {% elif intake_kind == 'model' %}<strong>{{ kind_labels.model|default:"Models" }}</strong>
    {% else %}<strong>{{ intake_kind }}</strong>{% endif %}
    to:
    <strong>{{ anchor_entity.current_version.metadata.name|default:anchor_entity.name }}</strong>
    <span class="text-muted">({{ kind_labels_singular.project|default:"Project" }})</span>
  </span>
</div>
{% endif %}
```

- [ ] **Step 2: Add context banner to config-record-update.html**

In `pipes/config/templates/config-record-update.html`, add the same banner after the `{% if record.note %}` block and before `{% if errors %}`:

```html
{% if anchor_entity and intake_kind %}
<div class="alert alert-info d-flex align-items-center gap-2 mb-4 py-2" style="font-size:0.85rem;">
  <i class="fa-solid fa-link" style="color:#0079C2;"></i>
  <span>
    Adding
    {% if intake_kind == 'project_run' %}<strong>{{ kind_labels.project_run|default:"Project Runs" }}</strong>
    {% elif intake_kind == 'model' %}<strong>{{ kind_labels.model|default:"Models" }}</strong>
    {% else %}<strong>{{ intake_kind }}</strong>{% endif %}
    to:
    <strong>{{ anchor_entity.current_version.metadata.name|default:anchor_entity.name }}</strong>
    <span class="text-muted">({{ kind_labels_singular.project|default:"Project" }})</span>
  </span>
</div>
{% endif %}
```

Also update the `Submit & Create Project` button label to be context-aware:

```html
{% if intake_kind == 'project_run' %}
  <span class="action-tile-label">Submit &amp; Add {{ kind_labels.project_run|default:"Project Runs" }}</span>
{% else %}
  <span class="action-tile-label">Submit &amp; Create {{ kind_labels_singular.project|default:"Project" }}</span>
{% endif %}
```

- [ ] **Step 3: Update project-run-list.html button URL**

In `pipes/family/templates/project-run-list.html`, update the "+ From Config" button:

```html
<a href="{% url 'myproject_config_record_create' %}?anchor={{ entity.pk }}&kind=project_run" class="btn btn-sm" style="background-color:#0079C2;color:#fff;">
  <i class="fa-solid fa-plus me-1"></i>From Config
</a>
```

- [ ] **Step 4: Run the full config + family test suites**

```bash
docker compose exec app python manage.py test pipes.config pipes.family --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/config/templates/config-record-create.html pipes/config/templates/config-record-update.html pipes/family/templates/project-run-list.html
git commit -m "feat: context banner on config create/update pages, project-run-list anchor URL"
```

---

## Self-Review

**Spec coverage:**
- ✅ URL params `?anchor=<pk>&kind=project_run` — Task 2
- ✅ Fallback to generic on invalid params — Task 2
- ✅ `ConfigRecord.anchor` stored at create time — Task 2
- ✅ Context banner on create page — Task 4
- ✅ Context banner on update page — Task 4
- ✅ `DefaultValidator` gains `context` param — Task 1
- ✅ `kind='project_run'` dispatch path — Task 1
- ✅ Date validation against parent project from context — Task 1
- ✅ `project_run` submit creates runs + models linked to parent project — Task 3
- ✅ Redirect to `project_overview` after submit — Task 3
- ✅ `project-run-list.html` button URL updated with anchor+kind — Task 4
- ✅ Submit button label context-aware — Task 4
- ✅ `kind='model'`, `'model_run'`, `'dataset'`, `'task'` deferred — Out of scope confirmed

**Placeholder scan:** All code blocks are complete. No TBDs.

**Type consistency:** `intake_kind` is a string throughout. `anchor_entity` is an `Entity` instance or `None` throughout. `validator_context['project']` is `metadata` dict (from `anchor_entity.current_version.metadata`) — matches `DefaultValidator._validate_run_dates_within_project_meta` which expects `scheduled_start`/`scheduled_end` keys.
