# Validator Design Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor `DefaultValidator` into a fail-fast orchestrator with per-kind sub-validators, two-layer validation (Pydantic then domain rules), and cross-kind date containment checks, as specified in ADR 0008.

**Architecture:** `DefaultValidator` orchestrates sequencing and owns cross-kind rules. Each kind (`project`, `project_run`, `model`, `team`) has its own sub-validator extending `BaseValidator`. `BaseValidator` is updated to rename `CHECK_PREFIX` → `VALIDATE_PREFIX`, add `context` parameter, and rename `self.object` → `self.instance`. Results accumulate in `validated_data` dict on `DefaultValidator`.

**Tech Stack:** Python 3.12, Pydantic v2, Django 5.x, pytest via `docker compose exec app python manage.py test --settings pipes.settings.local`

---

## File Map

| Action | File | Responsibility |
|--------|------|---------------|
| Modify | `pipes/family/common/validators.py` | Rename `CHECK_PREFIX`→`VALIDATE_PREFIX`, add `context`, rename `self.object`→`self.instance` |
| Create | `pipes/family/contrib/default/validators/ProjectValidator.py` | Pydantic + intra-kind rules for `project` |
| Create | `pipes/family/contrib/default/validators/ProjectRunValidator.py` | Pydantic + intra-kind rules for `project_run` |
| Create | `pipes/family/contrib/default/validators/ModelValidator.py` | Pydantic + intra-kind rules for `model` |
| Create | `pipes/family/contrib/default/validators/TeamValidator.py` | Pydantic + intra-kind rules for `team` |
| Modify | `pipes/family/contrib/default/validators/DefaultValidator.py` | Orchestrator with `validated_data`, `operation_mode`, cross-kind rules |
| Modify | `pipes/family/contrib/default/validators/__init__.py` | Export all sub-validators |
| Modify | `pipes/config/apis/ConfigSubmitAPI.py` | Use `validated_data['project']` instead of `validator.project` |
| Modify | `pipes/config/apis/ConfigValidateAPI.py` | No logic change; works as-is after refactor |
| Modify | `pipes/family/tests/test_default_validator.py` | Update existing tests + add new multi-kind tests |
| Modify | `pipes/config/tests/test_submit_api.py` | Update `entity_id` assertion to match multi-entity response |

---

## Task 1: Update BaseValidator

**Files:**
- Modify: `pipes/family/common/validators.py`

- [ ] **Step 1: Write failing tests for BaseValidator changes**

Add to a new test file `pipes/family/tests/test_base_validator.py`:

```python
from django.test import TestCase
from pydantic import BaseModel, Field
from pipes.family.common.validators import BaseValidator


class SimpleSchema(BaseModel):
    name: str = Field(min_length=1)
    value: int


class ConcreteValidator(BaseValidator):
    SCHEMA_CLASS = SimpleSchema

    def _validate_value_positive(self):
        if self.instance.value <= 0:
            self._add_error('value', 'Value must be positive.')


class BaseValidatorTest(TestCase):

    def test_validate_prefix_constant(self):
        self.assertEqual(ConcreteValidator.VALIDATE_PREFIX, '_validate_')

    def test_valid_data_passes(self):
        v = ConcreteValidator({'name': 'test', 'value': 1})
        self.assertTrue(v.validate())
        self.assertIsNotNone(v.instance)
        self.assertEqual(v.instance.name, 'test')

    def test_instance_populated_on_success(self):
        v = ConcreteValidator({'name': 'test', 'value': 5})
        v.validate()
        self.assertIsInstance(v.instance, SimpleSchema)

    def test_context_defaults_to_empty_dict(self):
        v = ConcreteValidator({'name': 'test', 'value': 1})
        self.assertEqual(v.context, {})

    def test_context_passed_in(self):
        v = ConcreteValidator({'name': 'test', 'value': 1}, context={'parent': 'x'})
        self.assertEqual(v.context['parent'], 'x')

    def test_pydantic_error_stops_validate_methods(self):
        v = ConcreteValidator({'name': '', 'value': 1})
        result = v.validate()
        self.assertFalse(result)
        self.assertGreater(len(v.errors), 0)

    def test_validate_method_adds_error(self):
        v = ConcreteValidator({'name': 'test', 'value': -1})
        result = v.validate()
        self.assertFalse(result)
        self.assertTrue(any('value' in str(e) for e in v.errors))

    def test_no_schema_class_raises(self):
        class BadValidator(BaseValidator):
            pass
        with self.assertRaises(ValueError):
            BadValidator({})
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_base_validator --settings pipes.settings.local
```

