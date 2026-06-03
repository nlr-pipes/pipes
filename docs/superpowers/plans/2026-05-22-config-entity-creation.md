# Config Entity Creation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire the config submit path to create `Entity` + `EntityVersion` rows in `pipes/domain` and populate `ConfigRecord.entities` M2M; simultaneously move `ProjectSchemaV1` into `registry/default/schemas/project/` and consolidate `ConfigValidator` + `ProjectValidator` into `DefaultValidator` in `registry/default/validators/`.

**Architecture:** Schema and validator move into `pipes/registry/default/` (the PIPES built-in family directory) to eliminate the `registry → project` import dependency. A backwards-compat shim is left in `pipes/project/schemas/__init__.py` so the still-active `Project` model import keeps working. The submit path then creates `Entity` + `EntityVersion` rows inside the existing `transaction.atomic()` block instead of creating a `Project`.

**Tech Stack:** Django 4.x, Pydantic v2, Docker Compose test runner (`docker compose exec app python manage.py test ... --settings pipes.settings.local`)

---

## File Map

| File | Action |
|------|--------|
| `pipes/registry/default/schemas/project/v1.py` | Create — copy `ProjectSchemaV1` from project app |
| `pipes/registry/default/schemas/project/__init__.py` | Create — export `ProjectSchemaV1` |
| `pipes/registry/default/schemas/__init__.py` | Modify — export `ProjectSchemaV1` |
| `pipes/project/schemas/__init__.py` | Modify — re-export shim from new location |
| `pipes/registry/default/validators/DefaultValidator.py` | Create — consolidate `ConfigValidator` + `ProjectValidator` |
| `pipes/registry/default/validators/__init__.py` | Modify — export `DefaultValidator` |
| `pipes/registry/default/validators/tests/__init__.py` | Create |
| `pipes/registry/default/validators/tests/test_default_validator.py` | Create |
| `pipes/configs/validator.py` | Delete |
| `pipes/project/validator.py` | Delete |
| `pipes/configs/apis/ConfigSubmitAPI.py` | Modify — use `DefaultValidator`, create `Entity`/`EntityVersion`, remove `Project` |
| `pipes/configs/apis/ConfigValidateAPI.py` | Modify — import `DefaultValidator` |
| `pipes/configs/views/ConfigRecordCreateView.py` | Modify — use `DefaultValidator`, create `Entity`/`EntityVersion`, remove `Project` |
| `pipes/configs/tests/test_validator.py` | Modify — update imports to `DefaultValidator` |
| `pipes/configs/tests/test_submit_api.py` | Modify — assert `Entity` created, not `Project` |
| `pipes/configs/tests/test_submit_api_bindings.py` | Modify — remove `Project`-based binding assertions |

---

## Task 1: Move ProjectSchemaV1 to registry/default/schemas/project/

**Files:**
- Create: `pipes/registry/default/schemas/project/v1.py`
- Create: `pipes/registry/default/schemas/project/__init__.py`
- Modify: `pipes/registry/default/schemas/__init__.py`
- Modify: `pipes/project/schemas/__init__.py`

