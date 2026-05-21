# Config Intake (ADR 0005) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the full config origin system per ADR 0005 — `OriginRecord` provenance, `ConfigRecord`/`DiagramRecord` state machine + RBAC + `note` field, the submit/validate APIs, and workspace listing with two-phase access.

**Architecture:** A new `pipes/origins` app owns the generic `OriginRecord` model. `ConfigRecord` and `DiagramRecord` gain `status` + `note` fields and become full RBAC resources. The config submit API is a single atomic transaction: parse → validate → save `ConfigRecord` as `SUBMITTED` → create target resources → write `OriginRecord`. The workspace listing unions explicit bindings with inferred access via `OriginRecord`.

**Tech Stack:** Django 5, DRF, Pydantic v2, PostgreSQL, `django.contrib.contenttypes` (GenericForeignKey), `django.db.transaction`

---

## Scope note

This plan covers six independent subsystems implemented in order:

1. `pipes/origins` app — `OriginRecord` model
2. `ConfigRecord` + `DiagramRecord` model changes
3. `ConfigValidator` — `type` discriminator + project/catalog routing
4. Submit + validate APIs
5. RBAC wiring — auto `UserResourceBinding` on source record save
6. Workspace config listing with two-phase access

Each task builds on the previous. Run all tests via:
```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```

---

## File Map

| File | Action | Purpose |
|------|--------|---------|
| `pipes/origins/__init__.py` | Create | App package |
| `pipes/origins/apps.py` | Create | AppConfig |
| `pipes/origins/models.py` | Create | `OriginRecord` generic model |
| `pipes/origins/admin.py` | Create | Django admin registration |
| `pipes/origins/migrations/__init__.py` | Create | Migrations package |
| `pipes/origins/tests/__init__.py` | Create | Tests package |
| `pipes/origins/tests/test_origin_record.py` | Create | OriginRecord model tests |
| `pipes/origins/migrations/0001_initial.py` | Create | OriginRecord table |
| `pipes/configs/models.py` | Modify | Add `status`, `note` to `ConfigRecord` |
| `pipes/configs/migrations/000X_configrecord_status_note.py` | Create | Add status+note fields |
| `pipes/diagrams/models.py` | Modify | Add `status`, `note` to `DiagramRecord` |
| `pipes/diagrams/migrations/000X_diagramrecord_status_note.py` | Create | Add status+note fields |
| `pipes/configs/tests/test_configrecord_model.py` | Create | ConfigRecord state machine tests |
| `pipes/configs/validator.py` | Modify | Add `type` discriminator, catalog routing |
| `pipes/configs/tests/test_validator.py` | Create | Validator routing tests |
| `pipes/configs/apis/ConfigSubmitAPI.py` | Create | Atomic submit endpoint |
| `pipes/configs/apis/ConfigValidateAPI.py` | Create | Validate-only endpoint |
| `pipes/configs/apis/__init__.py` | Modify | Export new API classes |
| `pipes/configs/urls.py` | Modify | Wire new URLs, remove old ones |
| `pipes/configs/tests/test_submit_api.py` | Create | Submit API integration tests |
| `pipes/configs/tests/test_validate_api.py` | Create | Validate API tests |
| `pipes/configs/signals.py` | Create | Auto `UserResourceBinding` on `ConfigRecord` save |
| `pipes/configs/apps.py` | Modify | Connect signals |
| `pipes/diagrams/signals.py` | Create | Auto `UserResourceBinding` on `DiagramRecord` save |
| `pipes/diagrams/apps.py` | Modify | Connect signals |
| `pipes/configs/tests/test_rbac.py` | Create | RBAC auto-binding tests |
| `pipes/workspace/views/ConfigRecordListView.py` | Create | Workspace config listing |
| `pipes/workspace/templates/config-list.html` | Create | Config list template |
| `pipes/workspace/urls.py` | Modify | Add `/workspace/config/` URL |
| `pipes/workspace/tests/__init__.py` | Create | Tests package |
| `pipes/workspace/tests/test_config_list.py` | Create | Two-phase access listing tests |
| `pipes/settings/base.py` | Modify | Add `pipes.origins` to `INSTALLED_APPS` |

---

## Task 1: Create `pipes/origins` app with `OriginRecord` model

**Files:**
- Create: `pipes/origins/__init__.py`
- Create: `pipes/origins/apps.py`
- Create: `pipes/origins/models.py`
- Create: `pipes/origins/admin.py`
- Create: `pipes/origins/migrations/__init__.py`
- Create: `pipes/origins/tests/__init__.py`
- Create: `pipes/origins/tests/test_origin_record.py`
- Modify: `pipes/settings/base.py`

- [ ] **Step 1: Write failing tests for OriginRecord**