Expected: errors about `VALIDATE_PREFIX` not existing, `instance` not existing, `context` not existing.

- [ ] **Step 3: Update BaseValidator**

Replace the full contents of `pipes/family/common/validators.py`:

```python
from abc import ABC
from typing import List, Dict, Any, Type

from pydantic import BaseModel, ValidationError

from pipes.family.common.schemas import Person


class BaseValidator(ABC):

    VALIDATE_PREFIX = '_validate_'
    SCHEMA_CLASS: Type[BaseModel] = None

    def __init__(self, data: Dict[str, Any], context: Dict[str, Any] | None = None):
        self.data = data
        self.context = context or {}
        self.instance: BaseModel | None = None
        self.errors: List[str] = []

        if not self.SCHEMA_CLASS:
            raise ValueError('SCHEMA_CLASS must be defined in subclasses of BaseValidator.')

    def validate(self) -> bool:
        self._clear_errors()

        try:
            self.instance = self.SCHEMA_CLASS(**self.data)
        except ValidationError as e:
            for error in e.errors():
                self.errors.append(self._format_schema_validation_error(error))
            return False
        except Exception as e:
            self.errors.append(f'Schema validation error: {str(e)}')
            return False

        for method_name in sorted(dir(self)):
            if not method_name.startswith(self.VALIDATE_PREFIX):
                continue
            if method_name in ('validate',):
                continue
            check_method = getattr(self, method_name)
            if callable(check_method):
                try:
                    check_method()
                except Exception as e:
                    self._add_error(method_name, str(e))

        return len(self.errors) == 0

    def _add_error(self, field: str, message: str):
        self.errors.append(f"Field '{field}': {message}")

    def _clear_errors(self):
        self.errors.clear()

    def _format_schema_validation_error(self, error: dict) -> str:
        loc = " → ".join(str(x) for x in error["loc"])
        msg = error['msg']
        error_type = error.get('type', '')
        ctx = error.get('ctx', {})
        field_name = f"Field '{loc}'"

        if error_type == 'missing':
            return f"{field_name} is required but was not provided"
        if '_type' in error_type:
            expected_type = error_type.replace('_type', '')
            return f"{field_name} must be of type '{expected_type}'"
        if error_type.startswith('string_'):
            constraint = error_type.replace('string_', '').replace('_', ' ')
            return f"{field_name}: String validation failed - {constraint} ({msg})"
        if any(keyword in error_type for keyword in ['greater', 'less', 'multiple']):
            return f"{field_name}: Numeric constraint failed - {msg}"
        if 'parsing' in error_type or 'invalid' in error_type:
            data_type = error_type.replace('_parsing', '').replace('_invalid', '').upper()
            return f"{field_name}: Invalid {data_type} format - {msg}"
        if error_type == 'enum':
            allowed = ctx.get('expected', 'see schema')
            return f"{field_name}: Value must be one of {allowed}"
        if error_type == 'literal_error':
            expected = ctx.get('expected', 'see schema')
            return f"{field_name}: Must be exactly {expected}"

        return f"{field_name}: {msg}"


class PersonValidator(BaseValidator):
    SCHEMA_CLASS = Person
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_base_validator --settings pipes.settings.local
```

