# Catalog / MyProject Separation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace `ConfigRecord.scope` with `is_catalog`, implement `CatalogEntry` model, refactor `DefaultValidator` to dispatch on `kind` instead of `type`, and wire catalog submit path to create `CatalogEntry`.

**Architecture:** `ConfigRecord.is_catalog` (bool) is set at creation time from the URL section — no section name string ever enters the DB. `CatalogEntry` links an `Entity` to the specific `EntityVersion` that was published. `DefaultValidator` receives `(data, kind)` and dispatches to the right Pydantic schema; all `type=catalog` / `is_catalog` validator logic is removed.

**Tech Stack:** Django 6, PostgreSQL, Pydantic v2, pytest via `docker compose exec app python manage.py test`

---

## File Map

| File | Change |
|------|--------|
| `pipes/config/models.py` | Remove `Scope`, add `is_catalog = BooleanField` |
| `pipes/config/migrations/0003_config_record_replace_scope_with_is_catalog.py` | New migration |
| `pipes/catalog/models.py` | Implement `CatalogEntry` |
| `pipes/catalog/migrations/0001_initial.py` | New migration |
| `pipes/family/contrib/default/validators/DefaultValidator.py` | Dispatch on `kind`, remove `type`/`is_catalog` |
| `pipes/family/contrib/default/validators/__init__.py` | No change needed |
| `pipes/family/tests/test_default_validator.py` | Update tests to new signature |
| `pipes/config/tests/test_validator.py` | Update tests to new signature |
| `pipes/config/views/ConfigRecordListView.py` | Filter by `is_catalog` |
| `pipes/config/views/ConfigRecordCreateView.py` | Set `is_catalog` on create; catalog submit path |
| `pipes/config/apis/ConfigSubmitAPI.py` | Remove `validator.is_catalog` branch |

---

## Task 1: Replace `scope` with `is_catalog` on `ConfigRecord`

**Files:**
- Modify: `pipes/config/models.py`
- Create: `pipes/config/migrations/0003_config_record_replace_scope_with_is_catalog.py`

- [ ] **Step 1: Update `ConfigRecord` model**

Replace the `Scope` inner class and `scope` field with `is_catalog`:

```python
# pipes/config/models.py
from django.contrib.auth.models import User
from django.db import models


class ConfigRecord(models.Model):

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        VALIDATED = 'VALIDATED', 'Validated'
        SUBMITTED = 'SUBMITTED', 'Submitted'

    name = models.CharField(verbose_name='Name', max_length=255, unique=True)
    data = models.TextField(verbose_name='Data', null=True, blank=True)
    format = models.CharField(
        verbose_name='Format',
        max_length=10,
        choices=[('TOML', 'TOML'), ('JSON', 'JSON'), ('YAML', 'YAML')],
    )
    family = models.CharField(
        verbose_name='Family',
        max_length=100,
        default='default',
    )
    status = models.CharField(
        verbose_name='Status',
        max_length=10,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    is_catalog = models.BooleanField(
        verbose_name='Is Catalog',
        default=False,
    )
    note = models.TextField(verbose_name='Note', null=True, blank=True)
    entities = models.ManyToManyField(
        'domain.Entity',
        blank=True,
        verbose_name='Entities',
        related_name='config_records',
    )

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

- [ ] **Step 2: Generate migration**

```bash
docker compose exec app python manage.py makemigrations config \
  --name config_record_replace_scope_with_is_catalog \
  --settings pipes.settings.local
```

Expected: creates `pipes/config/migrations/0003_config_record_replace_scope_with_is_catalog.py`

- [ ] **Step 3: Apply migration**

```bash
docker compose exec app python manage.py migrate --settings pipes.settings.local
```

Expected: `Applying config.0003_config_record_replace_scope_with_is_catalog... OK`

- [ ] **Step 4: Run system check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 5: Commit**

```bash
git add pipes/config/models.py pipes/config/migrations/
git commit -m "feat(config): replace scope CharField with is_catalog BooleanField"
```

---

## Task 2: Implement `CatalogEntry` model

**Files:**
- Modify: `pipes/catalog/models.py`
- Create: `pipes/catalog/migrations/0001_initial.py` (via makemigrations)

- [ ] **Step 1: Implement `CatalogEntry`**

```python
# pipes/catalog/models.py
from django.contrib.auth.models import User
from django.db import models