Create `pipes/origins/tests/test_origin_record.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.origins.models import OriginRecord
from pipes.project.models import Project
from pipes.configs.models import ConfigRecord


class OriginRecordTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass')
        self.config = ConfigRecord.objects.create(
            name='test config',
            format='TOML',
            created_by=self.user,
        )
        self.project = Project.objects.create(
            metadata={
                'name': 'proj1',
                'title': 'Project One',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            },
            created_by=self.user,
        )

    def test_create_origin_record(self):
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        record = OriginRecord.objects.create(
            source_content_type=ct_config,
            source_object_id=self.config.pk,
            target_content_type=ct_project,
            target_object_id=self.project.pk,
            created_by=self.user,
        )
        self.assertEqual(record.source, self.config)
        self.assertEqual(record.target, self.project)

    def test_target_uniqueness(self):
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        OriginRecord.objects.create(
            source_content_type=ct_config,
            source_object_id=self.config.pk,
            target_content_type=ct_project,
            target_object_id=self.project.pk,
            created_by=self.user,
        )
        config2 = ConfigRecord.objects.create(name='cfg2', format='JSON', created_by=self.user)
        with self.assertRaises(Exception):
            OriginRecord.objects.create(
                source_content_type=ct_config,
                source_object_id=config2.pk,
                target_content_type=ct_project,
                target_object_id=self.project.pk,
                created_by=self.user,
            )

    def test_query_what_created_project(self):
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        OriginRecord.objects.create(
            source_content_type=ct_config,
            source_object_id=self.config.pk,
            target_content_type=ct_project,
            target_object_id=self.project.pk,
            created_by=self.user,
        )
        record = OriginRecord.objects.get(
            target_content_type=ct_project,
            target_object_id=self.project.pk,
        )
        self.assertEqual(record.source, self.config)

    def test_query_what_did_config_create(self):
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        OriginRecord.objects.create(
            source_content_type=ct_config,
            source_object_id=self.config.pk,
            target_content_type=ct_project,
            target_object_id=self.project.pk,
            created_by=self.user,
        )
        records = OriginRecord.objects.filter(
            source_content_type=ct_config,
            source_object_id=self.config.pk,
        )
        self.assertEqual(records.count(), 1)
        self.assertEqual(records.first().target, self.project)
```

- [ ] **Step 2: Run tests — expect failure (OriginRecord does not exist)**

```bash
docker compose exec app python manage.py test pipes.origins.tests.test_origin_record --settings pipes.settings.local
```
Expected: `ModuleNotFoundError` or `ImportError`

- [ ] **Step 3: Create the app files**

`pipes/origins/__init__.py` — empty file.

`pipes/origins/apps.py`:
```python
from django.apps import AppConfig


class OriginsConfig(AppConfig):
    name = 'pipes.registry'
    verbose_name = 'Origins'
```

`pipes/origins/migrations/__init__.py` — empty file.

`pipes/origins/tests/__init__.py` — empty file.

`pipes/origins/models.py`:
```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class OriginRecord(models.Model):
    source_content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        related_name='+',
        verbose_name='Source Content Type',
    )
    source_object_id = models.PositiveIntegerField(verbose_name='Source Object ID')
    source = GenericForeignKey('source_content_type', 'source_object_id')

    target_content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        related_name='+',
        verbose_name='Target Content Type',
    )
    target_object_id = models.PositiveIntegerField(verbose_name='Target Object ID')
    target = GenericForeignKey('target_content_type', 'target_object_id')

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        verbose_name='Created By',
    )

    class Meta:
        verbose_name = 'Origin Record'
        verbose_name_plural = 'Origin Records'
        db_table = 'pipes_origin_records'
        unique_together = ('target_content_type', 'target_object_id')
        indexes = [
            models.Index(fields=['source_content_type', 'source_object_id']),
            models.Index(fields=['target_content_type', 'target_object_id']),
        ]

    def __str__(self):
        return f"{self.source_content_type.model}:{self.source_object_id} → {self.target_content_type.model}:{self.target_object_id}"
```

`pipes/origins/admin.py`:
```python
from django.contrib import admin
from .models import OriginRecord


@admin.register(OriginRecord)
class OriginRecordAdmin(admin.ModelAdmin):
    list_display = ('id', 'source_content_type', 'source_object_id', 'target_content_type', 'target_object_id', 'created_at', 'created_by')
    list_filter = ('source_content_type', 'target_content_type')
```

- [ ] **Step 4: Register app and create migration**

Add `'pipes.origins'` to `INSTALLED_APPS` in `pipes/settings/base.py` after `"pipes.home"`:

```python
    "pipes.origins",
```

Then generate the migration:
```bash
docker compose exec app python manage.py makemigrations origins --settings pipes.settings.local
docker compose exec app python manage.py migrate --settings pipes.settings.local
```

- [ ] **Step 5: Run tests — expect pass**

```bash
docker compose exec app python manage.py test pipes.origins.tests.test_origin_record --settings pipes.settings.local
```
Expected: 4 tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/origins/ pipes/settings/base.py
git commit -m "feat(origins): add OriginRecord app"
```

---

## Task 2: Add `status` and `note` fields to `ConfigRecord` and `DiagramRecord`

**Files:**
- Modify: `pipes/configs/models.py`
- Modify: `pipes/diagrams/models.py`
- Create: `pipes/configs/tests/test_configrecord_model.py`

- [ ] **Step 1: Write failing tests**

Create `pipes/configs/tests/test_configrecord_model.py`:

```python
from django.contrib.auth.models import User
from django.test import TestCase

from pipes.configs.models import ConfigRecord


class ConfigRecordStatusTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass')

    def test_default_status_is_draft(self):
        record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user
        )
        self.assertEqual(record.status, ConfigRecord.Status.DRAFT)

    def test_note_field_is_nullable(self):
        record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user
        )
        self.assertIsNone(record.note)

    def test_note_can_be_set(self):
        record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            note="Ingested project 'P-001' deleted on 2026-05-13",
        )
        self.assertIsNotNone(record.note)

    def test_status_choices(self):
        self.assertEqual(ConfigRecord.Status.DRAFT, 'DRAFT')
        self.assertEqual(ConfigRecord.Status.SUBMITTED, 'SUBMITTED')

    def test_submitted_status_can_be_set(self):
        record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user
        )
        record.status = ConfigRecord.Status.SUBMITTED
        record.save()
        record.refresh_from_db()
        self.assertEqual(record.status, ConfigRecord.Status.SUBMITTED)
```

- [ ] **Step 2: Run tests — expect failure**

```bash
docker compose exec app python manage.py test pipes.configs.tests.test_configrecord_model --settings pipes.settings.local
```
Expected: `AttributeError: type object 'ConfigRecord' has no attribute 'Status'`

- [ ] **Step 3: Update `ConfigRecord` model**

Replace `pipes/configs/models.py`:

```python
from django.contrib.auth.models import User
from django.db import models


class ConfigRecord(models.Model):

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        SUBMITTED = 'SUBMITTED', 'Submitted'

    name = models.CharField(verbose_name='Name', max_length=255)
    data = models.TextField(verbose_name='Data', null=True, blank=True)
    format = models.CharField(
        verbose_name='Format',
        max_length=10,
        choices=[('TOML', 'TOML'), ('JSON', 'JSON'), ('YAML', 'YAML')],
    )
    status = models.CharField(
        verbose_name='Status',
        max_length=10,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    note = models.TextField(verbose_name='Note', null=True, blank=True)

    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        verbose_name='Created By',
        on_delete=models.PROTECT,
        related_name='+',
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)
    updated_by = models.ForeignKey(
        User,
        verbose_name='Updated By',
        on_delete=models.PROTECT,
        related_name='+',
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = 'Config Record'
        verbose_name_plural = 'Config Records'
        db_table = 'pipes_config_records'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} ({self.format}) [{self.status}]"
```

- [ ] **Step 4: Update `DiagramRecord` model**

Replace `pipes/diagrams/models.py`:

```python
from django.contrib.auth.models import User
from django.db import models


class DiagramRecord(models.Model):

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        SUBMITTED = 'SUBMITTED', 'Submitted'

    name = models.CharField(verbose_name='Name', max_length=255)
    data = models.JSONField(verbose_name='Data', default=dict)
    status = models.CharField(
        verbose_name='Status',
        max_length=10,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    note = models.TextField(verbose_name='Note', null=True, blank=True)

    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        verbose_name='Created By',
        on_delete=models.SET_NULL,
        related_name='+',
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)
    updated_by = models.ForeignKey(
        User,
        verbose_name='Updated By',
        on_delete=models.SET_NULL,
        related_name='+',
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = 'Diagram Record'
        verbose_name_plural = 'Diagram Records'
        db_table = 'pipes_diagram_records'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} [{self.status}]"
```

- [ ] **Step 5: Generate and apply migrations**

```bash
docker compose exec app python manage.py makemigrations configs diagrams --settings pipes.settings.local
docker compose exec app python manage.py migrate --settings pipes.settings.local
```

- [ ] **Step 6: Run tests — expect pass**

```bash
docker compose exec app python manage.py test pipes.configs.tests.test_configrecord_model --settings pipes.settings.local
```
Expected: 5 tests pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/configs/ pipes/diagrams/
git commit -m "feat(configs): add status and note fields to ConfigRecord and DiagramRecord"
```

---

## Task 3: Update `ConfigValidator` — `type` discriminator and routing

**Files:**
- Modify: `pipes/configs/validator.py`
- Create: `pipes/configs/tests/test_validator.py`

- [ ] **Step 1: Write failing tests**

Create `pipes/configs/tests/test_validator.py`:

```python
from django.test import TestCase

from pipes.configs.validator import ConfigValidator


class ConfigValidatorTypeDiscriminatorTest(TestCase):

    def test_missing_type_key_fails(self):
        v = ConfigValidator({'project': {'name': 'x'}})
        self.assertFalse(v.validate())
        self.assertTrue(any('type' in str(e) for e in v.errors))

    def test_invalid_type_value_fails(self):
        v = ConfigValidator({'type': 'unknown'})
        self.assertFalse(v.validate())
        self.assertTrue(any('type' in str(e) for e in v.errors))

    def test_project_type_routes_to_project_validator(self):
        data = {
            'type': 'project',
            'project': {
                'name': 'proj1',
                'title': 'Project One',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = ConfigValidator(data)
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertIsNotNone(v.project)

    def test_project_type_with_project_id_sets_flag(self):
        data = {
            'type': 'project',
            'project_id': 'P-001',
            'project': {
                'name': 'proj1',
                'title': 'Project One',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = ConfigValidator(data)
        v.validate()
        self.assertTrue(v.is_append_mode)
        self.assertEqual(v.project_id, 'P-001')

    def test_catalog_type_routes_to_catalog_validator(self):
        data = {
            'type': 'catalog',
        }
        v = ConfigValidator(data)
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertTrue(v.is_catalog)

    def test_project_type_missing_project_section_fails(self):
        data = {'type': 'project'}
        v = ConfigValidator(data)
        self.assertFalse(v.validate())
        self.assertTrue(any('project' in str(e) for e in v.errors))
```

