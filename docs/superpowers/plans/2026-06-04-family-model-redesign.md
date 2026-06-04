# Family Model Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Redesign `pipes/family` models: rename `FamilyValidator` → `Family`, add `FamilyKind` model, rename `sync_validators` command → `sync_families`, and update all callers.

**Architecture:** `Family` replaces `FamilyValidator` with cleaner field names (`name`, `validator`, `display_name`, `version`). A new `FamilyKind` model stores per-kind labels and optional icon, linked to `Family` by string FK on `name`. `registry.json` gains a `kinds` array; `sync_families` populates both tables. All callers (`utils.py`, views, tests, admin) are updated to use the new model and `FamilyKind` queries.

**Tech Stack:** Django ORM, Django migrations, Python management commands, pytest via `docker compose exec app python manage.py test`

---

## File Structure

**Modified:**
- `pipes/family/models.py` — replace `FamilyValidator` with `Family` + new `FamilyKind`
- `pipes/family/admin.py` — register both `Family` and `FamilyKind`
- `pipes/family/utils.py` — update imports + add `get_kind_label()`
- `pipes/family/contrib/default/registry.json` — rename fields, add `kinds` array
- `pipes/family/contrib/ifact/registry.json` — same
- `pipes/family/tests/test_sync_validators.py` → renamed to `test_sync_families.py`
- `pipes/domain/views/EntityOverviewView.py` — update `_nav_items_for_family()`
- `pipes/domain/views/EntityAttributeListView.py` — update import + context
- `pipes/config/tests/test_submit_api.py` — update setUp
- `pipes/config/tests/test_submit_api_bindings.py` — update setUp
- `pipes/config/tests/test_validate_api.py` — update setUp

**Created:**
- `pipes/family/migrations/0004_family_redesign.py` — rename model, rename table, add FamilyKind
- `pipes/family/management/commands/sync_families.py` — new command
- `pipes/family/tests/test_sync_families.py` — new test file

**Deleted:**
- `pipes/family/management/commands/sync_validators.py`
- `pipes/family/tests/test_sync_validators.py`

---

### Task 1: Update models.py — replace FamilyValidator with Family + add FamilyKind

**Files:**
- Modify: `pipes/family/models.py`

**Background:** `FamilyValidator` currently has fields `family` (unique key), `display_name`, `python_path`, `is_builtin`, `version`, `entities` (JSONField). We replace it with `Family` (fields: `name`, `display_name`, `validator`, `version`) and add `FamilyKind` (fields: `family` FK, `kind`, `label`, `label_plural`, `icon`). The DB table for `Family` changes from `pipes_family_validators` → `pipes_families`. `FamilyKind` gets new table `pipes_family_kinds`. The `entities` JSONField is dropped entirely.

- [ ] **Step 1: Write the new models.py**

```python
# pipes/family/models.py
from django.db import models


class Family(models.Model):
    name         = models.CharField(max_length=100, unique=True)
    display_name = models.CharField(max_length=200, null=True, blank=True)
    validator    = models.CharField(max_length=200, null=True, blank=True)
    version      = models.CharField(max_length=50, null=True, blank=True)

    class Meta:
        verbose_name = 'Family'
        verbose_name_plural = 'Families'
        db_table = 'pipes_families'

    def __str__(self):
        return self.display_name or self.name


class FamilyKind(models.Model):
    family       = models.ForeignKey(Family, to_field='name', on_delete=models.CASCADE, related_name='kinds')
    kind         = models.CharField(max_length=100)
    label        = models.CharField(max_length=200, null=True, blank=True)
    label_plural = models.CharField(max_length=200, null=True, blank=True)
    icon         = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        unique_together = ('family', 'kind')
        verbose_name = 'Family Kind'
        verbose_name_plural = 'Family Kinds'
        db_table = 'pipes_family_kinds'

    def __str__(self):
        return f"{self.family_id} / {self.kind} ({self.label})"
```

- [ ] **Step 2: Generate the migration**

Run:
```bash
echo "y" | docker compose exec -T app python manage.py makemigrations family --name family_redesign --settings pipes.settings.local
```

Expected output: `pipes/family/migrations/0004_family_redesign.py` created with operations for rename model, rename table, remove `entities` field, add `FamilyKind`.

- [ ] **Step 3: Commit**