class CatalogEntry(models.Model):
    entity = models.ForeignKey(
        'domain.Entity',
        on_delete=models.CASCADE,
        related_name='catalog_entries',
        verbose_name='Entity',
    )
    entity_version = models.ForeignKey(
        'domain.EntityVersion',
        on_delete=models.PROTECT,
        related_name='catalog_entries',
        verbose_name='Entity Version',
    )
    catalog_version = models.PositiveIntegerField(verbose_name='Catalog Version')
    published_at = models.DateTimeField(auto_now_add=True, verbose_name='Published At')
    published_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Published By',
    )
    note = models.TextField(blank=True, verbose_name='Note')

    class Meta:
        verbose_name = 'Catalog Entry'
        verbose_name_plural = 'Catalog Entries'
        db_table = 'pipes_catalog_entries'
        unique_together = [('entity', 'catalog_version')]
        ordering = ['entity', '-catalog_version']

    def __str__(self):
        return f"{self.entity} (catalog v{self.catalog_version})"
```

- [ ] **Step 2: Generate migration**

```bash
docker compose exec app python manage.py makemigrations catalog \
  --settings pipes.settings.local
```

Expected: creates `pipes/catalog/migrations/0001_initial.py`

- [ ] **Step 3: Apply migration**

```bash
docker compose exec app python manage.py migrate --settings pipes.settings.local
```

Expected: `Applying catalog.0001_initial... OK`

- [ ] **Step 4: Run system check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/models.py pipes/catalog/migrations/
git commit -m "feat(catalog): implement CatalogEntry model"
```

---

## Task 3: Refactor `DefaultValidator` to dispatch on `kind`

**Files:**
- Modify: `pipes/family/contrib/default/validators/DefaultValidator.py`
- Modify: `pipes/family/tests/test_default_validator.py`
- Modify: `pipes/config/tests/test_validator.py`

The validator currently receives `(data)` and uses `data['type']` to dispatch. It will now receive `(data, kind)` and dispatch on `kind`. The `type` field, `is_catalog`, and `_validate_catalog` are removed. `is_append_mode` and `project_id` remain (used by the project kind).

- [ ] **Step 1: Write new failing tests for `DefaultValidator`**

Replace the contents of `pipes/family/tests/test_default_validator.py`:

```python
from django.test import TestCase

from pipes.family.contrib.default.validators import DefaultValidator


VALID_PROJECT_DATA = {
    'project': {
        'name': 'testproj',
        'title': 'Test Project',
        'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
        'scheduled_start': '2024-01-01',
        'scheduled_end': '2024-12-31',
    }
}


class DefaultValidatorProjectTest(TestCase):

    def test_valid_project_passes(self):
        v = DefaultValidator(VALID_PROJECT_DATA, kind='project')
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertIsNotNone(v.project)
        self.assertEqual(v.project.name, 'testproj')

    def test_missing_project_section_fails(self):
        v = DefaultValidator({}, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('project' in e for e in v.errors))

    def test_date_range_start_after_end_fails(self):
        data = {
            'project': {
                'name': 'proj',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-12-31',
                'scheduled_end': '2024-01-01',
            }
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('scheduled_start' in e for e in v.errors))

    def test_project_id_sets_append_mode(self):
        data = dict(VALID_PROJECT_DATA)
        data['project_id'] = 'P-001'
        v = DefaultValidator(data, kind='project')
        v.validate()
        self.assertTrue(v.is_append_mode)
        self.assertEqual(v.project_id, 'P-001')

    def test_invalid_project_section_errors_are_strings(self):
        data = {
            'project': {
                'name': '',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertGreater(len(v.errors), 0)
        for e in v.errors:
            self.assertIsInstance(e, str)


class DefaultValidatorUnknownKindTest(TestCase):

    def test_unknown_kind_fails(self):
        v = DefaultValidator({}, kind='unknown_kind')
        self.assertFalse(v.validate())
        self.assertTrue(any('kind' in e for e in v.errors))
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator \
  --settings pipes.settings.local 2>&1 | tail -20
```