- [ ] **Step 2: Run tests — expect failure**

```bash
docker compose exec app python manage.py test pipes.configs.tests.test_validator --settings pipes.settings.local
```
Expected: failures on type routing.

- [ ] **Step 3: Rewrite `ConfigValidator`**

Replace `pipes/configs/validator.py`:

```python
from typing import Any, Dict, List, Optional

from pipes.project.validator import ProjectValidator


VALID_TYPES = ('project', 'catalog')


class ConfigValidator:

    def __init__(self, data: Dict[str, Any]):
        self.data = data
        self.errors: List[str] = []

        self.project = None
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

        validator = ProjectValidator(self.data)
        if not validator.validate():
            self.errors.extend(validator.errors)
            return False

        self.project = validator.object
        return True

    def _validate_catalog(self) -> bool:
        self.is_catalog = True
        return True
```

- [ ] **Step 4: Run tests — expect pass**

```bash
docker compose exec app python manage.py test pipes.configs.tests.test_validator --settings pipes.settings.local
```
Expected: 6 tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/configs/validator.py pipes/configs/tests/test_validator.py
git commit -m "feat(configs): add type discriminator and project/catalog routing to ConfigValidator"
```

---

## Task 4: Config Submit and Validate APIs

**Files:**
- Create: `pipes/configs/apis/ConfigSubmitAPI.py`
- Create: `pipes/configs/apis/ConfigValidateAPI.py`
- Modify: `pipes/configs/apis/__init__.py`
- Modify: `pipes/configs/urls.py`
- Create: `pipes/configs/tests/test_submit_api.py`
- Create: `pipes/configs/tests/test_validate_api.py`

- [ ] **Step 1: Write failing tests for submit API**

Create `pipes/configs/tests/test_submit_api.py`:

```python
import tomllib