Expected: All 8 tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/family/common/validators.py pipes/family/tests/test_base_validator.py
git commit -m "refactor(validators): rename CHECK_PREFIX to VALIDATE_PREFIX, add context, rename object to instance"
```

---

## Task 2: ProjectValidator

**Files:**
- Create: `pipes/family/contrib/default/validators/ProjectValidator.py`
- Modify: `pipes/family/tests/test_default_validator.py`

- [ ] **Step 1: Write failing tests**

Add a new class to `pipes/family/tests/test_default_validator.py`:

```python
from pipes.family.contrib.default.validators.ProjectValidator import ProjectValidator

VALID_PROJECT = {
    'name': 'testproj',
    'title': 'Test Project',
    'owner': {'first_name': 'Joe', 'last_name': 'Shmo', 'email': 'joe@example.com'},
    'scheduled_start': '2024-01-01',
    'scheduled_end': '2024-12-31',
}


class ProjectValidatorTest(TestCase):

    def test_valid_project_passes(self):
        v = ProjectValidator(VALID_PROJECT)
        self.assertTrue(v.validate())
        self.assertIsNotNone(v.instance)
        self.assertEqual(v.instance.name, 'testproj')

    def test_missing_owner_fails(self):
        data = {**VALID_PROJECT}
        del data['owner']
        v = ProjectValidator(data)
        self.assertFalse(v.validate())
        self.assertTrue(any('owner' in e for e in v.errors))

    def test_dates_ordered_passes(self):
        v = ProjectValidator(VALID_PROJECT)
        self.assertTrue(v.validate())

    def test_start_after_end_fails(self):
        data = {**VALID_PROJECT, 'scheduled_start': '2024-12-31', 'scheduled_end': '2024-01-01'}
        v = ProjectValidator(data)
        self.assertFalse(v.validate())
        self.assertTrue(any('scheduled_start' in e for e in v.errors))

    def test_start_equal_end_fails(self):
        data = {**VALID_PROJECT, 'scheduled_start': '2024-06-01', 'scheduled_end': '2024-06-01'}
        v = ProjectValidator(data)
        self.assertFalse(v.validate())

    def test_empty_name_fails(self):
        data = {**VALID_PROJECT, 'name': ''}
        v = ProjectValidator(data)
        self.assertFalse(v.validate())
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.ProjectValidatorTest --settings pipes.settings.local
```

Expected: `ImportError` — `ProjectValidator` does not exist yet.

- [ ] **Step 3: Create ProjectValidator**

Create `pipes/family/contrib/default/validators/ProjectValidator.py`:

```python
from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.project import ProjectSchemaV1

__all__ = ['ProjectValidator']


class ProjectValidator(BaseValidator):
    SCHEMA_CLASS = ProjectSchemaV1

    def _validate_dates_ordered(self):
        if self.instance.scheduled_start >= self.instance.scheduled_end:
            self._add_error(
                'scheduled_start',
                'Scheduled start date must be before scheduled end date.',
            )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.ProjectValidatorTest --settings pipes.settings.local
```

Expected: All 6 tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/family/contrib/default/validators/ProjectValidator.py pipes/family/tests/test_default_validator.py
git commit -m "feat(validators): add ProjectValidator with dates_ordered check"
```

---

## Task 3: ProjectRunValidator

**Files:**
- Create: `pipes/family/contrib/default/validators/ProjectRunValidator.py`
- Modify: `pipes/family/tests/test_default_validator.py`

- [ ] **Step 1: Write failing tests**

Add to `pipes/family/tests/test_default_validator.py`:

