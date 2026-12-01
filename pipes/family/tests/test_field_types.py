"""The field classification (ADR 0038 §2): every schema field has a type, and the module agrees with the
team's `UpdateFields.json` wherever both list a field."""
import json
from pathlib import Path

from django.test import SimpleTestCase

from pipes.domain.helpers.entity_update import VALIDATOR_MAP
from pipes.family.contrib.default.policies.field_rules import FieldType, field_type
from pipes.family.contrib.default.policies.field_rules import (
    dataset, model, model_run, project, project_run, task,
)

KINDS = ('project', 'project_run', 'model', 'model_run', 'dataset', 'task')
MODULES = {
    'project': project, 'project_run': project_run, 'model': model,
    'model_run': model_run, 'dataset': dataset, 'task': task,
}

S, K, N = FieldType.STRUCTURAL, FieldType.KEY, FieldType.NON_STRUCTURAL

# The ADR 0038 §2 table, written out independently of the modules.
EXPECTED = {
    'project': {
        N: {'title', 'description'},
        K: {'name', 'assumptions', 'sensitivities', 'milestones', 'owner'},
        S: {'requirements', 'scenarios', 'scheduled_start', 'scheduled_end'},
    },
    'project_run': {
        N: {'description'},
        K: {'name', 'assumptions'},
        S: {'requirements', 'scenarios', 'scheduled_start', 'scheduled_end', 'topology'},
    },
    'model': {
        N: {'display_name', 'type', 'description', 'other'},
        K: {'name', 'modeling_team', 'assumptions'},
        S: {'requirements', 'scheduled_start', 'scheduled_end', 'expected_scenarios', 'scenario_mappings'},
    },
    'model_run': {
        N: {'description', 'notes'},
        K: {'name', 'version', 'assumptions', 'source_code', 'config', 'env_deps'},
        S: set(),
    },
    'dataset': {
        N: {'display_name', 'description', 'previous_version', 'location', 'registration_author',
            'relevant_links', 'comments', 'resource_url', 'other'},
        K: {'name', 'version', 'data_format', 'schema_info', 'weather_years', 'model_years', 'units',
            'temporal_info', 'spatial_info', 'scenarios', 'sensitivities', 'source_code'},
        S: {'hash_value'},
    },
    'task': {
        N: {'name', 'description', 'label', 'notes', 'logs'},
        K: {'assignee', 'status', 'steps', 'source_code', 'input_parameters', 'output_values'},
        S: {'scheduled_start', 'scheduled_end', 'completion_date', 'input_datasets', 'output_datasets'},
    },
}

JSON_PATH = Path(__file__).resolve().parents[3] / 'docs' / 'policies' / 'update' / 'UpdateFields.json'

JSON_KIND = {
    'Project': 'project', 'Project Run': 'project_run', 'Model': 'model', 'Model Run': 'model_run',
    'Datasets': 'dataset', 'Task': 'task', 'Handoff': 'project_run',
}
JSON_TYPE = {
    'key non-structural': K, 'non-structural': N, 'structural': S,
}
# The JSON's labels written as schema names (Handoff rows belong to the project run's `topology`).
JSON_FIELD = {
    'Name': 'name', 'Title': 'title', 'Description': 'description', 'Owner': 'owner',
    'Assumptions': 'assumptions', 'Sensitivities': 'sensitivities', 'Milestones': 'milestones',
    'Requirements': 'requirements', 'Scenarios': 'scenarios', 'Start': 'scheduled_start',
    'End': 'scheduled_end', 'Modeling Team': 'modeling_team', 'Display Name': 'display_name',
    'Type': 'type', 'Expected Scenarios': 'expected_scenarios', 'Scenario Mappings': 'scenario_mappings',
    'Version': 'version', 'Source Code': 'source_code', 'Config': 'config', 'Env. Dep.': 'env_deps',
    'Notes': 'notes', 'Data Format': 'data_format', 'Schema Info': 'schema_info',
    'Weather Years': 'weather_years', 'Model Years': 'model_years', 'Units': 'units',
    'Temporal Info': 'temporal_info', 'Spatial Info': 'spatial_info', 'Previous Version': 'previous_version',
    'Location': 'location', 'Author': 'registration_author', 'Hash Value': 'hash_value',
    'Assignee': 'assignee', 'Status': 'status', 'Subtasks': 'steps', 'Completion Date': 'completion_date',
}
# Handoff rows that classify the project run's `topology` itself; the rest are fields of a handoff.
HANDOFF_TOPOLOGY = {'From Model', 'To Model', 'Start', 'End'}
# JSON rows without a schema field of that kind; they are not added (ADR 0038 §2).
JSON_ONLY = {
    ('Project', 'Leads'),
    ('Datasets', 'Version Status'),
    ('Model Run', 'Datasets'),
    ('Task', 'Type'),
    ('Handoff', 'Submission Date'),
    ('Handoff', 'Name'),
    ('Handoff', 'Description'),
    ('Handoff', 'Notes'),
    ('Handoff', 'From Model Run'),
}