Expected: FAIL — `TypeError` because `DefaultValidator` still takes 1 positional arg.

- [ ] **Step 3: Rewrite `DefaultValidator`**

```python
# pipes/family/contrib/default/validators/DefaultValidator.py
from typing import Any, Dict, List, Optional

from pydantic import ValidationError

from pipes.family.contrib.default.schemas import ProjectSchemaV1


class DefaultValidator:

    def __init__(self, data: Dict[str, Any], kind: str):
        self.data = data
        self.kind = kind
        self.errors: List[str] = []

        self.project: Optional[ProjectSchemaV1] = None
        self.project_id: Optional[str] = None
        self.is_append_mode: bool = False

    def validate(self) -> bool:
        self.errors.clear()
        if self.kind == 'project':
            return self._validate_project()
        self.errors.append(f"Unsupported kind '{self.kind}' for default family.")
        return False

    def _validate_project(self) -> bool:
        project_data = self.data.get('project')
        if not project_data:
            self.errors.append("'project' section is required for kind 'project'.")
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
```

- [ ] **Step 4: Run new tests to confirm they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator \
  --settings pipes.settings.local 2>&1 | tail -20
```

Expected: `OK` — all tests pass.

- [ ] **Step 5: Update `pipes/config/tests/test_validator.py`**

Replace the file contents — remove all `type` field and `is_catalog` references:

```python
from django.test import TestCase

from pipes.family.contrib.default.validators import DefaultValidator