from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.configs.models import ConfigRecord
from pipes.origins.models import OriginRecord
from pipes.project.models import Project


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

    def test_submit_valid_toml_creates_project_and_config_record(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'My Config'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(ConfigRecord.objects.filter(status=ConfigRecord.Status.SUBMITTED).exists())
        self.assertTrue(Project.objects.filter(metadata__name='testproj').exists())
        self.assertTrue(OriginRecord.objects.exists())

    def test_submit_creates_origin_record_linking_config_to_project(self):
        self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'My Config'},
            format='json',
        )
        config = ConfigRecord.objects.get(status=ConfigRecord.Status.SUBMITTED)
        project = Project.objects.get(metadata__name='testproj')
        from django.contrib.contenttypes.models import ContentType
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        self.assertTrue(
            OriginRecord.objects.filter(
                source_content_type=ct_config,
                source_object_id=config.pk,
                target_content_type=ct_project,
                target_object_id=project.pk,
            ).exists()
        )

    def test_submit_invalid_content_returns_400_no_record_created(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': 'type = "project"\n[project]\nname = ""', 'format': 'TOML', 'name': 'Bad'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('errors', response.data)
        self.assertFalse(ConfigRecord.objects.exists())
        self.assertFalse(Project.objects.exists())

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

- [ ] **Step 2: Write failing tests for validate API**

Create `pipes/configs/tests/test_validate_api.py`:

```python
from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.configs.models import ConfigRecord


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


class ConfigValidateAPITest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass123!!')
        self.client.force_authenticate(user=self.user)

    def test_validate_valid_toml_returns_200(self):
        response = self.client.post(
            '/api/config/validate/',
            data={'content': VALID_TOML, 'format': 'TOML'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(ConfigRecord.objects.exists())

    def test_validate_invalid_content_returns_400(self):
        response = self.client.post(
            '/api/config/validate/',
            data={'content': 'type = "unknown"', 'format': 'TOML'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('errors', response.data)

    def test_validate_bad_toml_syntax_returns_400(self):
        response = self.client.post(
            '/api/config/validate/',
            data={'content': '!!! invalid toml !!!', 'format': 'TOML'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_validate_does_not_persist_anything(self):
        self.client.post(
            '/api/config/validate/',
            data={'content': VALID_TOML, 'format': 'TOML'},
            format='json',
        )
        self.assertFalse(ConfigRecord.objects.exists())

    def test_validate_unauthenticated_returns_401(self):
        self.client.force_authenticate(user=None)
        response = self.client.post(
            '/api/config/validate/',
            data={'content': VALID_TOML, 'format': 'TOML'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
```

- [ ] **Step 3: Run tests — expect failure (URLs not found)**

```bash
docker compose exec app python manage.py test pipes.configs.tests.test_submit_api pipes.configs.tests.test_validate_api --settings pipes.settings.local
```
Expected: `404` responses or import errors.

- [ ] **Step 4: Create a shared content parser**

Create `pipes/configs/parser.py`:

```python
import json
import tomllib

try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False


def parse_config_content(content: str, fmt: str) -> tuple[dict, list[str]]:
    """Parse raw content string into dict. Returns (data, errors)."""
    fmt = fmt.upper()
    errors = []

    if fmt == 'TOML':
        try:
            return tomllib.loads(content), []
        except tomllib.TOMLDecodeError as e:
            return {}, [f'Invalid TOML: {e}']

    if fmt == 'JSON':
        try:
            return json.loads(content), []
        except json.JSONDecodeError as e:
            return {}, [f'Invalid JSON: {e}']

    if fmt == 'YAML':
        if not HAS_YAML:
            return {}, ['YAML support requires PyYAML installed.']
        try:
            return yaml.safe_load(content), []
        except yaml.YAMLError as e:
            return {}, [f'Invalid YAML: {e}']

    return {}, [f"Unsupported format '{fmt}'. Use TOML, JSON, or YAML."]
```

- [ ] **Step 5: Create `ConfigSubmitAPI`**

Create `pipes/configs/apis/ConfigSubmitAPI.py`:

```python
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from rest_framework import status
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from pipes.configs.models import ConfigRecord
from pipes.configs.parser import parse_config_content
from pipes.configs.validator import ConfigValidator
from pipes.origins.models import OriginRecord
from pipes.project.models import Project


class ConfigSubmitAPI(APIView):
    authentication_classes = [SessionAuthentication, TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        content = request.data.get('content', '').strip()
        fmt = request.data.get('format', '').strip().upper()
        name = request.data.get('name', '').strip()

        if not content:
            return Response({'errors': ["'content' is required."]}, status=status.HTTP_400_BAD_REQUEST)
        if fmt not in ('TOML', 'JSON', 'YAML'):
            return Response({'errors': ["'format' must be TOML, JSON, or YAML."]}, status=status.HTTP_400_BAD_REQUEST)
        if not name:
            return Response({'errors': ["'name' is required."]}, status=status.HTTP_400_BAD_REQUEST)

        data, parse_errors = parse_config_content(content, fmt)
        if parse_errors:
            return Response({'errors': parse_errors}, status=status.HTTP_400_BAD_REQUEST)

        validator = ConfigValidator(data)
        if not validator.validate():
            return Response({'errors': validator.errors}, status=status.HTTP_400_BAD_REQUEST)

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

                if validator.is_catalog:
                    return Response({'id': config_record.pk}, status=status.HTTP_201_CREATED)

                project = Project.objects.create(
                    metadata=validator.project.model_dump(mode='json'),
                    created_by=request.user,
                    updated_by=request.user,
                )

                ct_config = ContentType.objects.get_for_model(ConfigRecord)
                ct_project = ContentType.objects.get_for_model(Project)
                OriginRecord.objects.create(
                    source_content_type=ct_config,
                    source_object_id=config_record.pk,
                    target_content_type=ct_project,
                    target_object_id=project.pk,
                    created_by=request.user,
                )

        except Exception as e:
            return Response(
                {'errors': [f'Resource creation failed: {e}']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({'id': config_record.pk, 'project_id': project.pk}, status=status.HTTP_201_CREATED)
```

- [ ] **Step 6: Create `ConfigValidateAPI`**

Create `pipes/configs/apis/ConfigValidateAPI.py`:

```python
from rest_framework import status
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from pipes.configs.parser import parse_config_content
from pipes.configs.validator import ConfigValidator


class ConfigValidateAPI(APIView):
    authentication_classes = [SessionAuthentication, TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        content = request.data.get('content', '').strip()
        fmt = request.data.get('format', '').strip().upper()

        if not content:
            return Response({'errors': ["'content' is required."]}, status=status.HTTP_400_BAD_REQUEST)
        if fmt not in ('TOML', 'JSON', 'YAML'):
            return Response({'errors': ["'format' must be TOML, JSON, or YAML."]}, status=status.HTTP_400_BAD_REQUEST)

        data, parse_errors = parse_config_content(content, fmt)
        if parse_errors:
            return Response({'errors': parse_errors}, status=status.HTTP_400_BAD_REQUEST)

        validator = ConfigValidator(data)
        if not validator.validate():
            return Response({'errors': validator.errors}, status=status.HTTP_400_BAD_REQUEST)

        return Response({'message': 'Validation successful.'}, status=status.HTTP_200_OK)
```

- [ ] **Step 7: Update `__init__.py` and `urls.py`**

`pipes/configs/apis/__init__.py`:
```python
from .ConfigSubmitAPI import ConfigSubmitAPI
from .ConfigValidateAPI import ConfigValidateAPI
```

`pipes/configs/urls.py`:
```python
from django.urls import path

from .apis import ConfigSubmitAPI, ConfigValidateAPI
from .views import ConfigFileCreateView

apipatterns = [
    path('api/config/submit/', ConfigSubmitAPI.as_view(), name='config_submit_api'),
    path('api/config/validate/', ConfigValidateAPI.as_view(), name='config_validate_api'),
]

urlpatterns = [
    path('workspace/config/create/', ConfigFileCreateView.as_view(), name='configfile_create'),
] + apipatterns
```

- [ ] **Step 8: Run tests — expect pass**

```bash
docker compose exec app python manage.py test pipes.configs.tests.test_submit_api pipes.configs.tests.test_validate_api --settings pipes.settings.local
```
Expected: 10 tests pass.

- [ ] **Step 9: Commit**

```bash
git add pipes/configs/
git commit -m "feat(configs): add ConfigSubmitAPI and ConfigValidateAPI with atomic transaction"
```

---

## Task 5: Auto `UserResourceBinding` on `ConfigRecord` and `DiagramRecord` creation

**Files:**
- Create: `pipes/configs/signals.py`
- Modify: `pipes/configs/apps.py`
- Create: `pipes/diagrams/signals.py`
- Modify: `pipes/diagrams/apps.py`
- Create: `pipes/configs/tests/test_rbac.py`

- [ ] **Step 1: Write failing tests**

Create `pipes/configs/tests/test_rbac.py`:

```python
from django.contrib.auth.models import User
from django.test import TestCase

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.configs.models import ConfigRecord
from pipes.diagrams.models import DiagramRecord


class ConfigRecordRBACTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4, 'description': 'Admin role'})
        self.user = User.objects.create_user(username='creator', password='pass')

    def test_creating_config_record_auto_creates_admin_binding(self):
        record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user
        )
        from django.contrib.contenttypes.models import ContentType
        ct = ContentType.objects.get_for_model(ConfigRecord)
        binding = UserResourceBinding.objects.filter(
            user=self.user,
            content_type=ct,
            object_id=record.pk,
        ).first()
        self.assertIsNotNone(binding)
        self.assertEqual(binding.role.name, 'Admin')

    def test_creating_config_record_without_user_does_not_crash(self):
        record = ConfigRecord.objects.create(name='anon', format='TOML', created_by=None)
        self.assertIsNotNone(record.pk)

    def test_creating_diagram_record_auto_creates_admin_binding(self):
        record = DiagramRecord.objects.create(name='diag', created_by=self.user)
        from django.contrib.contenttypes.models import ContentType
        ct = ContentType.objects.get_for_model(DiagramRecord)
        binding = UserResourceBinding.objects.filter(
            user=self.user,
            content_type=ct,
            object_id=record.pk,
        ).first()
        self.assertIsNotNone(binding)
        self.assertEqual(binding.role.name, 'Admin')
```

- [ ] **Step 2: Run tests — expect failure**

```bash
docker compose exec app python manage.py test pipes.configs.tests.test_rbac --settings pipes.settings.local
```
Expected: `AssertionError: None is not not None` — no binding created.

- [ ] **Step 3: Create `pipes/configs/signals.py`**

```python
from django.contrib.contenttypes.models import ContentType
from django.db.models.signals import post_save
from django.dispatch import receiver

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.configs.models import ConfigRecord


@receiver(post_save, sender=ConfigRecord)
def auto_create_admin_binding(sender, instance, created, **kwargs):
    if not created or not instance.created_by:
        return
    admin_role = AccessRole.objects.filter(name='Admin').first()
    if not admin_role:
        return
    ct = ContentType.objects.get_for_model(ConfigRecord)
    UserResourceBinding.objects.get_or_create(
        user=instance.created_by,
        content_type=ct,
        object_id=instance.pk,
        defaults={'role': admin_role},
    )
```

- [ ] **Step 4: Connect signal in `pipes/configs/apps.py`**

```python
from django.apps import AppConfig


class ConfigsConfig(AppConfig):
    name = 'pipes.configs'
    verbose_name = 'Configs'

    def ready(self):
        import pipes.configs.signals  # noqa: F401
```

- [ ] **Step 5: Create `pipes/diagrams/signals.py`**

```python
from django.contrib.contenttypes.models import ContentType
from django.db.models.signals import post_save
from django.dispatch import receiver

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.diagrams.models import DiagramRecord


@receiver(post_save, sender=DiagramRecord)
def auto_create_admin_binding(sender, instance, created, **kwargs):
    if not created or not instance.created_by:
        return
    admin_role = AccessRole.objects.filter(name='Admin').first()
    if not admin_role:
        return
    ct = ContentType.objects.get_for_model(DiagramRecord)
    UserResourceBinding.objects.get_or_create(
        user=instance.created_by,
        content_type=ct,
        object_id=instance.pk,
        defaults={'role': admin_role},
    )
```

- [ ] **Step 6: Connect signal in `pipes/diagrams/apps.py`**

```python
from django.apps import AppConfig


class DiagramsConfig(AppConfig):
    name = 'pipes.diagrams'
    verbose_name = 'Diagrams'

    def ready(self):
        import pipes.diagrams.signals  # noqa: F401
```

- [ ] **Step 7: Run tests — expect pass**

```bash
docker compose exec app python manage.py test pipes.configs.tests.test_rbac --settings pipes.settings.local
```
Expected: 3 tests pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/configs/signals.py pipes/configs/apps.py pipes/diagrams/signals.py pipes/diagrams/apps.py pipes/configs/tests/test_rbac.py
git commit -m "feat(rbac): auto-create Admin UserResourceBinding on ConfigRecord and DiagramRecord creation"
```

---

## Task 6: Write deletion note when a Project is deleted

**Files:**
- Modify: `pipes/project/models.py`
- Create: `pipes/project/tests/test_deletion_note.py`

- [ ] **Step 1: Write failing tests**

Create `pipes/project/tests/test_deletion_note.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.configs.models import ConfigRecord
from pipes.origins.models import OriginRecord
from pipes.project.models import Project


class ProjectDeletionNoteTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='pass')
        self.config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        self.project = Project.objects.create(
            metadata={
                'name': 'proj1',
                'title': 'Project One',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            },
            created_by=self.user,
        )
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        OriginRecord.objects.create(
            source_content_type=ct_config,
            source_object_id=self.config.pk,
            target_content_type=ct_project,
            target_object_id=self.project.pk,
            created_by=self.user,
        )

    def test_deleting_project_writes_note_on_config_record(self):
        self.project.delete()
        self.config.refresh_from_db()
        self.assertIsNotNone(self.config.note)
        self.assertIn('proj1', self.config.note)

    def test_config_record_without_origin_record_unaffected_by_other_project_deletion(self):
        config2 = ConfigRecord.objects.create(name='cfg2', format='JSON', created_by=self.user)
        project2 = Project.objects.create(
            metadata={
                'name': 'proj2',
                'title': 'Project Two',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            },
            created_by=self.user,
        )
        project2.delete()
        config2.refresh_from_db()
        self.assertIsNone(config2.note)