class EveryFieldHasATypeTest(SimpleTestCase):
    def test_every_schema_field_of_the_six_kinds_has_a_type(self):
        for kind in KINDS:
            schema = VALIDATOR_MAP[kind].SCHEMA_CLASS
            missing = set(schema.model_fields) - set(MODULES[kind].TYPES)
            self.assertEqual(missing, set(), f'{kind}: schema fields without a type')

    def test_types_name_only_schema_fields(self):
        for kind in KINDS:
            schema = VALIDATOR_MAP[kind].SCHEMA_CLASS
            extra = set(MODULES[kind].TYPES) - set(schema.model_fields)
            self.assertEqual(extra, set(), f'{kind}: typed names that are not schema fields')

    def test_types_match_the_adr_table(self):
        for kind, by_type in EXPECTED.items():
            expected = {name: kind_type for kind_type, names in by_type.items() for name in names}
            self.assertEqual(dict(MODULES[kind].TYPES), expected, kind)

    def test_field_type_reads_the_module(self):
        self.assertEqual(field_type('project', 'name'), FieldType.KEY)
        self.assertEqual(field_type('project', 'title'), FieldType.NON_STRUCTURAL)
        self.assertEqual(field_type('task', 'scheduled_end'), FieldType.STRUCTURAL)

    def test_an_unlisted_field_is_structural(self):
        self.assertEqual(field_type('project', 'brand_new_field'), FieldType.STRUCTURAL)

    def test_an_unknown_kind_is_structural(self):
        self.assertEqual(field_type('team', 'name'), FieldType.STRUCTURAL)
        self.assertEqual(field_type('no_such_kind', 'x'), FieldType.STRUCTURAL)

    def test_field_type_values(self):
        self.assertEqual(
            {t.value for t in FieldType}, {'structural', 'key', 'non_structural'},
        )


class UpdateFieldsJsonTest(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with open(JSON_PATH, encoding='utf-8') as handle:
            cls.rows = json.load(handle)

    def test_every_json_row_is_compared_or_listed_as_ignored(self):
        unaccounted = []
        for row in self.rows:
            entity, label = row['Entity'], row['Field']
            if (entity, label) in JSON_ONLY:
                continue
            if entity == 'Handoff' and label in HANDOFF_TOPOLOGY:
                continue
            if label not in JSON_FIELD:
                unaccounted.append((entity, label))
        self.assertEqual(unaccounted, [])

    def test_ignored_rows_exist_in_the_json(self):
        listed = {(row['Entity'], row['Field']) for row in self.rows}
        self.assertEqual(JSON_ONLY - listed, set())

    def test_the_json_agrees_with_the_module_for_every_shared_field(self):
        mismatches = []
        compared = 0
        for row in self.rows:
            entity, label = row['Entity'], row['Field']
            if (entity, label) in JSON_ONLY:
                continue
            kind = JSON_KIND[entity]
            if entity == 'Handoff':
                if label not in HANDOFF_TOPOLOGY:
                    continue
                name = 'topology'
            else:
                name = JSON_FIELD[label]
            json_type = JSON_TYPE[row['Type'].lower()]
            if name not in MODULES[kind].TYPES:
                mismatches.append((kind, name, 'not typed in the module'))
                continue
            compared += 1
            if MODULES[kind].TYPES[name] != json_type:
                mismatches.append((kind, name, json_type, MODULES[kind].TYPES[name]))
        self.assertEqual(mismatches, [])
        self.assertGreater(compared, 50)