class DefaultValidatorViaConfigTest(TestCase):

    def test_valid_project_passes(self):
        data = {
            'project': {
                'name': 'proj1',
                'title': 'Project One',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = DefaultValidator(data, kind='project')
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertIsNotNone(v.project)

    def test_project_with_project_id_sets_append_mode(self):
        data = {
            'project_id': 'P-001',
            'project': {
                'name': 'proj1',
                'title': 'Project One',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = DefaultValidator(data, kind='project')
        v.validate()
        self.assertTrue(v.is_append_mode)
        self.assertEqual(v.project_id, 'P-001')

    def test_missing_project_section_fails(self):
        v = DefaultValidator({}, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('project' in str(e) for e in v.errors))

    def test_invalid_project_section_surfaces_errors(self):
        data = {
            'project': {
                'name': '',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'username': 'ab'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertGreater(len(v.errors), 0)
        for error in v.errors:
            self.assertIsInstance(error, str)
```

- [ ] **Step 6: Run config validator tests**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_validator \
  --settings pipes.settings.local 2>&1 | tail -20
```

Expected: `OK`

- [ ] **Step 7: Commit**

```bash
git add pipes/family/contrib/default/validators/DefaultValidator.py \
        pipes/family/tests/test_default_validator.py \
        pipes/config/tests/test_validator.py
git commit -m "refactor(validator): DefaultValidator dispatches on kind, removes type/is_catalog"
```

---

## Task 4: Update call sites for `DefaultValidator(data, kind)`

**Files:**
- Modify: `pipes/config/views/ConfigRecordCreateView.py`
- Modify: `pipes/config/apis/ConfigSubmitAPI.py`

Both files currently call `ValidatorClass(data)` — must be updated to `ValidatorClass(data, kind)`. The `kind` for MyProject configs is always `'project'` for now (only project creation is implemented in the web flow). The API call site also removes the `validator.is_catalog` branch.

- [ ] **Step 1: Update `ConfigRecordCreateView`**

In `pipes/config/views/ConfigRecordCreateView.py`, find the two places that call `ValidatorClass(data)` and change `kind` to come from the existing `existing_record.family` logic. Since only `kind='project'` is supported in the current view, pass `kind='project'` explicitly. Also update the `if action == 'submit' and not validator.is_catalog:` guard by removing the `is_catalog` check entirely — the catalog submit path will be handled separately in Task 5.

Find this pattern (appears twice, once in the `save` branch and once in the `submit` branch):

```python
family = existing_record.family if existing_record else 'default'
ValidatorClass = get_validator_class(family)
validator = ValidatorClass(data)
```

Replace both occurrences with:

```python
family = existing_record.family if existing_record else 'default'
ValidatorClass = get_validator_class(family)
validator = ValidatorClass(data, kind='project')
```

Also find:
```python
if action == 'submit' and not validator.is_catalog:
```
Replace with:
```python
if action == 'submit':
```

- [ ] **Step 2: Update `ConfigSubmitAPI`**

In `pipes/config/apis/ConfigSubmitAPI.py`, replace:

```python
ValidatorClass = get_validator_class('default')
validator = ValidatorClass(data)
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
```

With:

```python
ValidatorClass = get_validator_class('default')
validator = ValidatorClass(data, kind='project')
if not validator.validate():
    return Response({'errors': validator.errors}, status=status.HTTP_400_BAD_REQUEST)

if validator.is_append_mode:
    return Response(
        {'errors': ['Append mode (project_id) is not yet implemented.']},
        status=status.HTTP_400_BAD_REQUEST,
    )
```

- [ ] **Step 3: Run system check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 4: Run all config and family tests**

```bash
docker compose exec app python manage.py test pipes.config pipes.family \
  --settings pipes.settings.local 2>&1 | tail -20
```

Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add pipes/config/views/ConfigRecordCreateView.py \
        pipes/config/apis/ConfigSubmitAPI.py
git commit -m "fix(config): update DefaultValidator call sites to pass kind='project'"
```

---

## Task 5: Set `is_catalog` on `ConfigRecord` creation and filter list view

**Files:**
- Modify: `pipes/config/views/ConfigRecordCreateView.py`
- Modify: `pipes/config/views/ConfigRecordListView.py`

- [ ] **Step 1: Set `is_catalog` on create in `ConfigRecordCreateView`**

Find the two `ConfigRecord.objects.create(...)` calls in the view (one in the `save` branch, one in the `submit` branch). In both, replace the `scope=...` argument with `is_catalog=(section == 'catalog')`.

Save branch — replace:
```python
config_record = ConfigRecord.objects.create(
    name=name,
    data=content,
    format=fmt,
    status=new_status,
    scope=ConfigRecord.Scope(section) if section in ConfigRecord.Scope.values else ConfigRecord.Scope.MYSPACE,
    created_by=request.user,
    updated_by=request.user,
)
```
With:
```python
config_record = ConfigRecord.objects.create(
    name=name,
    data=content,
    format=fmt,
    status=new_status,
    is_catalog=(section == 'catalog'),
    created_by=request.user,
    updated_by=request.user,
)
```

Submit branch — replace:
```python
config_record = existing_record or ConfigRecord.objects.create(
    name=name,
    data=content,
    format=fmt,
    status=ConfigRecord.Status.DRAFT,
    scope=ConfigRecord.Scope(section) if section in ConfigRecord.Scope.values else ConfigRecord.Scope.MYSPACE,
    created_by=request.user,
    updated_by=request.user,
)
```
With:
```python
config_record = existing_record or ConfigRecord.objects.create(
    name=name,
    data=content,
    format=fmt,
    status=ConfigRecord.Status.DRAFT,
    is_catalog=(section == 'catalog'),
    created_by=request.user,
    updated_by=request.user,
)
```

- [ ] **Step 2: Update `ConfigRecordListView.get_queryset`**

Replace the entire `get_queryset` method in `pipes/config/views/ConfigRecordListView.py`:

```python
def get_queryset(self):
    user = self.request.user
    section = _section_from_request(self.request)
    is_catalog = (section == 'catalog')
    ct_config = ContentType.objects.get_for_model(ConfigRecord)

    accessible_ids = UserResourceBinding.objects.filter(
        user=user,
        content_type=ct_config,
    ).values_list('object_id', flat=True)

    return ConfigRecord.objects.filter(
        pk__in=accessible_ids,
        is_catalog=is_catalog,
    ).distinct().order_by('-created_at')
```

- [ ] **Step 3: Run system check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 4: Run all tests**

```bash
docker compose exec app python manage.py test pipes.config pipes.family \
  --settings pipes.settings.local 2>&1 | tail -20
```

Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add pipes/config/views/ConfigRecordCreateView.py \
        pipes/config/views/ConfigRecordListView.py
git commit -m "feat(config): set is_catalog from section on create; filter list by is_catalog"
```

---

## Task 6: Catalog submit path — create `CatalogEntry` on catalog config submit

**Files:**
- Modify: `pipes/config/views/ConfigRecordCreateView.py`

When `is_catalog=True` and `action == 'submit'`, the submit path must additionally create a `CatalogEntry` for the entity that was just created.

- [ ] **Step 1: Add `CatalogEntry` import to `ConfigRecordCreateView`**

At the top of `pipes/config/views/ConfigRecordCreateView.py`, add:

```python
from pipes.catalog.models import CatalogEntry
```

- [ ] **Step 2: Add `CatalogEntry` creation in the submit path**

In the submit branch, find the block that creates the entity and saves the config record. It currently ends with:

```python
config_record.status = ConfigRecord.Status.SUBMITTED
config_record.save(update_fields=['status'])
messages.success(request, 'Config submitted and entity created successfully.')
return redirect(_create_url(section, config_record.pk))
```

Replace with:

```python
config_record.status = ConfigRecord.Status.SUBMITTED
config_record.save(update_fields=['status'])

if config_record.is_catalog:
    CatalogEntry.objects.create(
        entity=entity,
        entity_version=EntityVersion.objects.get(entity=entity, is_current=True),
        catalog_version=1,
        published_by=request.user,
    )

messages.success(request, 'Config submitted and entity created successfully.')
return redirect(_create_url(section, config_record.pk))
```

- [ ] **Step 3: Run system check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 4: Run all tests**

```bash
docker compose exec app python manage.py test pipes.config pipes.family pipes.catalog \
  --settings pipes.settings.local 2>&1 | tail -20
```

Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add pipes/config/views/ConfigRecordCreateView.py
git commit -m "feat(catalog): create CatalogEntry on catalog config submit"
```

---

## Task 7: Final verification

- [ ] **Step 1: Run full test suite**

```bash
docker compose exec app python manage.py test \
  --settings pipes.settings.local 2>&1 | tail -30
```

Expected: `OK` — no failures.

- [ ] **Step 2: Smoke-test MyProject config creation**

Visit `http://localhost:8000/myproject/configs/create/`. Create a config with:

```toml
[project]
name = "smoke-test"
title = "Smoke Test Project"
scheduled_start = "2026-01-01"
scheduled_end = "2026-12-31"

[project.owner]
first_name = "Test"
last_name = "User"
email = "test@example.com"
username = "testuser"
```

Save → confirm `VALIDATED`. Submit → confirm `SUBMITTED`. Check that the record appears at `/myproject/configs/` and does NOT appear at `/catalog/configs/`.

- [ ] **Step 3: Smoke-test Catalog config creation**

Visit `http://localhost:8000/catalog/configs/create/`. Create the same config (with a different name). Submit → confirm `SUBMITTED`. Check that the record appears at `/catalog/configs/` and does NOT appear at `/myproject/configs/`. Verify a `CatalogEntry` row was created (use Django shell):

```bash
docker compose exec app python manage.py shell --settings pipes.settings.local
```
```python
from pipes.catalog.models import CatalogEntry
print(CatalogEntry.objects.all())
```

Expected: one `CatalogEntry` row for the submitted entity.