```

- [ ] **Step 2: Run tests — expect failure**

```bash
docker compose exec app python manage.py test pipes.project.tests.test_deletion_note --settings pipes.settings.local
```
Expected: `AssertionError` — note remains None after deletion.

- [ ] **Step 3: Add `pre_delete` signal to `pipes/project/models.py`**

Add an import and a signal at the bottom of `pipes/project/models.py` (after the `Project` class):

```python
from django.contrib.contenttypes.models import ContentType
from django.db.models.signals import pre_delete
from django.dispatch import receiver


@receiver(pre_delete, sender=Project)
def write_deletion_note_on_source_records(sender, instance, **kwargs):
    from pipes.origins.models import OriginRecord

    ct_project = ContentType.objects.get_for_model(Project)
    origin_records = OriginRecord.objects.filter(
        target_content_type=ct_project,
        target_object_id=instance.pk,
    ).select_related('source_content_type')

    project_name = instance.metadata.get('name', f'project:{instance.pk}')
    from django.utils import timezone
    note = f"Ingested project '{project_name}' deleted on {timezone.now().date()}"

    for origin in origin_records:
        source_model = origin.source_content_type.model_class()
        if source_model and hasattr(source_model, 'note'):
            source_model.objects.filter(pk=origin.source_object_id).update(note=note)