```bash
git add pipes/family/models.py pipes/family/migrations/0004_family_redesign.py
git commit -m "feat(family): replace FamilyValidator with Family + add FamilyKind model"
```

---

### Task 2: Update admin.py

**Files:**
- Modify: `pipes/family/admin.py`

- [ ] **Step 1: Write the new admin.py**

```python
# pipes/family/admin.py
from django.contrib import admin
from .models import Family, FamilyKind


@admin.register(Family)
class FamilyAdmin(admin.ModelAdmin):
    list_display = ['name', 'display_name', 'version']


@admin.register(FamilyKind)
class FamilyKindAdmin(admin.ModelAdmin):
    list_display = ['family', 'kind', 'label', 'label_plural', 'icon']
    list_filter = ['family']
```

- [ ] **Step 2: Verify Django starts without errors**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 3: Commit**

```bash
git add pipes/family/admin.py
git commit -m "feat(family): update admin for Family and FamilyKind"
```

---

### Task 3: Update registry.json files

**Files:**
- Modify: `pipes/family/contrib/default/registry.json`
- Modify: `pipes/family/contrib/ifact/registry.json`

**Background:** Field `family` → `name`, `python_path` → `validator`, remove `is_builtin`, replace `entities` array with `kinds` array. Each kind entry has `kind`, `label`, `label_plural` — no `icon`, no `attrs`.

- [ ] **Step 1: Write default/registry.json**

```json
{
  "name": "default",
  "display_name": "Default",
  "validator": "pipes.family.contrib.default.validators.DefaultValidator",
  "version": "1.0.0",
  "kinds": [
    {"kind": "project",   "label": "Project",   "label_plural": "Projects"},
    {"kind": "phase",     "label": "Phase",     "label_plural": "Phases"},
    {"kind": "model",     "label": "Model",     "label_plural": "Models"},
    {"kind": "model_run", "label": "Model Run", "label_plural": "Model Runs"},
    {"kind": "dataset",   "label": "Dataset",   "label_plural": "Datasets"},
    {"kind": "task",      "label": "Task",      "label_plural": "Tasks"}
  ]
}
```

- [ ] **Step 2: Write ifact/registry.json**

```json
{
  "name": "ifact",
  "display_name": "IFACT",
  "validator": "pipes.family.contrib.ifact.validators.IfactValidator",
  "version": "0.1.0",
  "kinds": [
    {"kind": "project",  "label": "Use Case", "label_plural": "Use Cases"},
    {"kind": "model",    "label": "Tool",     "label_plural": "Tools"},
    {"kind": "dataset",  "label": "Dataset",  "label_plural": "Datasets"}
  ]
}
```

- [ ] **Step 3: Commit**

```bash
git add pipes/family/contrib/default/registry.json pipes/family/contrib/ifact/registry.json
git commit -m "feat(family): update registry.json — rename fields, replace entities with kinds"
```

---

### Task 4: Add sync_families management command + delete sync_validators

**Files:**
- Create: `pipes/family/management/commands/sync_families.py`
- Delete: `pipes/family/management/commands/sync_validators.py`

- [ ] **Step 1: Write the failing test first**

Create `pipes/family/tests/test_sync_families.py`:

```python
# pipes/family/tests/test_sync_families.py
from django.test import TestCase
from django.core.management import call_command
from pipes.family.models import Family, FamilyKind


class SyncFamiliesTest(TestCase):

    def test_sync_creates_default_family(self):
        call_command('sync_families')
        family = Family.objects.filter(name='default').first()
        self.assertIsNotNone(family)
        self.assertEqual(family.display_name, 'Default')
        self.assertIsNotNone(family.validator)

    def test_sync_creates_default_kinds(self):
        call_command('sync_families')
        kinds = list(FamilyKind.objects.filter(family='default').values_list('kind', flat=True))
        self.assertIn('project', kinds)
        self.assertIn('phase', kinds)
        self.assertIn('model', kinds)

    def test_sync_creates_ifact_family(self):
        call_command('sync_families')
        family = Family.objects.filter(name='ifact').first()
        self.assertIsNotNone(family)
        self.assertFalse(family.display_name == '')

    def test_sync_creates_ifact_kinds(self):
        call_command('sync_families')
        kinds = list(FamilyKind.objects.filter(family='ifact').values_list('kind', flat=True))
        self.assertIn('project', kinds)
        self.assertIn('model', kinds)

    def test_sync_is_idempotent(self):
        call_command('sync_families')
        call_command('sync_families')
        self.assertEqual(Family.objects.count(), 2)
        self.assertEqual(FamilyKind.objects.filter(family='default').count(), 6)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_sync_families --settings pipes.settings.local 2>&1 | tail -10
```

