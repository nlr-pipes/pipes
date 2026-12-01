"""Model field rules (ADR 0038 §4, model rows): one test per row and stage.

`name` and `modeling_team` are allowed at every stage; `requirements` lists what was produced under
them; `expected_scenarios` and `scenario_mappings` are compared by model scenario name and list the
datasets that still use a removed name; `assumptions` follow the type table; `display_name`, `type`,
`description` and `other` never give a row. The date fields belong to the shared date rule.
"""
from datetime import date

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from pipes.domain.helpers.entity_update import apply_update, plan_update
from pipes.domain.helpers.stage import COMPLETE, IN_PROGRESS, PLANNING
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.contrib.default.policies import field_rules
from pipes.family.contrib.default.policies.field_rules import (
    Context, FieldType, complete_editable, evaluate,
)
from pipes.family.contrib.default.policies.field_rules import model as model_rules
from pipes.family.models import Family

STAGES = (PLANNING, IN_PROGRESS, COMPLETE)
BY_STAGE = {PLANNING: 'info', IN_PROGRESS: 'warning', COMPLETE: 'conflict'}
TODAY = date(2026, 6, 1)


def ensure_family():
    Family.objects.get_or_create(
        name='default',
        defaults={
            'display_name': 'Default',
            'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
        },
    )


def make(kind, name=None, **metadata):
    name = name or kind
    entity = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(
        entity=entity, version=1, metadata={'name': name, **metadata}, is_current=True,
    )
    return entity


def link(source, target, label):
    return EntityRelationship.objects.create(source=source, target=target, label=label)


def ctx(entity):
    return Context(entity=entity, today=TODAY)


def model_rule(entity, stage, current, proposed):
    return evaluate(entity, stage, current, proposed, ctx(entity))


def mapping(model_scenario, *project_scenarios, description=''):
    return {
        'model_scenario': model_scenario, 'project_scenarios': list(project_scenarios),
        'description': description,
    }


def valid_meta(name='M', **over):
    """Metadata that passes the model validator, for the tests that apply an update."""
    meta = {
        'type': 'Capacity Expansion', 'description': 'A model', 'modeling_team': 'Alpha',
        'scheduled_start': '2026-03-01', 'scheduled_end': '2026-10-01',
    }
    meta.update(over)
    return {'name': name, **meta}


def without_name(meta):
    return {k: v for k, v in meta.items() if k != 'name'}


def build_tree(model, tasks=2, datasets=2, **dataset_metadata):
    """model -> model run -> datasets -> one task each (the first `tasks`). Returns (run, datasets, tasks)."""
    model_run = make('model_run', 'MR')
    link(model, model_run, 'performs')
    made_datasets, made_tasks = [], []
    for i in range(datasets):
        dataset = make('dataset', f'D{i}', **dataset_metadata)
        link(model_run, dataset, 'produced')
        made_datasets.append(dataset)
        if i < tasks:
            task = make('task', f'T{i}')
            link(dataset, task, 'used')
            made_tasks.append(task)
    return model_run, made_datasets, made_tasks


