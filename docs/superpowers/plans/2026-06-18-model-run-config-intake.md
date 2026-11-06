# Model Run Config Intake Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enable config submission with `[[model_runs]]` data anchored to a model entity, creating `model_run` entities linked via `EntityRelationship(label='has_run')`.

**Architecture:** `ModelRunValidator` wraps `ModelRunSchemaV1` via `BaseValidator`. `DefaultValidator` gains `kind='model_run'` dispatch requiring `context['model']`. `ConfigRecordUpdateView` gains a `model_run` submit branch that creates entities and redirects to `project_model_detail`. Mirrors the `project_run` pattern exactly.

**Tech Stack:** Django, Pydantic, existing `BaseValidator` pattern.

## Global Constraints

- Run tests with: `docker compose exec app python manage.py test <path> --settings pipes.settings.local`
- Do not use `.venv` or pyenv — tests run in Docker
- `ModelRunValidator` must extend `BaseValidator` with `SCHEMA_CLASS = ModelRunSchemaV1`
- Relationship label for model → model_run link: `'has_run'`
- Redirect after model_run submit: `project_model_detail(project_pk, model_pk)` — requires walking up two levels via relationships
- `context['model']` is the anchor model entity's `current_version.metadata` dict

---

### Task 1: ModelRunValidator + DefaultValidator model_run dispatch

**Files:**
- Create: `pipes/family/contrib/default/validators/ModelRunValidator.py`
- Modify: `pipes/family/contrib/default/validators/__init__.py`
- Modify: `pipes/family/contrib/default/validators/DefaultValidator.py`
- Test: `pipes/family/tests/test_default_validator.py`

**Interfaces:**
- Produces: `ModelRunValidator(data, context=None)` — `.validate()` → bool, `.instance` → `ModelRunSchemaV1`
- Produces: `DefaultValidator(data, kind='model_run', context={'model': metadata_dict})` — validates `data['model_runs']`, populates `validated_data['model_runs']`

- [ ] **Step 1: Write failing tests**

Add to `pipes/family/tests/test_default_validator.py`:

```python
class DefaultValidatorModelRunKindTest(TestCase):

    def _model_meta(self):
        return {
            'name': 'dsgrid',
            'type': 'Energy Demand',
            'description': 'Demand model',
            'modeling_team': 'demand_team',
            'scheduled_start': '2025-03-01',
            'scheduled_end': '2025-04-30',
        }

    def _run_data(self):
        return {
            'model_runs': [
                {
                    'name': 'dsgrid_baseline_2025',
                    'description': 'Baseline run',
                    'version': '3.0.0',
                }
            ]
        }

    def test_model_run_kind_validates_without_project_section(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = self._run_data()
        v = DefaultValidator(data, kind='model_run', context={'model': self._model_meta()})
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertEqual(len(v.validated_data['model_runs']), 1)
        self.assertEqual(v.validated_data['model_runs'][0].name, 'dsgrid_baseline_2025')

    def test_model_run_kind_fails_without_context(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = self._run_data()
        v = DefaultValidator(data, kind='model_run')
        result = v.validate()
        self.assertFalse(result)
        self.assertTrue(any('context' in e.lower() or 'model' in e.lower() for e in v.errors))

    def test_model_run_kind_fails_missing_name(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = {'model_runs': [{'description': 'no name', 'version': '1.0'}]}
        v = DefaultValidator(data, kind='model_run', context={'model': self._model_meta()})
        result = v.validate()
        self.assertFalse(result)

    def test_model_run_kind_fails_missing_version(self):
        from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
        data = {'model_runs': [{'name': 'run1', 'description': 'no version'}]}
        v = DefaultValidator(data, kind='model_run', context={'model': self._model_meta()})
        result = v.validate()
        self.assertFalse(result)
```

- [ ] **Step 2: Run to verify failure**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.DefaultValidatorModelRunKindTest --settings pipes.settings.local
```

Expected: `ImportError` or `AssertionError` — `ModelRunValidator` does not exist yet.

- [ ] **Step 3: Create ModelRunValidator**

Create `pipes/family/contrib/default/validators/ModelRunValidator.py`:

```python
from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.model_run import ModelRunSchemaV1

__all__ = ['ModelRunValidator']


class ModelRunValidator(BaseValidator):
    SCHEMA_CLASS = ModelRunSchemaV1
```

- [ ] **Step 4: Export from __init__**

In `pipes/family/contrib/default/validators/__init__.py`, add:

```python
from .DefaultValidator import DefaultValidator
from .ProjectValidator import ProjectValidator
from .ProjectRunValidator import ProjectRunValidator
from .ModelValidator import ModelValidator
from .ModelRunValidator import ModelRunValidator
from .TeamValidator import TeamValidator