```

- [ ] **Step 4: Run tests — expect pass**

```bash
docker compose exec app python manage.py test pipes.project.tests.test_deletion_note --settings pipes.settings.local
```
Expected: 2 tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/project/models.py pipes/project/tests/
git commit -m "feat(project): write deletion note on source records when Project is deleted"
```

---

## Task 7: Workspace config listing with two-phase access

**Files:**
- Create: `pipes/workspace/views/ConfigRecordListView.py`
- Create: `pipes/workspace/templates/config-list.html`
- Modify: `pipes/workspace/urls.py`
- Create: `pipes/workspace/tests/__init__.py`
- Create: `pipes/workspace/tests/test_config_list.py`

- [ ] **Step 1: Write failing tests**

Create `pipes/workspace/tests/__init__.py` — empty file.

Create `pipes/workspace/tests/test_config_list.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.configs.models import ConfigRecord
from pipes.origins.models import OriginRecord
from pipes.project.models import Project


class ConfigRecordListViewTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.owner = User.objects.create_user(username='owner', password='pass')
        self.viewer = User.objects.create_user(username='viewer', password='pass')
        self.outsider = User.objects.create_user(username='outsider', password='pass')

    def _make_config(self, user, status=ConfigRecord.Status.DRAFT):
        return ConfigRecord.objects.create(name='cfg', format='TOML', created_by=user, status=status)

    def _bind_user(self, user, obj, role_name):
        role = AccessRole.objects.get(name=role_name)
        ct = ContentType.objects.get_for_model(obj.__class__)
        UserResourceBinding.objects.get_or_create(
            user=user, content_type=ct, object_id=obj.pk, defaults={'role': role}
        )

    def test_explicit_binding_surfaces_record(self):
        config = self._make_config(self.owner)
        self._bind_user(self.viewer, config, 'Viewer')
        self.client.force_login(self.viewer)
        response = self.client.get(reverse('config_list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(config, response.context['config_records'])

    def test_no_binding_hides_record(self):
        config = self._make_config(self.owner)
        self.client.force_login(self.outsider)
        response = self.client.get(reverse('config_list'))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(config, response.context['config_records'])

    def test_inferred_access_via_origin_record_surfaces_submitted_config(self):
        config = self._make_config(self.owner, status=ConfigRecord.Status.SUBMITTED)
        project = Project.objects.create(
            metadata={
                'name': 'proj1', 'title': 'T',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
            },
            created_by=self.owner,
        )
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        ct_project = ContentType.objects.get_for_model(Project)
        OriginRecord.objects.create(
            source_content_type=ct_config, source_object_id=config.pk,
            target_content_type=ct_project, target_object_id=project.pk,
            created_by=self.owner,
        )
        self._bind_user(self.viewer, project, 'Viewer')
        self.client.force_login(self.viewer)
        response = self.client.get(reverse('config_list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(config, response.context['config_records'])

    def test_unauthenticated_redirects_to_login(self):
        response = self.client.get(reverse('config_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/account/login/', response['Location'])
```