Expected: `CommandError: Unknown command: 'sync_families'`

- [ ] **Step 3: Write sync_families command**

```python
# pipes/family/management/commands/sync_families.py
import json
import os

from django.core.management.base import BaseCommand

from pipes.family.models import Family, FamilyKind


class Command(BaseCommand):
    help = 'Sync Family and FamilyKind rows from registry.json files'

    def handle(self, *args, **options):
        contrib_dir = os.path.join(
            os.path.dirname(          # pipes/family/
                os.path.dirname(      # pipes/family/management/
                    os.path.dirname(  # pipes/family/management/commands/
                        os.path.abspath(__file__)
                    )
                )
            ),
            'contrib',
        )
        for entry_name in sorted(os.listdir(contrib_dir)):
            entry_path = os.path.join(contrib_dir, entry_name)
            json_path = os.path.join(entry_path, 'registry.json')
            if not os.path.isdir(entry_path) or not os.path.isfile(json_path):
                continue
            with open(json_path) as f:
                try:
                    data = json.load(f)
                except json.JSONDecodeError:
                    self.stdout.write(f"  skipped (invalid JSON): {entry_name}")
                    continue
            if 'name' not in data:
                continue
            family, _ = Family.objects.update_or_create(
                name=data['name'],
                defaults={
                    'display_name': data.get('display_name') or '',
                    'validator':    data.get('validator') or '',
                    'version':      data.get('version') or '',
                },
            )
            for kind_data in data.get('kinds', []):
                FamilyKind.objects.update_or_create(
                    family=family,
                    kind=kind_data['kind'],
                    defaults={
                        'label':        kind_data.get('label') or '',
                        'label_plural': kind_data.get('label_plural') or '',
                    },
                )
            self.stdout.write(f"  synced: {data['name']}")
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_sync_families --settings pipes.settings.local 2>&1 | tail -10
```

Expected: `OK` with 5 tests passing.

- [ ] **Step 5: Delete old command**

```bash
rm pipes/family/management/commands/sync_validators.py
rm pipes/family/tests/test_sync_validators.py
```

- [ ] **Step 6: Commit**

```bash
git add pipes/family/management/commands/sync_families.py pipes/family/tests/test_sync_families.py
git rm pipes/family/management/commands/sync_validators.py pipes/family/tests/test_sync_validators.py
git commit -m "feat(family): add sync_families command, remove sync_validators"
```

---

### Task 5: Update utils.py

**Files:**
- Modify: `pipes/family/utils.py`

**Background:** `get_validator_class()` currently reads `FamilyValidator.python_path`. It now reads `Family.validator`. Add new `get_kind_label()` helper that queries `FamilyKind`.

- [ ] **Step 1: Write the new utils.py**

```python
# pipes/family/utils.py
import importlib

from pipes.family.models import Family, FamilyKind


def get_validator_class(family):
    entry = Family.objects.get(name=family)
    module_path, class_name = entry.validator.rsplit('.', 1)
    return getattr(importlib.import_module(module_path), class_name)


def get_kind_label(family, kind, plural=False):
    obj = FamilyKind.objects.filter(family=family, kind=kind).first()
    if not obj:
        return kind.replace('_', ' ').title()
    return obj.label_plural if plural and obj.label_plural else obj.label
```

- [ ] **Step 2: Verify Django check passes**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 3: Commit**

```bash
git add pipes/family/utils.py
git commit -m "feat(family): update utils — use Family.validator, add get_kind_label()"
```

---

### Task 6: Update domain views

**Files:**
- Modify: `pipes/domain/views/EntityOverviewView.py`
- Modify: `pipes/domain/views/EntityAttributeListView.py`

**Background:** Both views import `FamilyValidator` and use `validator_entry.entities` (the old JSONField). Replace with `Family` + `FamilyKind` queries. `_nav_items_for_family()` now queries `FamilyKind.objects.filter(family=family)` instead of iterating `entities` JSON.