__all__ = [
    'DefaultValidator',
    'ProjectValidator',
    'ProjectRunValidator',
    'ModelValidator',
    'ModelRunValidator',
    'TeamValidator',
]
```

- [ ] **Step 5: Add model_run dispatch to DefaultValidator**

In `pipes/family/contrib/default/validators/DefaultValidator.py`:

**5a.** Add import at top:
```python
from pipes.family.contrib.default.validators.ModelRunValidator import ModelRunValidator
```

**5b.** Add `model_run` branch to `validate()`:
```python
    def validate(self) -> bool:
        self.errors.clear()

        if self.kind == 'project':
            return self._validate_project_kind()
        elif self.kind == 'project_run':
            return self._validate_project_run_kind()
        elif self.kind == 'model_run':
            return self._validate_model_run_kind()
        else:
            self.errors.append(f"Unsupported kind '{self.kind}' for default family.")
            return False
```

**5c.** Add `_validate_model_run_kind()` method after `_validate_project_run_kind()`:
```python
    def _validate_model_run_kind(self) -> bool:
        model_meta = self.context.get('model')
        if not model_meta:
            self.errors.append("Model context is required for kind='model_run' validation.")
            return False
        runs_data = self.data.get('model_runs', [])
        for run_data in runs_data:
            v = ModelRunValidator(run_data)
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['model_runs'].append(v.instance)
        return True
```

**5d.** Add `'model_runs': []` to `validated_data` in `__init__`:
```python
        self.validated_data: Dict[str, Any] = {
            'project':      None,
            'project_runs': [],
            'models':       [],
            'model_runs':   [],
            'teams':        [],
        }
```

- [ ] **Step 6: Run tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator --settings pipes.settings.local
```

Expected: all tests pass (existing + 4 new).

- [ ] **Step 7: Commit**

```bash
git add pipes/family/contrib/default/validators/ModelRunValidator.py \
        pipes/family/contrib/default/validators/__init__.py \
        pipes/family/contrib/default/validators/DefaultValidator.py \
        pipes/family/tests/test_default_validator.py
git commit -m "feat: ModelRunValidator and DefaultValidator model_run kind dispatch"
```

---

### Task 2: ConfigRecordUpdateView model_run submit path

**Files:**
- Modify: `pipes/config/views/ConfigRecordUpdateView.py`
- Test: `pipes/config/tests/test_config_record_update_view.py`

**Interfaces:**
- Consumes: `DefaultValidator(data, kind='model_run', context={'model': anchor_entity.current_version.metadata})` from Task 1
- Consumes: `record.anchor` = model entity; `context_kind = 'model_run'`
- Produces: `model_run` entities linked via `EntityRelationship(source=anchor_model, label='has_run', target=model_run_entity)`; redirect to `project_model_detail(project_pk, model_pk)`

- [ ] **Step 1: Write failing test**

Add to `pipes/config/tests/test_config_record_update_view.py`:

```python
MODEL_RUN_TOML = """
[[model_runs]]
name = "dsgrid_baseline_2025"
description = "Baseline run for 2025."
version = "3.0.0"
"""


class ConfigRecordUpdateViewModelRunSubmitTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='mr_submit', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        from pipes.family.models import FamilyKind, Family as F
        fam = F.objects.get(name='default')
        FamilyKind.objects.get_or_create(fam, kind='model_run',
            defaults={'label': 'Model Run', 'label_plural': 'Model Runs'})
        from pipes.access.models import AccessRole
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        from pipes.domain.models import Entity, EntityVersion
        from pipes.access.models import UserResourceBinding
        from django.contrib.contenttypes.models import ContentType
        # Create project → project_run → model hierarchy
        self.project = Entity.objects.create(
            family='default', kind='project', name='test_proj_mr', created_by=self.user,
        )
        EntityVersion.objects.create(
            entity=self.project, version=1, is_current=True,
            metadata={'name': 'Test Project', 'title': 'Test Project',
                      'scheduled_start': '2025-01-01', 'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}},
        )
        self.run_entity = Entity.objects.create(
            family='default', kind='project_run', name='run1', created_by=self.user,
        )
        EntityVersion.objects.create(
            entity=self.run_entity, version=1, is_current=True,
            metadata={'name': 'run1', 'description': 'Run 1',
                      'scheduled_start': '2025-03-01', 'scheduled_end': '2025-09-30'},
        )
        self.model_entity = Entity.objects.create(
            family='default', kind='model', name='dsgrid', created_by=self.user,
        )
        EntityVersion.objects.create(
            entity=self.model_entity, version=1, is_current=True,
            metadata={'name': 'dsgrid', 'type': 'Energy Demand', 'description': 'Demand model',
                      'modeling_team': 'demand_team',
                      'scheduled_start': '2025-03-01', 'scheduled_end': '2025-04-30'},
        )
        # Link hierarchy
        from pipes.domain.models import EntityRelationship
        EntityRelationship.objects.create(source=self.project, target=self.run_entity, label='runs', created_by=self.user)
        EntityRelationship.objects.create(source=self.run_entity, target=self.model_entity, label='requires', created_by=self.user)

        admin_role = AccessRole.objects.get(name='Admin')
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(user=self.user, content_type=ct, object_id=self.project.pk, role=admin_role)

        self.record = ConfigRecord.objects.create(
            name='mr-submit-cfg', data=MODEL_RUN_TOML, format='TOML', family='default',
            status=ConfigRecord.Status.VALIDATED, anchor=self.model_entity,
            context_kind='model_run', created_by=self.user, updated_by=self.user,
        )
        ct_cfg = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.create(user=self.user, content_type=ct_cfg, object_id=self.record.pk, role=admin_role)
        self.url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})

    def test_submit_model_run_creates_entity_linked_to_model(self):
        from pipes.domain.models import Entity as E, EntityRelationship
        response = self.client.post(self.url, {
            'action': 'submit',
            'name': 'mr-submit-cfg',
            'format': 'TOML',
            'content': MODEL_RUN_TOML,
        })
        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.SUBMITTED)
        mr_entity = E.objects.filter(kind='model_run', name='dsgrid_baseline_2025').first()
        self.assertIsNotNone(mr_entity)
        link = EntityRelationship.objects.filter(
            source=self.model_entity, target=mr_entity, label='has_run',
        ).first()
        self.assertIsNotNone(link)
        # Redirect points to project_model_detail
        self.assertIn('models', response['Location'])
```