```python
from pipes.family.contrib.default.validators.ProjectRunValidator import ProjectRunValidator
from pipes.family.contrib.default.schemas.project import ProjectSchemaV1

VALID_RUN = {
    'name': 'run_1',
    'description': 'First run',
    'scheduled_start': '2024-02-01',
    'scheduled_end': '2024-06-30',
}

VALID_PROJECT_INSTANCE = ProjectSchemaV1(
    name='testproj',
    owner={'first_name': 'Joe', 'last_name': 'Shmo', 'email': 'joe@example.com'},
    scheduled_start='2024-01-01',
    scheduled_end='2024-12-31',
)


class ProjectRunValidatorTest(TestCase):

    def test_valid_run_passes(self):
        v = ProjectRunValidator(VALID_RUN)
        self.assertTrue(v.validate())
        self.assertEqual(v.instance.name, 'run_1')

    def test_start_after_end_fails(self):
        data = {**VALID_RUN, 'scheduled_start': '2024-09-01', 'scheduled_end': '2024-02-01'}
        v = ProjectRunValidator(data)
        self.assertFalse(v.validate())
        self.assertTrue(any('scheduled_start' in e for e in v.errors))

    def test_missing_name_fails(self):
        data = {**VALID_RUN}
        del data['name']
        v = ProjectRunValidator(data)
        self.assertFalse(v.validate())

    def test_missing_scheduled_start_fails(self):
        data = {**VALID_RUN}
        del data['scheduled_start']
        v = ProjectRunValidator(data)
        self.assertFalse(v.validate())
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.ProjectRunValidatorTest --settings pipes.settings.local
```

Expected: `ImportError` — `ProjectRunValidator` does not exist yet.

- [ ] **Step 3: Create ProjectRunValidator**

Create `pipes/family/contrib/default/validators/ProjectRunValidator.py`:

```python
from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.project_run import ProjectRunSchemaV1

__all__ = ['ProjectRunValidator']


class ProjectRunValidator(BaseValidator):
    SCHEMA_CLASS = ProjectRunSchemaV1

    def _validate_dates_ordered(self):
        if self.instance.scheduled_start >= self.instance.scheduled_end:
            self._add_error(
                'scheduled_start',
                'Scheduled start date must be before scheduled end date.',
            )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.ProjectRunValidatorTest --settings pipes.settings.local
```

Expected: All 4 tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/family/contrib/default/validators/ProjectRunValidator.py pipes/family/tests/test_default_validator.py
git commit -m "feat(validators): add ProjectRunValidator with dates_ordered check"
```

---

## Task 4: ModelValidator

**Files:**
- Create: `pipes/family/contrib/default/validators/ModelValidator.py`
- Modify: `pipes/family/tests/test_default_validator.py`

- [ ] **Step 1: Write failing tests**

Add to `pipes/family/tests/test_default_validator.py`:

```python
from pipes.family.contrib.default.validators.ModelValidator import ModelValidator

VALID_MODEL = {
    'name': 'reeds',
    'type': 'Capacity Expansion',
    'description': 'ReEDS model',
    'modeling_team': 'reeds_team',
    'scheduled_start': '2024-02-01',
    'scheduled_end': '2024-05-31',
}


class ModelValidatorTest(TestCase):

    def test_valid_model_passes(self):
        v = ModelValidator(VALID_MODEL)
        self.assertTrue(v.validate())
        self.assertEqual(v.instance.name, 'reeds')

    def test_start_after_end_fails(self):
        data = {**VALID_MODEL, 'scheduled_start': '2024-08-01', 'scheduled_end': '2024-03-01'}
        v = ModelValidator(data)
        self.assertFalse(v.validate())
        self.assertTrue(any('scheduled_start' in e for e in v.errors))

    def test_missing_name_fails(self):
        data = {**VALID_MODEL}
        del data['name']
        v = ModelValidator(data)
        self.assertFalse(v.validate())

    def test_missing_modeling_team_fails(self):
        data = {**VALID_MODEL}
        del data['modeling_team']
        v = ModelValidator(data)
        self.assertFalse(v.validate())

    def test_missing_type_fails(self):
        data = {**VALID_MODEL}
        del data['type']
        v = ModelValidator(data)
        self.assertFalse(v.validate())
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.ModelValidatorTest --settings pipes.settings.local
```

Expected: `ImportError` — `ModelValidator` does not exist yet.

- [ ] **Step 3: Create ModelValidator**

Create `pipes/family/contrib/default/validators/ModelValidator.py`:

```python
from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.model import ModelSchemaV1

__all__ = ['ModelValidator']