- [ ] **Step 1: Create `pipes/registry/default/schemas/project/v1.py`**

  Copy the full `ProjectSchemaV1` definition. The imports are already absolute so they transfer unchanged.

  ```python
  from datetime import datetime
  from typing import List, Any

  from pydantic import BaseModel, Field, field_validator

  from pipes.family.common.schemas import PersonSchema
  from pipes.family.common.utils import parse_datetime

  __all__ = ["ProjectSchemaV1"]


  class Assumption(BaseModel):
      name: str = Field(title="name", description="assumption name")
      description: str = Field(title="description", default="", description="description of assumption in string")


  class Requirement(BaseModel):
      name: str = Field(title="name", description="requirement name.")
      value: Any = Field(title="value", description="requirement value")


  class Milestone(BaseModel):
      name: str = Field(title="name", description="milestone name must be unique from each other.")
      description: str = Field(title="description", default="", description="description of milestone in string")
      date: datetime = Field(title="date", description="format YYYY-MM-DD, it must be within the date range of the project.")

      @field_validator("date", mode="before")
      @classmethod
      def validate_date(cls, value):
          try:
              value = parse_datetime(value)
          except Exception as e:
              raise ValueError(f"Invalid milestone date value: {value} - reason: {e}")
          return value


  class Sensitivity(BaseModel):
      name: str = Field(title="name", description="sensitivity name")
      description: str = Field(title="description", default="", description="description of sensitivity in string")


  class Scenario(BaseModel):
      name: str = Field(title="name", description="scenario name")
      description: str = Field(title="description", default="", description="description of scenario in string")


  class ProjectSchemaV1(BaseModel):
      name: str = Field(title="name", min_length=1, description="human-readable project name")
      title: str = Field(title="title", default="", description="project title")
      description: str = Field(title="description", default="", description="description of project in string")
      owner: PersonSchema = Field(title="owner", description="project owner")
      assumptions: List[Assumption] = Field(title="assumptions", default=[], description="project assumptions")
      requirements: List[Requirement] = Field(title="requirements", default=[], description="project requirements")
      scenarios: List[Scenario] = Field(title="scenarios", default=[], description="project scenarios")
      sensitivities: List[Sensitivity] = Field(title="sensitivities", default=[], description="project sensitivities")
      milestones: List[Milestone] = Field(title="milestones", default=[], description="project milestones")
      scheduled_start: datetime = Field(title="scheduled_start", description="project start date, format YYYY-MM-DD")
      scheduled_end: datetime = Field(title="scheduled_end", description="project end date, format YYYY-MM-DD")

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

- [ ] **Step 2: Create `pipes/registry/default/schemas/project/__init__.py`**

  ```python
  from .v1 import ProjectSchemaV1

  __all__ = ["ProjectSchemaV1"]
  ```

- [ ] **Step 3: Modify `pipes/registry/default/schemas/__init__.py`**

  Replace the single empty line with:

  ```python
  from .project import ProjectSchemaV1

  __all__ = ["ProjectSchemaV1"]
  ```

- [ ] **Step 4: Modify `pipes/project/schemas/__init__.py`** (backwards-compat shim)

  Replace the entire file:

  ```python
  from pipes.registry.default.schemas import ProjectSchemaV1

  __all__ = ["ProjectSchema", "ProjectSchemaV1"]

  ProjectSchema = ProjectSchemaV1
  ```

- [ ] **Step 5: Run tests to verify nothing broke**

  ```
  docker compose exec app python manage.py test pipes.project pipes.configs pipes.registry --settings pipes.settings.local
  ```

  Expected: all tests pass. The `pipes/project/models.py`, `pipes/project/validator.py`, and `pipes/docs/registry.py` imports all go through the shim and still resolve to `ProjectSchemaV1`.

- [ ] **Step 6: Commit**

  ```bash
  git add pipes/registry/default/schemas/project/ pipes/registry/default/schemas/__init__.py pipes/project/schemas/__init__.py
  git commit -m "feat(registry): move ProjectSchemaV1 into registry/default family directory"
  ```

---

## Task 2: Create DefaultValidator and its tests

**Files:**
- Create: `pipes/registry/default/validators/DefaultValidator.py`
- Modify: `pipes/registry/default/validators/__init__.py`
- Create: `pipes/registry/default/validators/tests/__init__.py`
- Create: `pipes/registry/default/validators/tests/test_default_validator.py`

- [ ] **Step 1: Write the failing test file**

  Create `pipes/registry/default/validators/tests/__init__.py` (empty).

  Create `pipes/registry/default/validators/tests/test_default_validator.py`:

  ```python
  from django.test import TestCase

  from pipes.registry.default.validators import DefaultValidator


  VALID_PROJECT_DATA = {
      'type': 'project',
      'project': {
          'name': 'testproj',
          'title': 'Test Project',
          'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
          'scheduled_start': '2024-01-01',
          'scheduled_end': '2024-12-31',
      }
  }


  class DefaultValidatorTest(TestCase):

      def test_valid_project_config_passes(self):
          v = DefaultValidator(VALID_PROJECT_DATA)
          result = v.validate()
          self.assertTrue(result, v.errors)
          self.assertIsNotNone(v.project)
          self.assertEqual(v.project.name, 'testproj')
          self.assertFalse(v.is_catalog)

      def test_missing_type_key_fails(self):
          v = DefaultValidator({'project': {'name': 'x'}})
          self.assertFalse(v.validate())
          self.assertTrue(any('type' in e for e in v.errors))
          for e in v.errors:
              self.assertIsInstance(e, str)

      def test_invalid_type_value_fails(self):
          v = DefaultValidator({'type': 'unknown'})
          self.assertFalse(v.validate())
          self.assertTrue(any('type' in e for e in v.errors))

      def test_missing_project_section_fails(self):
          v = DefaultValidator({'type': 'project'})
          self.assertFalse(v.validate())
          self.assertTrue(any('project' in e for e in v.errors))

      def test_date_range_validation_start_after_end_fails(self):
          data = {
              'type': 'project',
              'project': {
                  'name': 'proj',
                  'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                  'scheduled_start': '2024-12-31',
                  'scheduled_end': '2024-01-01',
              }
          }
          v = DefaultValidator(data)
          self.assertFalse(v.validate())
          self.assertTrue(any('scheduled_start' in e for e in v.errors))

      def test_catalog_type_passes_and_sets_flag(self):
          v = DefaultValidator({'type': 'catalog'})
          result = v.validate()
          self.assertTrue(result, v.errors)
          self.assertTrue(v.is_catalog)

      def test_project_id_sets_append_mode(self):
          data = dict(VALID_PROJECT_DATA)
          data['project_id'] = 'P-001'
          v = DefaultValidator(data)
          v.validate()
          self.assertTrue(v.is_append_mode)
          self.assertEqual(v.project_id, 'P-001')

      def test_invalid_project_section_errors_are_strings(self):
          data = {
              'type': 'project',
              'project': {
                  'name': '',  # invalid — empty name
                  'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                  'scheduled_start': '2024-01-01',
                  'scheduled_end': '2024-12-31',
              }
          }
          v = DefaultValidator(data)
          self.assertFalse(v.validate())
          self.assertGreater(len(v.errors), 0)
          for e in v.errors:
              self.assertIsInstance(e, str)
  ```

- [ ] **Step 2: Run tests to verify they fail (import error)**

  ```
  docker compose exec app python manage.py test pipes.registry.default.validators.tests --settings pipes.settings.local
  ```

  Expected: `ImportError` — `DefaultValidator` doesn't exist yet.

- [ ] **Step 3: Implement `pipes/registry/default/validators/DefaultValidator.py`**

  ```python
  from typing import Any, Dict, List, Optional

  from pydantic import ValidationError

  from pipes.registry.default.schemas import ProjectSchemaV1


  VALID_TYPES = ('project', 'catalog')


  class DefaultValidator:

      def __init__(self, data: Dict[str, Any]):
          self.data = data
          self.errors: List[str] = []

          self.project: Optional[ProjectSchemaV1] = None
          self.project_id: Optional[str] = None
          self.is_append_mode: bool = False
          self.is_catalog: bool = False

      def validate(self) -> bool:
          self.errors.clear()
          config_type = self.data.get('type')

          if not config_type:
              self.errors.append("'type' key is required. Must be one of: project, catalog.")
              return False

          if config_type not in VALID_TYPES:
              self.errors.append(f"Invalid type '{config_type}'. Must be one of: {', '.join(VALID_TYPES)}.")
              return False

          if config_type == 'project':
              return self._validate_project()
          else:
              return self._validate_catalog()

      def _validate_project(self) -> bool:
          project_data = self.data.get('project')
          if not project_data:
              self.errors.append("'project' section is required for type 'project'.")
              return False

          project_id = self.data.get('project_id')
          if project_id:
              self.project_id = project_id
              self.is_append_mode = True

          try:
              project = ProjectSchemaV1(**project_data)
          except ValidationError as e:
              for error in e.errors():
                  loc = " → ".join(str(x) for x in error["loc"])
                  self.errors.append(f"Field '{loc}': {error['msg']}")
              return False
          except Exception as e:
              self.errors.append(f"Schema validation error: {str(e)}")
              return False

          if project.scheduled_start > project.scheduled_end:
              self.errors.append(
                  "Field 'scheduled_start': Scheduled start date must be before scheduled end date."
              )
              return False

          self.project = project
          return True

      def _validate_catalog(self) -> bool:
          self.is_catalog = True
          return True
  ```

- [ ] **Step 4: Export from `pipes/registry/default/validators/__init__.py`**

  Replace the single empty line with:

  ```python
  from .DefaultValidator import DefaultValidator

  __all__ = ["DefaultValidator"]
  ```

- [ ] **Step 5: Run tests to verify they pass**

  ```
  docker compose exec app python manage.py test pipes.registry.default.validators.tests --settings pipes.settings.local
  ```

  Expected: 8 tests, all PASS.

- [ ] **Step 6: Commit**

  ```bash
  git add pipes/registry/default/validators/
  git commit -m "feat(registry): add DefaultValidator consolidating ConfigValidator + ProjectValidator"
  ```

---

## Task 3: Update callers to DefaultValidator; delete old validators

**Files:**
- Modify: `pipes/configs/apis/ConfigSubmitAPI.py` (import line only)
- Modify: `pipes/configs/apis/ConfigValidateAPI.py` (import line only)
- Modify: `pipes/configs/views/ConfigRecordCreateView.py` (import line only)
- Modify: `pipes/configs/tests/test_validator.py` (import line only)
- Delete: `pipes/configs/validator.py`
- Delete: `pipes/project/validator.py`

- [ ] **Step 1: Update import in `pipes/configs/apis/ConfigSubmitAPI.py`**

  Replace:
  ```python
  from pipes.configs.validator import ConfigValidator
  ```
  With:
  ```python
  from pipes.registry.default.validators import DefaultValidator
  ```

  And replace every occurrence of `ConfigValidator(` with `DefaultValidator(` in this file.

- [ ] **Step 2: Update import in `pipes/configs/apis/ConfigValidateAPI.py`**

  Replace:
  ```python
  from pipes.configs.validator import ConfigValidator
  ```
  With:
  ```python
  from pipes.registry.default.validators import DefaultValidator
  ```

  And replace `ConfigValidator(` with `DefaultValidator(`.

- [ ] **Step 3: Update import in `pipes/configs/views/ConfigRecordCreateView.py`**

  Replace:
  ```python
  from pipes.configs.validator import ConfigValidator
  ```
  With:
  ```python
  from pipes.registry.default.validators import DefaultValidator
  ```

  And replace all `ConfigValidator(` with `DefaultValidator(`.

- [ ] **Step 4: Update import in `pipes/configs/tests/test_validator.py`**

  Replace:
  ```python
  from pipes.configs.validator import ConfigValidator
  ```
  With:
  ```python
  from pipes.registry.default.validators import DefaultValidator
  ```

  Replace all `ConfigValidator(` with `DefaultValidator(`. The class name in the test class docstring (`ConfigValidatorTypeDiscriminatorTest`) can stay as-is — it's just a class name.

- [ ] **Step 5: Delete the old validator files**

  ```bash
  rm pipes/configs/validator.py
  rm pipes/project/validator.py
  ```

- [ ] **Step 6: Run tests**

  ```
  docker compose exec app python manage.py test pipes.configs pipes.registry --settings pipes.settings.local
  ```

  Expected: all tests pass. `pipes/project/validator.py` was only used by `pipes/configs/validator.py`, which is now gone. `pipes/docs/registry.py` and `pipes/project/models.py` still use `pipes.project.schemas` (the shim), which still works.

- [ ] **Step 7: Commit**

  ```bash
  git add -u
  git commit -m "refactor(configs): replace ConfigValidator/ProjectValidator with DefaultValidator"
  ```

---

## Task 4: Update ConfigSubmitAPI — Entity creation instead of Project

**Files:**
- Modify: `pipes/configs/tests/test_submit_api.py` (failing test first)
- Modify: `pipes/configs/apis/ConfigSubmitAPI.py`

- [ ] **Step 1: Rewrite `pipes/configs/tests/test_submit_api.py`**

  Replace the entire file:

  ```python
  from django.contrib.auth.models import User
  from rest_framework import status
  from rest_framework.test import APITestCase

  from pipes.configs.models import ConfigRecord
  from pipes.domain.models import Entity


  VALID_TOML = """
  type = "project"

  [project]
  name = "testproj"
  title = "Test Project"
  scheduled_start = "2024-01-01"
  scheduled_end = "2024-12-31"

  [project.owner]
  first_name = "Joe"
  last_name = "Shmo"
  email = "joe@example.com"
  username = "jshmo"
  """


  class ConfigSubmitAPITest(APITestCase):

      def setUp(self):
          self.user = User.objects.create_user(username='tester', password='pass123!!')
          self.client.force_authenticate(user=self.user)

      def test_submit_valid_toml_creates_entity_and_config_record(self):
          response = self.client.post(
              '/api/config/submit/',
              data={'content': VALID_TOML, 'format': 'TOML', 'name': 'My Config'},
              format='json',
          )
          self.assertEqual(response.status_code, status.HTTP_201_CREATED)
          self.assertIn('id', response.data)
          self.assertIn('entity_id', response.data)
          config_record = ConfigRecord.objects.get(pk=response.data['id'])
          self.assertEqual(config_record.status, ConfigRecord.Status.SUBMITTED)
          self.assertTrue(Entity.objects.filter(kind='project', name='testproj').exists())
          self.assertEqual(config_record.entities.count(), 1)

      def test_submit_invalid_content_returns_400_no_record_created(self):
          response = self.client.post(
              '/api/config/submit/',
              data={'content': 'type = "project"\n[project]\nname = ""', 'format': 'TOML', 'name': 'Bad'},
              format='json',
          )
          self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
          self.assertIn('errors', response.data)
          self.assertFalse(ConfigRecord.objects.exists())
          self.assertFalse(Entity.objects.exists())

      def test_submit_unauthenticated_returns_401(self):
          self.client.force_authenticate(user=None)
          response = self.client.post(
              '/api/config/submit/',
              data={'content': VALID_TOML, 'format': 'TOML', 'name': 'X'},
              format='json',
          )
          self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

      def test_submit_missing_content_returns_400(self):
          response = self.client.post('/api/config/submit/', data={}, format='json')
          self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
  ```

- [ ] **Step 2: Run tests to verify the new assertions fail**

  ```
  docker compose exec app python manage.py test pipes.configs.tests.test_submit_api --settings pipes.settings.local
  ```

  Expected: `test_submit_valid_toml_creates_entity_and_config_record` FAILs — response still has `project_id` not `entity_id`, and Entity is not created.

- [ ] **Step 3: Rewrite `pipes/configs/apis/ConfigSubmitAPI.py`**

  Replace the entire file:

  ```python
  from django.db import transaction
  from rest_framework import status
  from rest_framework.authentication import SessionAuthentication, TokenAuthentication
  from rest_framework.permissions import IsAuthenticated
  from rest_framework.response import Response
  from rest_framework.views import APIView

  from pipes.configs.models import ConfigRecord
  from pipes.configs.parser import parse_config_content
  from pipes.domain.models import Entity, EntityVersion
  from pipes.registry.default.validators import DefaultValidator


  class ConfigSubmitAPI(APIView):
      authentication_classes = [TokenAuthentication, SessionAuthentication]
      permission_classes = [IsAuthenticated]

      def post(self, request):
          content = (request.data.get('content') or '').strip()
          fmt = (request.data.get('format') or '').strip().upper()
          name = (request.data.get('name') or '').strip()

          if not content:
              return Response({'errors': ["'content' is required."]}, status=status.HTTP_400_BAD_REQUEST)
          if fmt not in ('TOML', 'JSON', 'YAML'):
              return Response({'errors': ["'format' must be TOML, JSON, or YAML."]}, status=status.HTTP_400_BAD_REQUEST)
          if not name:
              return Response({'errors': ["'name' is required."]}, status=status.HTTP_400_BAD_REQUEST)

          data, parse_errors = parse_config_content(content, fmt)
          if parse_errors:
              return Response({'errors': parse_errors}, status=status.HTTP_400_BAD_REQUEST)

          validator = DefaultValidator(data)
          if not validator.validate():
              return Response({'errors': validator.errors}, status=status.HTTP_400_BAD_REQUEST)

          if validator.is_append_mode:
              return Response(
                  {'errors': ['Append mode (project_id) is not yet implemented.']},
                  status=status.HTTP_400_BAD_REQUEST,
              )

          if validator.is_catalog:
              return Response(
                  {'errors': ['Catalog origin is not yet implemented.']},
                  status=status.HTTP_501_NOT_IMPLEMENTED,
              )

          try:
              with transaction.atomic():
                  config_record = ConfigRecord.objects.create(
                      name=name,
                      data=content,
                      format=fmt,
                      status=ConfigRecord.Status.SUBMITTED,
                      created_by=request.user,
                      updated_by=request.user,
                  )
                  entity = Entity.objects.create(
                      family=config_record.family,
                      kind='project',
                      name=validator.project.name,
                      created_by=request.user,
                  )
                  EntityVersion.objects.create(
                      entity=entity,
                      version=1,
                      schema_version='v1',
                      metadata=validator.project.model_dump(mode='json'),
                      is_current=True,
                      created_by=request.user,
                  )
                  config_record.entities.add(entity)
                  return Response({'id': config_record.pk, 'entity_id': entity.pk}, status=status.HTTP_201_CREATED)

          except Exception:
              return Response(
                  {'errors': ['An unexpected error occurred. Please try again.']},
                  status=status.HTTP_400_BAD_REQUEST,
              )
  ```

- [ ] **Step 4: Run tests to verify they pass**

  ```
  docker compose exec app python manage.py test pipes.configs.tests.test_submit_api --settings pipes.settings.local
  ```

  Expected: 4 tests, all PASS.

- [ ] **Step 5: Commit**

  ```bash
  git add pipes/configs/apis/ConfigSubmitAPI.py pipes/configs/tests/test_submit_api.py
  git commit -m "feat(configs): submit path creates Entity+EntityVersion instead of Project"
  ```

---

## Task 5: Update ConfigRecordCreateView — Entity creation instead of Project

**Files:**
- Modify: `pipes/configs/views/ConfigRecordCreateView.py`

- [ ] **Step 1: Update the submit block in `pipes/configs/views/ConfigRecordCreateView.py`**

  At the top of the file, remove the `Project` import and add the `Entity`/`EntityVersion` import. The full updated import section at the top of the file:

  ```python
  from django.contrib import messages
  from django.contrib.auth.mixins import LoginRequiredMixin
  from django.shortcuts import render, redirect
  from django.urls import reverse
  from django.views import View

  from pipes.configs.models import ConfigRecord
  from pipes.configs.parser import parse_config_content
  from pipes.domain.models import Entity, EntityVersion
  from pipes.registry.default.validators import DefaultValidator
  from django.contrib.contenttypes.models import ContentType
  from django.db import transaction, IntegrityError
  ```

  The `_collaborators_context` function is unchanged.

  In the `post` method:
  - In the `action == 'save'` block: replace `ConfigValidator(` with `DefaultValidator(` (already done in Task 3).
  - In the submit block (after `with transaction.atomic():`), replace the entire Project creation + binding + redirect section with:

  ```python
  if action == 'submit' and not validator.is_catalog:
      entity = Entity.objects.create(
          family=config_record.family,
          kind='project',
          name=validator.project.name,
          created_by=request.user,
      )
      EntityVersion.objects.create(
          entity=entity,
          version=1,
          schema_version='v1',
          metadata=validator.project.model_dump(mode='json'),
          is_current=True,
          created_by=request.user,
      )
      config_record.entities.add(entity)
      config_record.status = ConfigRecord.Status.SUBMITTED
      config_record.save(update_fields=['status'])
      messages.success(request, 'Config submitted and entity created successfully.')
      return redirect(f"{reverse('config_record_create')}?id={config_record.pk}")
  ```

  The full submit block in context (lines 222–282 of the original) becomes:

  ```python
          # Submit
          try:
              with transaction.atomic():
                  config_record = existing_record or ConfigRecord.objects.create(
                      name=name,
                      data=content,
                      format=fmt,
                      status=ConfigRecord.Status.DRAFT,
                      created_by=request.user,
                      updated_by=request.user,
                  )

                  if action == 'submit' and not validator.is_catalog:
                      entity = Entity.objects.create(
                          family=config_record.family,
                          kind='project',
                          name=validator.project.name,
                          created_by=request.user,
                      )
                      EntityVersion.objects.create(
                          entity=entity,
                          version=1,
                          schema_version='v1',
                          metadata=validator.project.model_dump(mode='json'),
                          is_current=True,
                          created_by=request.user,
                      )
                      config_record.entities.add(entity)
                      config_record.status = ConfigRecord.Status.SUBMITTED
                      config_record.save(update_fields=['status'])
                      messages.success(request, 'Config submitted and entity created successfully.')
                      return redirect(f"{reverse('config_record_create')}?id={config_record.pk}")

          except IntegrityError:
              ctx['errors'] = [f'A config record named "{name}" already exists. Please choose a different name.']
              if existing_record:
                  ctx.update(_collaborators_context(request, existing_record))
              return render(request, 'config-record-create.html', ctx)
          except Exception as e:
              ctx['errors'] = [f'Unexpected error: {str(e)}']
              if existing_record:
                  ctx.update(_collaborators_context(request, existing_record))
              return render(request, 'config-record-create.html', ctx)
  ```

- [ ] **Step 2: Run tests**

  ```
  docker compose exec app python manage.py test pipes.configs --settings pipes.settings.local
  ```

  Expected: all tests pass.

- [ ] **Step 3: Commit**

  ```bash
  git add pipes/configs/views/ConfigRecordCreateView.py
  git commit -m "feat(configs): view submit path creates Entity+EntityVersion instead of Project"
  ```

---

## Task 6: Rewrite test_submit_api_bindings.py

**Files:**
- Modify: `pipes/configs/tests/test_submit_api_bindings.py`

- [ ] **Step 1: Rewrite `pipes/configs/tests/test_submit_api_bindings.py`**

  The old tests asserted URB/GRB on `Project`. Replace with tests that verify the entity is created with the correct family and that the M2M is properly populated.

  Replace the entire file:

  ```python
  from django.contrib.auth.models import User
  from rest_framework import status
  from rest_framework.test import APITestCase

  from pipes.configs.models import ConfigRecord
  from pipes.domain.models import Entity, EntityVersion


  VALID_TOML = """
  type = "project"

  [project]
  name = "bindtest"
  title = "Binding Test Project"
  scheduled_start = "2024-01-01"
  scheduled_end = "2024-12-31"

  [project.owner]
  first_name = "Jane"
  last_name = "Doe"
  email = "jane@example.com"
  username = "jdoe"
  """


  class ConfigSubmitEntityCreationTest(APITestCase):

      def setUp(self):
          self.user = User.objects.create_user(username='submitter', password='pass123!!')
          self.client.force_authenticate(user=self.user)

      def test_submit_creates_entity_with_correct_family_and_kind(self):
          response = self.client.post(
              '/api/config/submit/',
              data={'content': VALID_TOML, 'format': 'TOML', 'name': 'Bind Test Config'},
              format='json',
          )
          self.assertEqual(response.status_code, status.HTTP_201_CREATED)
          entity = Entity.objects.get(pk=response.data['entity_id'])
          self.assertEqual(entity.kind, 'project')
          self.assertEqual(entity.family, 'default')
          self.assertEqual(entity.name, 'bindtest')

      def test_submit_creates_entity_version_with_metadata(self):
          response = self.client.post(
              '/api/config/submit/',
              data={'content': VALID_TOML, 'format': 'TOML', 'name': 'Version Test Config'},
              format='json',
          )
          self.assertEqual(response.status_code, status.HTTP_201_CREATED)
          entity = Entity.objects.get(pk=response.data['entity_id'])
          version = EntityVersion.objects.get(entity=entity, version=1)
          self.assertTrue(version.is_current)
          self.assertEqual(version.schema_version, 'v1')
          self.assertEqual(version.metadata['name'], 'bindtest')

      def test_submit_populates_config_record_entities_m2m(self):
          response = self.client.post(
              '/api/config/submit/',
              data={'content': VALID_TOML, 'format': 'TOML', 'name': 'M2M Test Config'},
              format='json',
          )
          self.assertEqual(response.status_code, status.HTTP_201_CREATED)
          config_record = ConfigRecord.objects.get(pk=response.data['id'])
          self.assertEqual(config_record.entities.count(), 1)
          linked_entity = config_record.entities.first()
          self.assertEqual(linked_entity.pk, response.data['entity_id'])
  ```

- [ ] **Step 2: Run tests**

  ```
  docker compose exec app python manage.py test pipes.configs.tests.test_submit_api_bindings --settings pipes.settings.local
  ```

  Expected: 3 tests, all PASS.

- [ ] **Step 3: Run the full configs + registry test suite**

  ```
  docker compose exec app python manage.py test pipes.configs pipes.registry --settings pipes.settings.local
  ```

  Expected: all tests pass.

- [ ] **Step 4: Commit**

  ```bash
  git add pipes/configs/tests/test_submit_api_bindings.py
  git commit -m "test(configs): replace Project-based binding tests with Entity creation assertions"
  ```

---

## Self-Review

**Spec coverage check:**

| Spec requirement | Covered by |
|-----------------|-----------|
| `ProjectSchemaV1` moves to `registry/default/schemas/project/v1.py` | Task 1 |
| `registry/default/schemas/__init__.py` exports `ProjectSchemaV1` | Task 1 |
| `project/schemas/__init__.py` shim re-exports from new location | Task 1 |
| `DefaultValidator` at `registry/default/validators/DefaultValidator.py` | Task 2 |
| `DefaultValidator` absorbs `ProjectValidator` logic inline | Task 2 |
| `registry/default/validators/__init__.py` exports `DefaultValidator` | Task 2 |
| `pipes/configs/validator.py` deleted | Task 3 |
| `pipes/project/validator.py` deleted | Task 3 |
| All callers updated to import `DefaultValidator` | Task 3 |
| `ConfigSubmitAPI` creates `Entity` + `EntityVersion` + M2M | Task 4 |
| `ConfigRecordCreateView` creates `Entity` + `EntityVersion` + M2M | Task 5 |
| No `Project` creation, no URB/GRB propagation to Project | Tasks 4 & 5 |
| Runs inside existing `transaction.atomic()` | Tasks 4 & 5 |
| `test_default_validator.py` covers all required cases | Task 2 |
| `test_submit_api.py` asserts Entity created, not Project | Task 4 |
| `test_submit_api_bindings.py` has no Project references | Task 6 |
| No new migrations needed | Confirmed — all models already exist |

**No placeholders detected.**

**Type consistency:** `DefaultValidator.project` is `Optional[ProjectSchemaV1]` throughout. `validator.project.name` is a `str`. `validator.project.model_dump(mode='json')` returns a dict. All consistent with `EntityVersion.metadata` (JSONField).