- [ ] **Step 2: Run to verify failure**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_config_record_update_view.ConfigRecordUpdateViewModelRunSubmitTest --settings pipes.settings.local
```

Expected: failure — model_run submit hits the `else` error branch.

- [ ] **Step 3: Update validator context for model_run in save and submit paths**

In `pipes/config/views/ConfigRecordUpdateView.py`, find the two places that build `validator_context`:

```python
# In save path (action == 'save') — around line 138:
validator_context = {}
if context_kind != 'project' and anchor_entity:
    validator_context['project'] = anchor_entity.current_version.metadata
```

Replace both occurrences with:

```python
validator_context = {}
if context_kind == 'project_run' and anchor_entity:
    validator_context['project'] = anchor_entity.current_version.metadata
elif context_kind == 'model_run' and anchor_entity:
    validator_context['model'] = anchor_entity.current_version.metadata
```

- [ ] **Step 4: Add model_run submit branch**

In `pipes/config/views/ConfigRecordUpdateView.py`, find the `else:` block at the very end of the submit path (the "Cannot submit: no parent entity context" error). Insert a new `elif` branch **before** that `else`, after the `project_run` block's final `except Exception` handler:

```python
        elif context_kind == 'model_run' and anchor_entity:
            try:
                with transaction.atomic():
                    vd = validator.validated_data
                    anchor_model = anchor_entity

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

                    model_run_entities = []
                    for mr in vd['model_runs']:
                        mr_entity = _create_entity('model_run', mr)
                        model_run_entities.append(mr_entity)
                        EntityRelationship.objects.create(
                            source=anchor_model, target=mr_entity,
                            label='has_run', created_by=request.user,
                        )

                    record.status = ConfigRecord.Status.SUBMITTED
                    record.save(update_fields=['status'])

                    # Walk up: model → project_run → project for redirect
                    run_rel = EntityRelationship.objects.filter(
                        target=anchor_model, label='requires',
                    ).select_related('source').first()
                    project_rel = EntityRelationship.objects.filter(
                        target=run_rel.source, label='runs',
                    ).select_related('source').first() if run_rel else None
                    project_pk = project_rel.source.pk if project_rel else None

                    total = len(model_run_entities)
                    messages.success(request, f'Config submitted and {total} model run entit{"y" if total == 1 else "ies"} created.')

                    if project_pk:
                        return redirect(reverse('project_model_detail', kwargs={
                            'project_pk': project_pk,
                            'model_pk': anchor_model.pk,
                        }))
                    return redirect(reverse('project_list'))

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

- [ ] **Step 5: Run config tests**

```bash
docker compose exec app python manage.py test pipes.config --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 6: Run full suite**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/config/views/ConfigRecordUpdateView.py \
        pipes/config/tests/test_config_record_update_view.py
git commit -m "feat: ConfigRecordUpdateView model_run submit path with has_run relationship"
```

---

## Self-Review

**Spec coverage:**
- ✅ `ModelRunValidator` wrapping `ModelRunSchemaV1` — Task 1
- ✅ Exported from `__init__.py` — Task 1
- ✅ `DefaultValidator` `kind='model_run'` dispatch — Task 1
- ✅ `_validate_model_run_kind()` requires `context['model']`, validates `data['model_runs']` — Task 1
- ✅ `validated_data['model_runs']` list populated — Task 1
- ✅ `model_run` submit creates entities linked via `has_run` — Task 2
- ✅ Walk up to project for redirect to `project_model_detail` — Task 2
- ✅ Fall back to `project_list` if traversal fails — Task 2
- ✅ No date containment validation (ModelRunSchemaV1 has no dates) — confirmed by not adding it

**Placeholder scan:** All code blocks complete. No TBDs.

**Type consistency:** `vd['model_runs']` is `list[ModelRunSchemaV1]` set in Task 1. Task 2 iterates it via `for mr in vd['model_runs']` and calls `mr.name` + `mr.model_dump()` — matches `ModelRunSchemaV1` fields. `EntityRelationship` kwargs match the ORM model. `project_model_detail` URL takes `project_pk` and `model_pk` kwargs — confirmed from `pipes/family/urls.py`.