- [ ] **Step 1: Update EntityOverviewView.py**

Replace the import and `_nav_items_for_family` function:

```python
# pipes/domain/views/EntityOverviewView.py
# Change import line:
from pipes.family.models import FamilyKind

# Replace _nav_items_for_family():
def _nav_items_for_family(family):
    nav_items = []
    for fk in FamilyKind.objects.filter(family=family):
        nav_items.append({
            'family':       family,
            'kind':         fk.kind,
            'label':        fk.label or fk.kind,
            'label_plural': fk.label_plural or fk.label or fk.kind,
            'icon':         fk.icon or '',
            'attrs':        [],
        })
    return nav_items
```

- [ ] **Step 2: Update EntityAttributeListView.py**

Replace the `FamilyValidator` import and `ctx['validator_entry']` line:

```python
# pipes/domain/views/EntityAttributeListView.py
# Change import line:
from pipes.family.models import Family

# Replace ctx['validator_entry'] line:
ctx['family_obj'] = Family.objects.filter(name=family).first()
```

Also update the template reference if `validator_entry` is used in `entity-attribute-list.html` — check that template and rename to `family_obj`.

- [ ] **Step 3: Check for validator_entry in templates**

```bash
grep -rn "validator_entry" pipes/pipes --include="*.html"
```

If found, replace `validator_entry` with `family_obj` in those templates.

- [ ] **Step 4: Run full test suite**

```bash
docker compose exec app python manage.py test pipes.domain pipes.family pipes.config --settings pipes.settings.local 2>&1 | tail -20
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/domain/views/EntityOverviewView.py pipes/domain/views/EntityAttributeListView.py
git commit -m "feat(family): update domain views to use Family + FamilyKind"
```

---

### Task 7: Update config test setUp methods

**Files:**
- Modify: `pipes/config/tests/test_submit_api.py`
- Modify: `pipes/config/tests/test_submit_api_bindings.py`
- Modify: `pipes/config/tests/test_validate_api.py`

**Background:** Each test's `setUp` calls `FamilyValidator.objects.get_or_create(family='default', defaults={...})`. Replace with `Family.objects.get_or_create(name='default', defaults={...})`.

- [ ] **Step 1: Update test_submit_api.py setUp**

```python
# pipes/config/tests/test_submit_api.py
# Change import:
from pipes.family.models import Family

# Change setUp get_or_create call:
Family.objects.get_or_create(
    name='default',
    defaults={
        'display_name': 'Default',
        'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
    }
)
```

- [ ] **Step 2: Update test_submit_api_bindings.py setUp**

```python
# pipes/config/tests/test_submit_api_bindings.py
# Change import:
from pipes.family.models import Family

# Change setUp get_or_create call:
Family.objects.get_or_create(
    name='default',
    defaults={
        'display_name': 'Default',
        'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
    }
)
```

- [ ] **Step 3: Update test_validate_api.py setUp**

```python
# pipes/config/tests/test_validate_api.py
# Change import:
from pipes.family.models import Family

# Change setUp get_or_create call:
Family.objects.get_or_create(
    name='default',
    defaults={
        'display_name': 'Default',
        'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
    }
)
```

- [ ] **Step 4: Run config tests**

```bash
docker compose exec app python manage.py test pipes.config --settings pipes.settings.local 2>&1 | tail -20
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/config/tests/test_submit_api.py pipes/config/tests/test_submit_api_bindings.py pipes/config/tests/test_validate_api.py
git commit -m "fix(config): update test setUp to use Family model"
```

---

### Task 8: Update CLAUDE.md

**Files:**
- Modify: `CLAUDE.md`

- [ ] **Step 1: Update all references**

Replace in CLAUDE.md:
- `FamilyValidator` → `Family`
- `sync_validators` → `sync_families`
- `ValidatorEntry` → `Family` (any remaining)
- Update the `family` app description to mention `FamilyKind`

- [ ] **Step 2: Run full test suite to confirm nothing broken**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local 2>&1 | tail -20
```

Expected: all tests pass.

- [ ] **Step 3: Commit**

```bash
git add CLAUDE.md
git commit -m "docs: update CLAUDE.md — Family model redesign, sync_families"
```