- [ ] **Step 2: Run tests — expect failure (URL not found)**

```bash
docker compose exec app python manage.py test pipes.workspace.tests.test_config_list --settings pipes.settings.local
```
Expected: `NoReverseMatch` for `'config_list'`.

- [ ] **Step 3: Create `ConfigRecordListView`**

Create `pipes/workspace/views/ConfigRecordListView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import ListView

from pipes.access.models import UserResourceBinding
from pipes.configs.models import ConfigRecord
from pipes.origins.models import OriginRecord


class ConfigRecordListView(LoginRequiredMixin, ListView):
    model = ConfigRecord
    template_name = 'config-list.html'
    context_object_name = 'config_records'

    def get_queryset(self):
        user = self.request.user
        ct_config = ContentType.objects.get_for_model(ConfigRecord)

        # IDs from explicit UserResourceBinding on ConfigRecord
        explicit_ids = UserResourceBinding.objects.filter(
            user=user,
            content_type=ct_config,
        ).values_list('object_id', flat=True)

        # IDs inferred via OriginRecord → target resource the user can access
        inferred_ids = self._inferred_config_ids(user)

        return ConfigRecord.objects.filter(
            Q(pk__in=explicit_ids) | Q(pk__in=inferred_ids)
        ).distinct().order_by('-created_at')

    def _inferred_config_ids(self, user):
        """Find ConfigRecord PKs where user has Viewer+ access on the linked target resource."""
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        # Collect all (content_type_id, object_id) pairs the user has access to
        accessible_targets = UserResourceBinding.objects.filter(
            user=user,
        ).values_list('content_type_id', 'object_id')

        if not accessible_targets:
            return []

        conditions = Q()
        for ct_id, obj_id in accessible_targets:
            conditions |= Q(target_content_type_id=ct_id, target_object_id=obj_id)

        return OriginRecord.objects.filter(
            conditions,
            source_content_type=ct_config,
        ).values_list('source_object_id', flat=True)
```

- [ ] **Step 4: Create template**

Create `pipes/workspace/templates/config-list.html`:

```html
{% extends "base.html" %}

{% block content %}
<div class="container">
  <div class="d-flex justify-content-between align-items-center mb-4">
    <h1 class="h3">Config Records</h1>
    <a href="{% url 'configfile_create' %}" class="btn btn-success">New Config</a>
  </div>

  {% if config_records %}
  <table class="table k-table">
    <caption>Config Records</caption>
    <thead>
      <tr>
        <th scope="col">Name</th>
        <th scope="col">Format</th>
        <th scope="col">Status</th>
        <th scope="col">Created</th>
        <th scope="col">Created By</th>
      </tr>
    </thead>
    <tbody>
      {% for record in config_records %}
      <tr>
        <td>{{ record.name }}</td>
        <td>{{ record.format }}</td>
        <td>
          {% if record.status == 'SUBMITTED' %}
            <span class="badge" style="background-color:#7DA544;">Submitted</span>
          {% else %}
            <span class="badge bg-secondary">Draft</span>
          {% endif %}
        </td>
        <td>{{ record.created_at|date:"Y-m-d" }}</td>
        <td>{{ record.created_by|default:"—" }}</td>
      </tr>
      {% endfor %}
    </tbody>
  </table>
  {% else %}
  <p class="text-muted">No config records found.</p>
  {% endif %}
</div>
{% endblock %}
```

- [ ] **Step 5: Wire up URL**

Modify `pipes/workspace/urls.py` to add the config list route. First read the file to see what's there, then add:

```python
from pipes.workspace.views.ConfigRecordListView import ConfigRecordListView

# Add to urlpatterns:
path('workspace/config/', ConfigRecordListView.as_view(), name='config_list'),
```

- [ ] **Step 6: Export view from `__init__.py`**

Add to `pipes/workspace/views/__init__.py`:
```python
from .ConfigRecordListView import ConfigRecordListView
```

- [ ] **Step 7: Run tests — expect pass**

```bash
docker compose exec app python manage.py test pipes.workspace.tests.test_config_list --settings pipes.settings.local
```
Expected: 4 tests pass.

- [ ] **Step 8: Run full test suite**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```
Expected: all tests pass.

- [ ] **Step 9: Commit**

```bash
git add pipes/workspace/
git commit -m "feat(workspace): add config list view with two-phase access (explicit binding + inferred via OriginRecord)"
```

---

## Final check

After all tasks complete, verify the full test suite:

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```

All tests should pass. The following capabilities are now live:
- `OriginRecord` in `pipes/origins` — generic provenance link
- `ConfigRecord` and `DiagramRecord` — `status` + `note` fields, DRAFT/SUBMITTED state machine
- `ConfigSubmitAPI` at `POST /api/config/submit/` — fully atomic
- `ConfigValidateAPI` at `POST /api/config/validate/` — no side effects
- Auto `Admin` binding on `ConfigRecord` and `DiagramRecord` creation
- Deletion note written on source records when their target project is deleted
- Workspace listing at `/workspace/config/` — two-phase access