class ModelValidator(BaseValidator):
    SCHEMA_CLASS = ModelSchemaV1

    def _validate_dates_ordered(self):
        if self.instance.scheduled_start >= self.instance.scheduled_end:
            self._add_error(
                'scheduled_start',
                'Scheduled start date must be before scheduled end date.',
            )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.ModelValidatorTest --settings pipes.settings.local
```

Expected: All 5 tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/family/contrib/default/validators/ModelValidator.py pipes/family/tests/test_default_validator.py
git commit -m "feat(validators): add ModelValidator with dates_ordered check"
```

---

## Task 5: TeamValidator

**Files:**
- Create: `pipes/family/contrib/default/validators/TeamValidator.py`
- Modify: `pipes/family/tests/test_default_validator.py`

- [ ] **Step 1: Write failing tests**

Add to `pipes/family/tests/test_default_validator.py`:

```python
from pipes.family.contrib.default.validators.TeamValidator import TeamValidator

VALID_TEAM = {
    'name': 'reeds_team',
    'description': 'ReEDS modeling team',
    'members': [
        {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'alice@nlr.gov'},
    ],
}


class TeamValidatorTest(TestCase):

    def test_valid_team_passes(self):
        v = TeamValidator(VALID_TEAM)
        self.assertTrue(v.validate())
        self.assertEqual(v.instance.name, 'reeds_team')

    def test_team_no_members_passes(self):
        v = TeamValidator({'name': 'empty_team'})
        self.assertTrue(v.validate())

    def test_missing_name_fails(self):
        v = TeamValidator({'members': []})
        self.assertFalse(v.validate())

    def test_member_invalid_email_fails(self):
        data = {
            'name': 'team1',
            'members': [{'first_name': 'Bob', 'email': 'not-an-email'}],
        }
        v = TeamValidator(data)
        self.assertFalse(v.validate())
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.TeamValidatorTest --settings pipes.settings.local
```

Expected: `ImportError` — `TeamValidator` does not exist yet.

- [ ] **Step 3: Create TeamValidator**

Create `pipes/family/contrib/default/validators/TeamValidator.py`:

```python
from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.team import TeamSchemaV1

__all__ = ['TeamValidator']


class TeamValidator(BaseValidator):
    SCHEMA_CLASS = TeamSchemaV1
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.TeamValidatorTest --settings pipes.settings.local
```

Expected: All 4 tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/family/contrib/default/validators/TeamValidator.py pipes/family/tests/test_default_validator.py
git commit -m "feat(validators): add TeamValidator"
```

---

## Task 6: Update __init__.py exports

**Files:**
- Modify: `pipes/family/contrib/default/validators/__init__.py`

- [ ] **Step 1: Update __init__.py**

Replace the contents of `pipes/family/contrib/default/validators/__init__.py`:

```python
from .DefaultValidator import DefaultValidator
from .ProjectValidator import ProjectValidator
from .ProjectRunValidator import ProjectRunValidator
from .ModelValidator import ModelValidator
from .TeamValidator import TeamValidator

__all__ = [
    'DefaultValidator',
    'ProjectValidator',
    'ProjectRunValidator',
    'ModelValidator',
    'TeamValidator',
]
```

- [ ] **Step 2: Verify imports work**

```bash
docker compose exec app python manage.py shell --settings pipes.settings.local -c "
from pipes.family.contrib.default.validators import (
    DefaultValidator, ProjectValidator, ProjectRunValidator, ModelValidator, TeamValidator
)
print('OK')
"
```

Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add pipes/family/contrib/default/validators/__init__.py
git commit -m "chore(validators): export all sub-validators from __init__.py"
```

---

## Task 7: Rewrite DefaultValidator as orchestrator

**Files:**
- Modify: `pipes/family/contrib/default/validators/DefaultValidator.py`
- Modify: `pipes/family/tests/test_default_validator.py`

- [ ] **Step 1: Write failing tests for DefaultValidator**

Add a new class to `pipes/family/tests/test_default_validator.py`:

```python
from pipes.family.contrib.default.validators import DefaultValidator

VALID_FULL_CONFIG = {
    'project': {
        'name': 'testproj',
        'title': 'Test Project',
        'owner': {'first_name': 'Joe', 'last_name': 'Shmo', 'email': 'joe@example.com'},
        'scheduled_start': '2024-01-01',
        'scheduled_end': '2024-12-31',
    },
    'project_runs': [
        {
            'name': 'run_1',
            'scheduled_start': '2024-02-01',
            'scheduled_end': '2024-06-30',
            'models': [
                {
                    'name': 'reeds',
                    'type': 'Capacity Expansion',
                    'description': 'ReEDS model',
                    'modeling_team': 'reeds_team',
                    'scheduled_start': '2024-02-01',
                    'scheduled_end': '2024-05-31',
                },
            ],
        },
    ],
    'teams': [
        {
            'name': 'reeds_team',
            'members': [{'first_name': 'Alice', 'last_name': 'Smith', 'email': 'alice@nlr.gov'}],
        },
    ],
}


class DefaultValidatorFullConfigTest(TestCase):

    def test_valid_full_config_passes(self):
        v = DefaultValidator(VALID_FULL_CONFIG, kind='project')
        self.assertTrue(v.validate(), v.errors)
        self.assertIsNotNone(v.validated_data['project'])
        self.assertEqual(len(v.validated_data['project_runs']), 1)
        self.assertEqual(len(v.validated_data['models']), 1)
        self.assertEqual(len(v.validated_data['teams']), 1)

    def test_operation_mode_create_by_default(self):
        v = DefaultValidator(VALID_FULL_CONFIG, kind='project')
        self.assertEqual(v.operation_mode, 'create')

    def test_operation_mode_update_when_project_id_present(self):
        data = {**VALID_FULL_CONFIG, 'project_id': 'P-001'}
        v = DefaultValidator(data, kind='project')
        self.assertEqual(v.operation_mode, 'update')

    def test_missing_project_section_fails(self):
        v = DefaultValidator({}, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('project' in e for e in v.errors))

    def test_invalid_project_stops_before_runs(self):
        data = {
            **VALID_FULL_CONFIG,
            'project': {
                'name': '',
                'owner': {'first_name': 'Joe', 'last_name': 'Shmo', 'email': 'joe@example.com'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            },
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertIsNone(v.validated_data['project'])
        self.assertEqual(v.validated_data['project_runs'], [])

    def test_invalid_first_run_stops_before_second_run(self):
        data = {
            **VALID_FULL_CONFIG,
            'project_runs': [
                {
                    'name': 'run_bad',
                    'scheduled_start': '2024-09-01',
                    'scheduled_end': '2024-02-01',  # end before start
                    'models': [],
                },
                {
                    'name': 'run_good',
                    'scheduled_start': '2024-07-01',
                    'scheduled_end': '2024-09-30',
                    'models': [],
                },
            ],
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertEqual(v.validated_data['project_runs'], [])

    def test_run_dates_outside_project_fails(self):
        data = {
            **VALID_FULL_CONFIG,
            'project_runs': [
                {
                    'name': 'run_1',
                    'scheduled_start': '2023-01-01',  # before project start
                    'scheduled_end': '2024-06-30',
                    'models': [],
                },
            ],
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('run_1' in e for e in v.errors))

    def test_model_dates_outside_run_fails(self):
        data = {
            **VALID_FULL_CONFIG,
            'project_runs': [
                {
                    'name': 'run_1',
                    'scheduled_start': '2024-02-01',
                    'scheduled_end': '2024-06-30',
                    'models': [
                        {
                            'name': 'reeds',
                            'type': 'Capacity Expansion',
                            'description': 'ReEDS',
                            'modeling_team': 'reeds_team',
                            'scheduled_start': '2024-02-01',
                            'scheduled_end': '2024-09-30',  # after run end
                        },
                    ],
                },
            ],
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('reeds' in e for e in v.errors))

    def test_unknown_kind_fails(self):
        v = DefaultValidator({}, kind='unknown_kind')
        self.assertFalse(v.validate())
        self.assertTrue(any('kind' in e for e in v.errors))

    def test_config_with_no_runs_or_teams_passes(self):
        data = {'project': VALID_FULL_CONFIG['project']}
        v = DefaultValidator(data, kind='project')
        self.assertTrue(v.validate(), v.errors)
        self.assertEqual(v.validated_data['project_runs'], [])
        self.assertEqual(v.validated_data['teams'], [])
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.DefaultValidatorFullConfigTest --settings pipes.settings.local
```