class ModelNameTest(TestCase):
    def setUp(self):
        self.model = make('model', 'M')

    def test_allowed_at_every_stage_as_info(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = model_rule(self.model, stage, {'name': 'M'}, {'name': 'N'})
                self.assertEqual([(r.field, r.impact, r.entity_id) for r in rows],
                                 [('name', 'info', self.model.pk)])
                self.assertEqual(rows[0].current_value, 'M')

    def test_unchanged_name_gives_no_row(self):
        self.assertEqual(model_rule(self.model, COMPLETE, {'name': 'M'}, {'name': 'M'}), [])

    def test_the_rule_is_marked_allowed_when_complete(self):
        self.assertTrue(model_rules.RULES['name'].allowed_when_complete)


class ModelRenameComposesWithTopologyWarningTest(TestCase):
    """A rename of an In Progress model: one info row on the model plus the topology warning."""

    def setUp(self):
        ensure_family()
        self.run = make('project_run', 'R', topology=[{'from_model': 'M', 'to_model': 'Z', 'handoffs': []}])
        self.model = make('model', 'M', **without_name(valid_meta()))
        link(self.run, self.model, 'requires')

    def test_in_progress_rename_is_one_info_row_plus_the_run_warning(self):
        link(self.model, make('model_run', 'MR'), 'performs')
        plan = plan_update(self.model, {**valid_meta(), 'name': 'N'})
        rows = [(r.kind, r.field, r.impact) for r in plan.impacts]
        self.assertEqual(sorted(rows), [('model', 'name', 'info'), ('project_run', 'topology', 'warning')])
        self.assertTrue(plan.can_apply)
        self.assertTrue(plan.needs_confirm)

    def test_the_rename_needs_the_confirm_tick_when_the_run_names_the_model(self):
        link(self.model, make('model_run', 'MR'), 'performs')
        proposed = {**valid_meta(), 'name': 'N'}
        refused = apply_update(self.model, proposed)
        self.assertFalse(refused.ok)
        self.assertEqual(refused.reason, 'unconfirmed')
        self.assertTrue(apply_update(self.model, proposed, confirm_warnings=True).ok)

    def test_planning_rename_is_one_info_row_and_needs_no_confirm(self):
        plan = plan_update(self.model, {**valid_meta(), 'name': 'N'})
        self.assertEqual([(r.kind, r.field, r.impact) for r in plan.impacts], [('model', 'name', 'info')])
        self.assertFalse(plan.needs_confirm)

    def test_complete_rename_applies_without_a_warning_when_no_run_names_it(self):
        other = make('model', 'Solo', **without_name(valid_meta('Solo')))
        other.completed_at = timezone.now()
        other.save()
        other = Entity.objects.get(pk=other.pk)
        plan = plan_update(other, {**valid_meta('Solo'), 'name': 'Solo2'})
        self.assertTrue(plan.can_apply)
        self.assertEqual([(r.field, r.impact) for r in plan.impacts], [('name', 'info')])


class ModelModelingTeamTest(TestCase):
    def setUp(self):
        self.model = make('model', 'M')

    def test_by_stage_info_then_warning_then_warning(self):
        expected = {PLANNING: 'info', IN_PROGRESS: 'warning', COMPLETE: 'warning'}
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = model_rule(self.model, stage, {'modeling_team': 'A'}, {'modeling_team': 'B'})
                self.assertEqual([(r.field, r.impact) for r in rows], [('modeling_team', expected[stage])])
                self.assertEqual(rows[0].current_value, 'A')

    def test_in_progress_and_complete_list_the_tasks_under_the_model(self):
        build_tree(self.model, tasks=2, datasets=2)
        make('task', 'Foreign')
        for stage in (IN_PROGRESS, COMPLETE):
            with self.subTest(stage=stage):
                rows = model_rule(self.model, stage, {'modeling_team': 'A'}, {'modeling_team': 'B'})
                self.assertIn('T0, T1', rows[0].message)
                self.assertIn('assignee', rows[0].message)
                self.assertNotIn('Foreign', rows[0].message)

    def test_planning_row_does_not_need_the_task_list(self):
        build_tree(self.model)
        rows = model_rule(self.model, PLANNING, {'modeling_team': 'A'}, {'modeling_team': 'B'})
        self.assertNotIn('T0', rows[0].message)

    def test_tasks_are_cut_after_the_listing_limit(self):
        model_run = make('model_run', 'MR')
        link(self.model, model_run, 'performs')
        dataset = make('dataset', 'D')
        link(model_run, dataset, 'produced')
        for i in range(13):
            link(dataset, make('task', f'T{i:02d}'), 'used')
        rows = model_rule(self.model, IN_PROGRESS, {'modeling_team': 'A'}, {'modeling_team': 'B'})
        self.assertIn('T09', rows[0].message)
        self.assertNotIn('T10', rows[0].message)
        self.assertIn('and 3 more', rows[0].message)

    def test_no_task_under_the_model(self):
        rows = model_rule(self.model, IN_PROGRESS, {'modeling_team': 'A'}, {'modeling_team': 'B'})
        self.assertIn('No task lies under the model', rows[0].message)

    def test_the_rule_is_marked_allowed_when_complete(self):
        self.assertTrue(model_rules.RULES['modeling_team'].allowed_when_complete)

    def test_a_complete_team_change_applies_only_with_the_confirm_tick(self):
        ensure_family()
        model = make('model', 'C', **without_name(valid_meta('C', modeling_team='A')))
        model.completed_at = timezone.now()
        model.save()
        model = Entity.objects.get(pk=model.pk)
        proposed = valid_meta('C', modeling_team='B')
        plan = plan_update(model, proposed)
        self.assertTrue(plan.can_apply)
        self.assertTrue(plan.needs_confirm)
        self.assertEqual(apply_update(model, proposed).reason, 'unconfirmed')
        self.assertTrue(apply_update(model, proposed, confirm_warnings=True).ok)


class ModelRequirementsTest(TestCase):
    OLD = {'requirements': {'cpu': 4}}
    NEW = {'requirements': {'cpu': 8}}

    def setUp(self):
        self.model = make('model', 'M')

    def test_planning_is_info(self):
        rows = model_rule(self.model, PLANNING, self.OLD, self.NEW)
        self.assertEqual([(r.field, r.impact) for r in rows], [('requirements', 'info')])

    def test_in_progress_warns_and_lists_runs_datasets_and_tasks(self):
        build_tree(self.model, tasks=2, datasets=2)
        rows = model_rule(self.model, IN_PROGRESS, self.OLD, self.NEW)
        self.assertEqual([(r.field, r.impact) for r in rows], [('requirements', 'warning')])
        message = rows[0].message
        self.assertIn('MR', message)
        self.assertIn('D0, D1', message)
        self.assertIn('T0, T1', message)
        self.assertIn('old requirements', message)

    def test_in_progress_without_a_model_run_is_still_a_warning(self):
        rows = model_rule(self.model, IN_PROGRESS, self.OLD, self.NEW)
        self.assertEqual([r.impact for r in rows], ['warning'])
        self.assertIn('No model run', rows[0].message)

    def test_complete_is_a_conflict(self):
        build_tree(self.model)
        rows = model_rule(self.model, COMPLETE, self.OLD, self.NEW)
        self.assertEqual([r.impact for r in rows], ['conflict'])
        self.assertIn('Reopen', rows[0].message)

    def test_lists_are_cut_after_the_limit(self):
        model_run = make('model_run', 'MR')
        link(self.model, model_run, 'performs')
        for i in range(12):
            link(model_run, make('dataset', f'D{i:02d}'), 'produced')
        rows = model_rule(self.model, IN_PROGRESS, self.OLD, self.NEW)
        self.assertIn('and 2 more', rows[0].message)

    def test_unchanged_gives_no_row(self):
        self.assertEqual(model_rule(self.model, COMPLETE, self.OLD, self.OLD), [])

    def test_bounded_queries(self):
        def count(runs):
            model = make('model', f'MQ{runs}')
            for i in range(runs):
                model_run = make('model_run', f'MR{runs}-{i}')
                link(model, model_run, 'performs')
                dataset = make('dataset', f'DQ{runs}-{i}')
                link(model_run, dataset, 'produced')
                link(dataset, make('task', f'TQ{runs}-{i}'), 'used')
            with CaptureQueriesContext(connection) as queries:
                model_rule(model, IN_PROGRESS, self.OLD, self.NEW)
            return len(queries)

        self.assertEqual(count(2), count(8))


class ModelScenariosTest(TestCase):
    def setUp(self):
        self.model = make('model', 'M')

    def test_expected_scenarios_by_stage(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = model_rule(self.model, stage, {'expected_scenarios': ['a']}, {'expected_scenarios': ['b']})
                self.assertEqual({r.field for r in rows}, {'expected_scenarios'})
                self.assertEqual({r.impact for r in rows}, {BY_STAGE[stage]})

    def test_scenario_mappings_by_stage(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = model_rule(
                    self.model, stage, {'scenario_mappings': [mapping('a', 'p')]},
                    {'scenario_mappings': [mapping('b', 'p')]},
                )
                self.assertEqual({r.field for r in rows}, {'scenario_mappings'})
                self.assertEqual({r.impact for r in rows}, {BY_STAGE[stage]})

    def test_a_removed_name_lists_the_datasets_still_using_it(self):
        _, datasets, _ = build_tree(self.model, datasets=0)
        model_run = make('model_run', 'MR2')
        link(self.model, model_run, 'performs')
        for name, scenarios in (('Uses', ['a', 'c']), ('Other', ['c']), ('AlsoUses', ['a'])):
            link(model_run, make('dataset', name, scenarios=scenarios), 'produced')
        rows = model_rule(
            self.model, IN_PROGRESS, {'expected_scenarios': ['a', 'c']}, {'expected_scenarios': ['c']},
        )
        self.assertEqual([r.impact for r in rows], ['warning'])
        message = rows[0].message
        self.assertIn("'a'", message)
        self.assertIn('AlsoUses', message)
        self.assertIn('Uses', message)
        self.assertNotIn('Other', message)

    def test_removed_mapping_name_lists_datasets_too(self):
        model_run = make('model_run', 'MR')
        link(self.model, model_run, 'performs')
        link(model_run, make('dataset', 'D', scenarios=['a']), 'produced')
        rows = model_rule(
            self.model, IN_PROGRESS,
            {'scenario_mappings': [mapping('a', 'p')]}, {'scenario_mappings': []},
        )
        self.assertEqual([r.impact for r in rows], ['warning'])
        self.assertIn("dataset 'D'", rows[0].message)

    def test_planning_removed_name_is_info_and_names_the_scenario(self):
        rows = model_rule(self.model, PLANNING, {'expected_scenarios': ['a']}, {'expected_scenarios': []})
        self.assertEqual([r.impact for r in rows], ['info'])
        self.assertIn("'a'", rows[0].message)

    def test_a_rename_is_a_removal_plus_an_addition_in_one_row(self):
        rows = model_rule(self.model, PLANNING, {'expected_scenarios': ['a']}, {'expected_scenarios': ['b']})
        self.assertEqual(len(rows), 1)
        self.assertIn("'a'", rows[0].message)
        self.assertIn("'b'", rows[0].message)

    def test_an_added_name_does_not_look_at_datasets(self):
        model_run = make('model_run', 'MR')
        link(self.model, model_run, 'performs')
        link(model_run, make('dataset', 'D', scenarios=['a']), 'produced')
        rows = model_rule(self.model, IN_PROGRESS, {'expected_scenarios': ['a']}, {'expected_scenarios': ['a', 'b']})
        self.assertEqual([r.impact for r in rows], ['warning'])
        self.assertNotIn("dataset 'D'", rows[0].message)

    def test_a_name_still_in_the_other_field_is_not_removed(self):
        model_run = make('model_run', 'MR')
        link(self.model, model_run, 'performs')
        link(model_run, make('dataset', 'D', scenarios=['a']), 'produced')
        current = {'expected_scenarios': ['a'], 'scenario_mappings': [mapping('a', 'p')]}
        proposed = {'expected_scenarios': [], 'scenario_mappings': [mapping('a', 'p')]}
        rows = model_rule(self.model, IN_PROGRESS, current, proposed)
        self.assertEqual([r.impact for r in rows], ['warning'])
        self.assertNotIn("dataset 'D'", rows[0].message)

    def test_a_mapping_change_without_a_name_change_is_the_generic_row(self):
        rows = model_rule(
            self.model, IN_PROGRESS,
            {'scenario_mappings': [mapping('a', 'p')]}, {'scenario_mappings': [mapping('a', 'q')]},
        )
        self.assertEqual([(r.field, r.impact) for r in rows], [('scenario_mappings', 'warning')])
        self.assertIn('Structural', rows[0].message)

    def test_a_reorder_gives_no_row(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                self.assertEqual(model_rule(
                    self.model, stage, {'expected_scenarios': ['a', 'b']}, {'expected_scenarios': ['b', 'a']},
                ), [])
                self.assertEqual(model_rule(
                    self.model, stage,
                    {'scenario_mappings': [mapping('a', 'p'), mapping('b', 'q')]},
                    {'scenario_mappings': [mapping('b', 'q'), mapping('a', 'p')]},
                ), [])

    def test_a_duplicate_name_is_still_the_generic_row(self):
        rows = model_rule(self.model, PLANNING, {'expected_scenarios': ['a', 'a']}, {'expected_scenarios': ['a']})
        self.assertEqual([(r.field, r.impact) for r in rows], [('expected_scenarios', 'info')])
        self.assertIn('Structural', rows[0].message)

    def test_a_name_removed_from_one_field_but_kept_by_the_other_says_so(self):
        model_run = make('model_run', 'MR')
        link(self.model, model_run, 'performs')
        link(model_run, make('dataset', 'D', scenarios=['a']), 'produced')
        current = {'expected_scenarios': ['a'], 'scenario_mappings': [mapping('a', 'p')]}
        proposed = {'expected_scenarios': [], 'scenario_mappings': [mapping('a', 'p')]}
        (row,) = model_rule(self.model, IN_PROGRESS, current, proposed)
        self.assertIn('The name is still kept by scenario_mappings.', row.message)
        self.assertNotIn('No dataset', row.message)
        # The other direction names the other field.
        current = {'expected_scenarios': ['a'], 'scenario_mappings': [mapping('a', 'p')]}
        proposed = {'expected_scenarios': ['a'], 'scenario_mappings': []}
        (row,) = model_rule(self.model, IN_PROGRESS, current, proposed)
        self.assertIn('The name is still kept by expected_scenarios.', row.message)

    def test_a_removal_mixing_a_gone_name_and_a_kept_name_names_each_scenario(self):
        model_run = make('model_run', 'MR')
        link(self.model, model_run, 'performs')
        link(model_run, make('dataset', 'D', scenarios=['a']), 'produced')
        current = {'expected_scenarios': ['a', 'b'], 'scenario_mappings': [mapping('b', 'p')]}
        proposed = {'expected_scenarios': [], 'scenario_mappings': [mapping('b', 'p')]}
        (row,) = model_rule(self.model, IN_PROGRESS, current, proposed)
        self.assertIn("'a' is gone from both fields", row.message)
        self.assertIn("'b' is still kept by scenario_mappings", row.message)
        self.assertIn("Datasets still using 'a': dataset 'D' (scenarios: a).", row.message)
        self.assertNotIn('a removed scenario', row.message)

    def test_a_mixed_removal_with_no_dataset_using_the_gone_name_says_so(self):
        current = {'expected_scenarios': ['a', 'b'], 'scenario_mappings': [mapping('b', 'p')]}
        proposed = {'expected_scenarios': [], 'scenario_mappings': [mapping('b', 'p')]}
        (row,) = model_rule(self.model, PLANNING, current, proposed)
        self.assertIn("'a' is gone from both fields; 'b' is still kept by scenario_mappings.", row.message)
        self.assertIn("No dataset of the model uses 'a'.", row.message)

    def test_a_name_that_is_really_gone_still_says_no_dataset_uses_it(self):
        (row,) = model_rule(self.model, IN_PROGRESS, {'expected_scenarios': ['a']}, {'expected_scenarios': []})
        self.assertIn('No dataset of the model uses a removed scenario.', row.message)
        self.assertNotIn('still kept', row.message)

    def test_complete_is_a_conflict_that_says_reopen(self):
        rows = model_rule(self.model, COMPLETE, {'expected_scenarios': ['a']}, {'expected_scenarios': []})
        self.assertEqual([r.impact for r in rows], ['conflict'])
        self.assertIn('Reopen', rows[0].message)

    def test_unchanged_gives_no_row(self):
        same = {'expected_scenarios': ['a'], 'scenario_mappings': [mapping('a', 'p')]}
        self.assertEqual(model_rule(self.model, COMPLETE, same, dict(same)), [])

    def test_datasets_are_listed_through_bounded_queries(self):
        def count(datasets):
            model = make('model', f'MS{datasets}')
            model_run = make('model_run', f'MRS{datasets}')
            link(model, model_run, 'performs')
            for i in range(datasets):
                link(model_run, make('dataset', f'DS{datasets}-{i}', scenarios=['a']), 'produced')
            with CaptureQueriesContext(connection) as queries:
                model_rule(model, IN_PROGRESS, {'expected_scenarios': ['a']}, {'expected_scenarios': []})
            return len(queries)

        self.assertEqual(count(2), count(9))


class ModelEndToEndTest(TestCase):
    """Whole-flow checks through `plan_update` / `apply_update` with the team-link hook."""

    def setUp(self):
        ensure_family()
        self.project = make('project', 'P')
        self.run = make('project_run', 'R')
        link(self.project, self.run, 'runs')
        self.model = make('model', 'M', **without_name(valid_meta('M', modeling_team='Alpha')))
        link(self.run, self.model, 'requires')
        self.alpha = make('team', 'Alpha', description='d', members=[])
        self.beta = make('team', 'Beta', description='d', members=[])
        for team in (self.alpha, self.beta):
            link(self.project, team, '_contains')
        link(self.alpha, self.model, 'affiliated')

    def affiliated_team(self):
        return EntityRelationship.objects.get(target=self.model, label='affiliated').source.name

    def test_an_in_progress_team_change_writes_nothing_until_confirmed(self):
        link(self.model, make('model_run', 'MR'), 'performs')
        proposed = valid_meta('M', modeling_team='Beta')
        plan = plan_update(self.model, proposed)
        self.assertEqual([(r.field, r.impact) for r in plan.impacts], [('modeling_team', 'warning')])
        refused = apply_update(self.model, proposed)
        self.assertEqual(refused.reason, 'unconfirmed')
        self.assertEqual(Entity.objects.get(pk=self.model.pk).current_version.metadata['modeling_team'], 'Alpha')
        self.assertEqual(self.affiliated_team(), 'Alpha')

    def test_a_confirmed_in_progress_team_change_relinks_the_affiliated_edge(self):
        link(self.model, make('model_run', 'MR'), 'performs')
        result = apply_update(self.model, valid_meta('M', modeling_team='Beta'), confirm_warnings=True)
        self.assertTrue(result.ok)
        self.assertEqual(Entity.objects.get(pk=self.model.pk).current_version.metadata['modeling_team'], 'Beta')
        self.assertEqual(self.affiliated_team(), 'Beta')

    def test_a_planning_structural_edit_is_only_info_and_needs_no_confirm(self):
        proposed = valid_meta('M', modeling_team='Alpha', requirements={'cpu': 8})
        plan = plan_update(self.model, proposed)
        self.assertEqual([(r.field, r.impact) for r in plan.impacts], [('requirements', 'info')])
        self.assertTrue(plan.can_apply)
        self.assertFalse(plan.needs_confirm)
        self.assertTrue(apply_update(self.model, proposed).ok)


class ModelAssumptionsTest(TestCase):
    def setUp(self):
        self.model = make('model', 'M')

    def test_assumptions_are_key_non_structural(self):
        self.assertIs(field_rules.field_type('model', 'assumptions'), FieldType.KEY)
        self.assertNotIn('assumptions', model_rules.RULES)

    def test_by_stage(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = model_rule(self.model, stage, {'assumptions': ['a']}, {'assumptions': ['b']})
                self.assertEqual([(r.field, r.impact) for r in rows], [('assumptions', BY_STAGE[stage])])
                self.assertIn('Key Non-structural', rows[0].message)

    def test_unchanged_gives_no_row(self):
        self.assertEqual(model_rule(self.model, COMPLETE, {'assumptions': ['a']}, {'assumptions': ['a']}), [])


class ModelNonStructuralFieldsTest(TestCase):
    def test_display_name_type_description_and_other_never_give_a_row(self):
        model = make('model', 'M')
        for name, (old, new) in {
            'display_name': ('A', 'B'), 'type': ('x', 'y'), 'description': ('a', 'b'),
            'other': ({'k': 1}, {'k': 2}),
        }.items():
            self.assertIs(field_rules.field_type('model', name), FieldType.NON_STRUCTURAL)
            self.assertNotIn(name, model_rules.RULES)
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    self.assertEqual(model_rule(model, stage, {name: old}, {name: new}), [])


class ModelDateRuleIsSeparateTest(TestCase):
    def test_a_date_change_is_left_to_the_date_rule_and_gives_no_model_rule_row(self):
        model = make('model', 'M', scheduled_start='2026-01-01', scheduled_end='2026-06-30')
        rows = model_rule(
            model, PLANNING, {'scheduled_end': '2026-06-30'}, {'scheduled_end': '2026-06-30'},
        )
        self.assertEqual(rows, [])
        self.assertNotIn('scheduled_start', model_rules.RULES)
        self.assertNotIn('scheduled_end', model_rules.RULES)

    def test_name_and_dates_in_one_submit_each_appear_once(self):
        model = make('model', 'M', scheduled_start='2026-01-01', scheduled_end='2026-06-30')
        task = make('task', 'T', scheduled_end='2026-06-20')
        model_run = make('model_run', 'MR')
        dataset = make('dataset', 'D')
        link(model, model_run, 'performs')
        link(model_run, dataset, 'produced')
        link(dataset, task, 'used')
        current = {'name': 'M', 'scheduled_start': '2026-01-01', 'scheduled_end': '2026-06-30'}
        proposed = {**current, 'name': 'N', 'scheduled_end': '2026-06-10'}
        rows = model_rule(model, IN_PROGRESS, current, proposed)
        self.assertEqual(sum(1 for r in rows if r.field == 'name'), 1)
        self.assertTrue(any(r.kind == 'task' for r in rows))


class ModelCompleteEditableTest(TestCase):
    NON_STRUCTURAL = {'display_name', 'type', 'description', 'other'}

    def test_lists_the_non_structural_fields_and_the_allowed_exceptions_sorted(self):
        self.assertEqual(
            complete_editable('model'),
            ['description', 'display_name', 'modeling_team', 'name', 'other', 'type'],
        )

    def test_exactly_the_non_structural_fields_plus_the_marked_exceptions(self):
        non_structural = {
            name for name, ftype in model_rules.TYPES.items() if ftype is FieldType.NON_STRUCTURAL
        }
        marked = {
            name for name, rule in model_rules.RULES.items()
            if getattr(rule, 'allowed_when_complete', False)
        }
        self.assertEqual(non_structural, self.NON_STRUCTURAL)
        self.assertEqual(marked, {'name', 'modeling_team'})
        self.assertEqual(complete_editable('model'), sorted(non_structural | marked))

    def test_every_locked_field_conflicts_while_complete(self):
        model = Entity(family='default', kind='model', name='M')
        locked = [n for n in model_rules.TYPES if n not in complete_editable('model')]
        values = {
            'assumptions': (['a'], ['b']), 'requirements': ({'a': 1}, {'a': 2}),
            'scheduled_start': ('2026-01-01', '2026-02-01'), 'scheduled_end': ('2026-01-01', '2026-02-01'),
            'expected_scenarios': (['a'], ['b']),
            'scenario_mappings': ([mapping('a', 'p')], [mapping('b', 'p')]),
        }
        self.assertEqual(set(locked), set(values))
        for name in locked:
            old, new = values[name]
            with self.subTest(field=name):
                rows = evaluate(model, COMPLETE, {name: old}, {name: new}, Context(today=TODAY))
                self.assertIn('conflict', [r.impact for r in rows])

    def test_the_editable_fields_do_not_conflict_while_complete(self):
        model = Entity(family='default', kind='model', name='M')
        for name in complete_editable('model'):
            with self.subTest(field=name):
                rows = evaluate(model, COMPLETE, {name: 'a'}, {name: 'b'}, Context(today=TODAY))
                self.assertNotIn('conflict', [r.impact for r in rows])