Expected: Failures — `validated_data` not present, cross-kind checks not implemented.

- [ ] **Step 3: Rewrite DefaultValidator**

Replace the full contents of `pipes/family/contrib/default/validators/DefaultValidator.py`:

```python
from typing import Any, Dict, List, Optional

from pipes.family.contrib.default.validators.ProjectValidator import ProjectValidator
from pipes.family.contrib.default.validators.ProjectRunValidator import ProjectRunValidator
from pipes.family.contrib.default.validators.ModelValidator import ModelValidator
from pipes.family.contrib.default.validators.TeamValidator import TeamValidator


class DefaultValidator:

    def __init__(self, data: Dict[str, Any], kind: str):
        self.data = data
        self.kind = kind
        self.errors: List[str] = []
        self.operation_mode: str = 'update' if data.get('project_id') else 'create'
        self.validated_data: Dict[str, Any] = {
            'project':      None,
            'project_runs': [],
            'models':       [],   # flat list across all runs
            'teams':        [],
        }
        # internal: map run name → list of model instances, used by cross-kind date check
        self._run_models: Dict[str, list] = {}

    def validate(self) -> bool:
        self.errors.clear()

        if self.kind != 'project':
            self.errors.append(f"Unsupported kind '{self.kind}' for default family.")
            return False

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

    # ------------------------------------------------------------------
    # Schema validation — per-kind sub-validators
    # ------------------------------------------------------------------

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
        for run_data in runs_data:
            run_data = dict(run_data)  # shallow copy — avoid mutating self.data
            models_data = run_data.pop('models', [])
            v = ProjectRunValidator(run_data, context={'project': self.validated_data['project']})
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['project_runs'].append(v.instance)
            self._run_models[v.instance.name] = []

            for model_data in models_data:
                mv = ModelValidator(
                    model_data,
                    context={
                        'project': self.validated_data['project'],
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

    # ------------------------------------------------------------------
    # Domain rules — cross-kind constraints
    # ------------------------------------------------------------------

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

- [ ] **Step 4: Run new tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.DefaultValidatorFullConfigTest --settings pipes.settings.local
```

Expected: All 11 tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/family/contrib/default/validators/DefaultValidator.py pipes/family/tests/test_default_validator.py
git commit -m "feat(validators): rewrite DefaultValidator as orchestrator with multi-kind validation"
```

---

## Task 8: Update existing DefaultValidator tests

**Files:**
- Modify: `pipes/family/tests/test_default_validator.py`

The original `DefaultValidatorProjectTest` tests reference `v.project` and `v.is_append_mode` which no longer exist. Update them to use `validated_data` and `operation_mode`.

- [ ] **Step 1: Run existing tests to confirm which break**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator.DefaultValidatorProjectTest --settings pipes.settings.local
```

Expected: Failures on `v.project`, `v.is_append_mode`, `v.project_id`.

- [ ] **Step 2: Update DefaultValidatorProjectTest**

Replace the `DefaultValidatorProjectTest` class in `pipes/family/tests/test_default_validator.py`:

```python
class DefaultValidatorProjectTest(TestCase):

    def test_valid_project_passes(self):
        v = DefaultValidator(VALID_FULL_CONFIG, kind='project')
        result = v.validate()
        self.assertTrue(result, v.errors)
        self.assertIsNotNone(v.validated_data['project'])
        self.assertEqual(v.validated_data['project'].name, 'testproj')

    def test_missing_project_section_fails(self):
        v = DefaultValidator({}, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('project' in e for e in v.errors))

    def test_date_range_start_after_end_fails(self):
        data = {
            'project': {
                'name': 'proj',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'},
                'scheduled_start': '2024-12-31',
                'scheduled_end': '2024-01-01',
            }
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertTrue(any('scheduled_start' in e for e in v.errors))

    def test_project_id_sets_operation_mode_update(self):
        data = {**VALID_FULL_CONFIG, 'project_id': 'P-001'}
        v = DefaultValidator(data, kind='project')
        v.validate()
        self.assertEqual(v.operation_mode, 'update')

    def test_invalid_project_section_errors_are_strings(self):
        data = {
            'project': {
                'name': '',
                'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            }
        }
        v = DefaultValidator(data, kind='project')
        self.assertFalse(v.validate())
        self.assertGreater(len(v.errors), 0)
        for e in v.errors:
            self.assertIsInstance(e, str)
```

- [ ] **Step 3: Run all default validator tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_default_validator --settings pipes.settings.local
```

Expected: All tests pass.

- [ ] **Step 4: Commit**

```bash
git add pipes/family/tests/test_default_validator.py
git commit -m "test(validators): update existing DefaultValidator tests to use validated_data and operation_mode"
```

---

## Task 9: Update ConfigSubmitAPI

**Files:**
- Modify: `pipes/config/apis/ConfigSubmitAPI.py`
- Modify: `pipes/config/tests/test_submit_api.py`

The API currently reads `validator.project`, `validator.is_append_mode`. These must change to `validator.validated_data['project']` and `validator.operation_mode`.

- [ ] **Step 1: Run existing submit API tests to confirm breakage**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_submit_api --settings pipes.settings.local
```

Expected: Failures — `AttributeError: 'DefaultValidator' object has no attribute 'project'`.

- [ ] **Step 2: Update ConfigSubmitAPI**

Replace the full contents of `pipes/config/apis/ConfigSubmitAPI.py`:

```python
from django.db import transaction
from rest_framework import status
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from pipes.config.models import ConfigRecord
from pipes.config.parser import parse_config_content
from pipes.domain.models import Entity, EntityVersion
from pipes.family.utils import get_validator_class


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

        ValidatorClass = get_validator_class('default')
        validator = ValidatorClass(data, kind='project')
        if not validator.validate():
            return Response({'errors': validator.errors}, status=status.HTTP_400_BAD_REQUEST)

        if validator.operation_mode == 'update':
            return Response(
                {'errors': ['Update mode (project_id) is not yet implemented.']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        project = validator.validated_data['project']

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
                    name=project.name,
                    created_by=request.user,
                )
                EntityVersion.objects.create(
                    entity=entity,
                    version=1,
                    schema_version='v1',
                    metadata=project.model_dump(mode='json'),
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

- [ ] **Step 3: Run submit API tests**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_submit_api --settings pipes.settings.local
```

Expected: All tests pass.

- [ ] **Step 4: Commit**

```bash
git add pipes/config/apis/ConfigSubmitAPI.py
git commit -m "fix(config): update ConfigSubmitAPI to use validated_data and operation_mode"
```

---

## Task 10: Full test suite

- [ ] **Step 1: Run all affected test modules**

```bash
docker compose exec app python manage.py test \
  pipes.family.tests.test_base_validator \
  pipes.family.tests.test_default_validator \
  pipes.config.tests.test_validate_api \
  pipes.config.tests.test_submit_api \
  --settings pipes.settings.local
```

Expected: All tests pass, 0 errors, 0 failures.

- [ ] **Step 2: Run full test suite**

```bash
docker compose exec app python manage.py test --settings pipes.settings.local
```

Expected: All tests pass.

- [ ] **Step 3: Commit if any fixes were needed**

```bash
git add -p
git commit -m "fix(validators): address full test suite failures"
```
