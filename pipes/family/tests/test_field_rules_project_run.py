"""Project run field rules (ADR 0038 §4, project run rows): one test per row and stage.

`name` is allowed at every stage; `scenarios` are compared by name; `requirements` are Structural by
stage and list the models of the run; `topology` is compared per handoff (by `from_model`/`to_model`
and position inside the pair); `assumptions` follow the type table; `description` never gives a row.
"""
from datetime import date

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from pipes.domain.helpers.entity_update import plan_update
from pipes.domain.helpers.stage import COMPLETE, IN_PROGRESS, PLANNING
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.contrib.default.policies import field_rules
from pipes.family.contrib.default.policies.field_rules import (
    Context, FieldType, complete_editable, complete_editable_labels, evaluate,
)
from pipes.family.contrib.default.policies.field_rules import project_run as run_rules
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


def run_rule(entity, stage, current, proposed):
    return evaluate(entity, stage, current, proposed, ctx(entity))


def impacts(rows):
    return sorted(r.impact for r in rows)


def handoff(description='data', start='2026-03-01', end='2026-03-15', notes=''):
    return {'description': description, 'scheduled_start': start, 'scheduled_end': end, 'notes': notes}


def entry(from_model, to_model, *handoffs):
    return {'from_model': from_model, 'to_model': to_model, 'handoffs': list(handoffs)}


class ProjectRunNameTest(TestCase):
    def setUp(self):
        self.run = make('project_run', 'R')

    def test_allowed_at_every_stage_as_info(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = run_rule(self.run, stage, {'name': 'R'}, {'name': 'S'})
                self.assertEqual([(r.field, r.impact) for r in rows], [('name', 'info')])
                self.assertEqual(rows[0].current_value, 'R')

    def test_the_row_lists_the_number_of_models_and_tasks_under_the_run(self):
        model_a, model_b = make('model', 'A'), make('model', 'B')
        link(self.run, model_a, 'requires')
        link(self.run, model_b, 'requires')
        model_run = make('model_run', 'MR')
        link(model_a, model_run, 'performs')
        dataset = make('dataset', 'D')
        link(model_run, dataset, 'produced')
        link(dataset, make('task', 'T'), 'used')
        rows = run_rule(self.run, PLANNING, {'name': 'R'}, {'name': 'S'})
        self.assertIn('2 models', rows[0].message)
        self.assertIn('1 task', rows[0].message)
        self.assertNotIn('1 tasks', rows[0].message)

    def test_one_model_is_singular(self):
        link(self.run, make('model', 'A'), 'requires')
        rows = run_rule(self.run, PLANNING, {'name': 'R'}, {'name': 'S'})
        self.assertIn('1 model ', rows[0].message)
        self.assertIn('0 tasks', rows[0].message)

    def test_nothing_under_the_run(self):
        rows = run_rule(self.run, PLANNING, {'name': 'R'}, {'name': 'S'})
        self.assertIn('No model or task', rows[0].message)

    def test_a_team_is_not_counted(self):
        link(self.run, make('team', 'T'), '_contains')
        rows = run_rule(self.run, PLANNING, {'name': 'R'}, {'name': 'S'})
        self.assertIn('No model or task', rows[0].message)

    def test_unchanged_name_gives_no_row(self):
        self.assertEqual(run_rule(self.run, COMPLETE, {'name': 'R'}, {'name': 'R'}), [])

    def test_the_rule_is_marked_allowed_when_complete(self):
        self.assertTrue(run_rules.RULES['name'].allowed_when_complete)


class ProjectRunAssumptionsTest(TestCase):
    def setUp(self):
        self.run = make('project_run', 'R')

    def test_assumptions_are_key_non_structural(self):
        self.assertIs(field_rules.field_type('project_run', 'assumptions'), FieldType.KEY)

    def test_by_stage(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = run_rule(self.run, stage, {'assumptions': ['a']}, {'assumptions': ['b']})
                self.assertEqual([(r.field, r.impact) for r in rows], [('assumptions', BY_STAGE[stage])])
                self.assertIn('Key Non-structural', rows[0].message)

    def test_unchanged_gives_no_row(self):
        self.assertEqual(run_rule(self.run, COMPLETE, {'assumptions': ['a']}, {'assumptions': ['a']}), [])

    def test_no_rule_is_registered(self):
        self.assertNotIn('assumptions', run_rules.RULES)


class ProjectRunDescriptionTest(TestCase):
    def test_never_gives_a_row(self):
        run = make('project_run', 'R')
        for stage in STAGES:
            with self.subTest(stage=stage):
                self.assertEqual(run_rule(run, stage, {'description': 'a'}, {'description': 'b'}), [])

    def test_no_rule_is_registered(self):
        self.assertNotIn('description', run_rules.RULES)


class ProjectRunRequirementsTest(TestCase):
    def setUp(self):
        self.run = make('project_run', 'R')
        link(self.run, make('model', 'Zeta'), 'requires')
        link(self.run, make('model', 'Alpha'), 'requires')

    def rows(self, stage, old=None, new=None):
        old = {'cap': 1} if old is None else old
        new = {'cap': 2} if new is None else new
        return run_rule(self.run, stage, {'requirements': old}, {'requirements': new})

    def test_by_stage(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.rows(stage)
                self.assertEqual([(r.field, r.impact) for r in rows], [('requirements', BY_STAGE[stage])])
                self.assertIn('Structural', rows[0].message)

    def test_the_row_lists_the_models_of_the_run_by_name(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                message = self.rows(stage)[0].message
                self.assertIn('Alpha', message)
                self.assertIn('Zeta', message)
                self.assertLess(message.index('Alpha'), message.index('Zeta'))

    def test_a_run_without_models_says_so(self):
        run = make('project_run', 'Empty')
        rows = run_rule(run, PLANNING, {'requirements': {}}, {'requirements': {'a': 1}})
        self.assertIn('No model', rows[0].message)

    def test_complete_says_how_to_go_on(self):
        self.assertIn('Reopen', self.rows(COMPLETE)[0].message)

    def test_unchanged_gives_no_row(self):
        for stage in STAGES:
            self.assertEqual(self.rows(stage, {'a': 1}, {'a': 1}), [])

    def test_a_long_model_list_is_cut(self):
        run = make('project_run', 'Big')
        for i in range(15):
            link(run, make('model', f'Model{i:02d}'), 'requires')
        message = run_rule(run, PLANNING, {'requirements': {}}, {'requirements': {'a': 1}})[0].message
        self.assertIn('and 5 more', message)


class ProjectRunScenariosTest(TestCase):
    def setUp(self):
        self.run = make('project_run', 'R', scenarios=['base', 'high'])
        self.m1 = make('model', 'M1', scenario_mappings=[
            {'model_scenario': 'm-base', 'project_scenarios': ['base']},
            {'model_scenario': 'm-high', 'project_scenarios': ['high', 'base']},
        ])
        self.m2 = make('model', 'M2', scenario_mappings=[
            {'model_scenario': 'x', 'project_scenarios': ['high']},
        ])
        link(self.run, self.m1, 'requires')
        link(self.run, self.m2, 'requires')

    def rows(self, stage, old, new):
        return run_rule(self.run, stage, {'scenarios': old}, {'scenarios': new})

    def test_an_added_name_by_stage(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.rows(stage, ['base'], ['base', 'low'])
                self.assertEqual([(r.field, r.impact) for r in rows], [('scenarios', BY_STAGE[stage])])
                self.assertIn("'low'", rows[0].message)

    def test_a_removed_name_by_stage(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.rows(stage, ['base', 'low'], ['base'])
                self.assertEqual(impacts(rows), [BY_STAGE[stage]])
                self.assertIn("'low'", rows[0].message)

    def test_a_rename_is_a_removal_plus_an_addition(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.rows(stage, ['base'], ['baseline'])
                self.assertEqual(impacts(rows), [BY_STAGE[stage]] * 2)
                text = ' '.join(r.message for r in rows)
                self.assertIn("'base'", text)
                self.assertIn("'baseline'", text)

    def test_a_removal_lists_the_models_that_map_the_name(self):
        rows = self.rows(IN_PROGRESS, ['base', 'high'], ['high'])
        self.assertEqual(len(rows), 1)
        message = rows[0].message
        self.assertIn("model 'M1'", message)
        self.assertIn('scenario_mappings', message)
        self.assertIn('m-base', message)
        self.assertIn('m-high', message)
        self.assertNotIn("'M2'", message)

    def test_a_removal_lists_only_the_users_of_that_name(self):
        rows = self.rows(PLANNING, ['high', 'base'], ['base'])
        self.assertIn("model 'M2'", rows[0].message)
        self.assertIn("model 'M1'", rows[0].message)

    def test_a_removed_name_no_model_uses_says_so(self):
        rows = self.rows(PLANNING, ['unused'], [])
        self.assertIn('No model of the run uses it', rows[0].message)

    def test_an_added_name_lists_nothing(self):
        rows = self.rows(PLANNING, ['base'], ['base', 'new'])
        self.assertNotIn("model 'M1'", rows[0].message)

    def test_each_removed_name_has_its_own_row(self):
        rows = self.rows(IN_PROGRESS, ['base', 'high'], [])
        self.assertEqual(len(rows), 2)

    def test_a_model_outside_the_run_is_not_listed(self):
        other_run = make('project_run', 'Other')
        link(other_run, make('model', 'Foreign', scenario_mappings=[
            {'model_scenario': 'f', 'project_scenarios': ['base']}]), 'requires')
        rows = self.rows(PLANNING, ['base'], [])
        self.assertNotIn('Foreign', rows[0].message)

    def test_a_reorder_of_plain_names_gives_no_row(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                self.assertEqual(self.rows(stage, ['a', 'b'], ['b', 'a']), [])

    def test_a_duplicate_is_still_a_stage_row(self):
        rows = self.rows(COMPLETE, ['a', 'a'], ['a'])
        self.assertEqual(impacts(rows), ['conflict'])
        self.assertIn('Structural', rows[0].message)

    def test_a_removed_name_whose_mapping_has_no_model_scenario_is_not_printed_as_none(self):
        link(self.run, make('model', 'M3', scenario_mappings=[{'project_scenarios': ['legacy']}]), 'requires')
        rows = self.rows(IN_PROGRESS, ['legacy'], [])
        self.assertIn("model 'M3'", rows[0].message)
        self.assertNotIn('None', rows[0].message)
        self.assertIn('(unnamed)', rows[0].message)

    def test_unchanged_scenarios_give_no_row(self):
        for stage in STAGES:
            self.assertEqual(self.rows(stage, ['base'], ['base']), [])

    def test_an_unreadable_list_falls_back_to_the_type_rule(self):
        rows = self.rows(IN_PROGRESS, [1, 2], [3])
        self.assertEqual(impacts(rows), ['warning'])
        self.assertIn('Structural', rows[0].message)

    def test_the_query_count_does_not_depend_on_the_number_of_models(self):
        self.assertEqual(self._query_count(2), self._query_count(12))

    def _query_count(self, models):
        run = make('project_run', f'Q{models}')
        for i in range(models):
            link(run, make('model', f'Q{models}-{i}', scenario_mappings=[
                {'model_scenario': 'm', 'project_scenarios': ['base']}]), 'requires')
        context = ctx(run)
        with CaptureQueriesContext(connection) as queries:
            evaluate(run, IN_PROGRESS, {'scenarios': ['base', 'x']}, {'scenarios': []}, context)
        return len(queries)


class ProjectRunTopologyTest(TestCase):
    def setUp(self):
        self.run = make('project_run', 'R', scheduled_start='2026-01-01', scheduled_end='2026-12-31')
        self.old = [entry('A', 'B', handoff('d1', '2026-03-01', '2026-03-15'), handoff('d2', '', '2026-04-01'))]

    def rows(self, stage, old, new, **extra):
        base = {'scheduled_start': '2026-01-01', 'scheduled_end': '2026-12-31'}
        base.update(extra)
        return run_rule(self.run, stage, {**base, 'topology': old}, {**base, 'topology': new})

    def topology_rows(self, rows):
        return [r for r in rows if r.field == 'topology']

    def structural(self, rows):
        return [r for r in self.topology_rows(rows) if 'falls outside' not in r.message]

    def test_a_changed_from_model_by_stage(self):
        # An entry re-pointed to another source: the old pair goes, the new pair comes.
        new = [entry('X', 'B', *self.old[0]['handoffs'])]
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.topology_rows(self.rows(stage, self.old, new))
                self.assertEqual(impacts(rows), [BY_STAGE[stage]] * 2)

    def test_a_changed_to_model_by_stage(self):
        new = [entry('A', 'Y', *self.old[0]['handoffs'])]
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.topology_rows(self.rows(stage, self.old, new))
                self.assertEqual(impacts(rows), [BY_STAGE[stage]] * 2)

    def test_an_added_entry_by_stage(self):
        new = self.old + [entry('B', 'C', handoff())]
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.topology_rows(self.rows(stage, self.old, new))
                self.assertEqual(impacts(rows), [BY_STAGE[stage]])
                self.assertIn('B', rows[0].message)
                self.assertIn('C', rows[0].message)
                self.assertIn('added', rows[0].message)

    def test_an_added_entry_without_handoffs_is_still_a_change(self):
        new = self.old + [entry('B', 'C')]
        rows = self.topology_rows(self.rows(IN_PROGRESS, self.old, new))
        self.assertEqual(impacts(rows), ['warning'])

    def test_a_removed_entry_by_stage(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.topology_rows(self.rows(stage, self.old, []))
                self.assertEqual(impacts(rows), [BY_STAGE[stage]])
                self.assertIn('removed', rows[0].message)

    def test_a_changed_handoff_end_by_stage(self):
        new = [entry('A', 'B', handoff('d1', '2026-03-01', '2026-03-20'), self.old[0]['handoffs'][1])]
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.topology_rows(self.rows(stage, self.old, new))
                self.assertEqual([r.impact for r in rows], [BY_STAGE[stage]])
                self.assertIn('scheduled_end', rows[0].message)
                self.assertIn('2026-03-20', rows[0].message)

    def test_a_changed_handoff_start_by_stage(self):
        new = [entry('A', 'B', handoff('d1', '2026-03-05', '2026-03-15'), self.old[0]['handoffs'][1])]
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.topology_rows(self.rows(stage, self.old, new))
                self.assertEqual([r.impact for r in rows], [BY_STAGE[stage]])
                self.assertIn('scheduled_start', rows[0].message)

    def test_a_handoff_start_set_from_empty_is_a_date_change(self):
        new = [entry('A', 'B', self.old[0]['handoffs'][0], handoff('d2', '2026-03-30', '2026-04-01'))]
        rows = self.topology_rows(self.rows(IN_PROGRESS, self.old, new))
        self.assertEqual(impacts(rows), ['warning'])

    def test_only_the_changed_handoff_gets_a_row(self):
        new = [entry('A', 'B', self.old[0]['handoffs'][0], handoff('d2', '', '2026-04-02'))]
        rows = self.topology_rows(self.rows(PLANNING, self.old, new))
        self.assertEqual(len(rows), 1)
        self.assertIn('handoff 2', rows[0].message)

    def test_an_added_handoff_in_an_existing_pair_is_structural(self):
        new = [entry('A', 'B', *self.old[0]['handoffs'], handoff('d3', '2026-05-01', '2026-05-05'))]
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.topology_rows(self.rows(stage, self.old, new))
                self.assertEqual([r.impact for r in rows], [BY_STAGE[stage]])
                self.assertIn('added', rows[0].message)

    def test_a_removed_handoff_in_an_existing_pair_is_structural(self):
        new = [entry('A', 'B', self.old[0]['handoffs'][0])]
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.topology_rows(self.rows(stage, self.old, new))
                self.assertEqual([r.impact for r in rows], [BY_STAGE[stage]])
                self.assertIn('removed', rows[0].message)

    def test_a_description_or_notes_change_alone_gives_no_row_at_any_stage(self):
        new = [entry(
            'A', 'B', handoff('other words', '2026-03-01', '2026-03-15', 'new note'),
            self.old[0]['handoffs'][1],
        )]
        for stage in STAGES:
            with self.subTest(stage=stage):
                self.assertEqual(self.rows(stage, self.old, new), [])

    def test_a_description_change_beside_a_date_change_gives_one_row(self):
        new = [entry('A', 'B', handoff('words', '2026-03-01', '2026-03-20'), self.old[0]['handoffs'][1])]
        self.assertEqual(len(self.topology_rows(self.rows(IN_PROGRESS, self.old, new))), 1)

    def test_a_date_with_a_time_part_only_is_not_a_change(self):
        new = [entry('A', 'B', handoff('d1', '2026-03-01T00:00:00', '2026-03-15T09:30:00'), self.old[0]['handoffs'][1])]
        self.assertEqual(self.rows(PLANNING, self.old, new), [])

    def test_complete_an_extra_key_on_a_handoff_conflicts(self):
        new = [entry('A', 'B', {**self.old[0]['handoffs'][0], 'owner': 'x'}, self.old[0]['handoffs'][1])]
        rows = self.rows(COMPLETE, self.old, new)
        self.assertEqual(impacts(self.topology_rows(rows)), ['conflict'])

    def test_complete_an_extra_key_on_a_topology_entry_conflicts(self):
        new = [{**self.old[0], 'label': 'x'}]
        self.assertEqual(impacts(self.topology_rows(self.rows(COMPLETE, self.old, new))), ['conflict'])

    def test_complete_an_extra_empty_entry_for_an_existing_pair_conflicts(self):
        new = [self.old[0], entry('A', 'B')]
        self.assertEqual(impacts(self.topology_rows(self.rows(COMPLETE, self.old, new))), ['conflict'])

    def test_complete_a_date_changed_only_in_its_time_part_conflicts(self):
        new = [entry('A', 'B', handoff('d1', '2026-03-01T00:00:00', '2026-03-15'), self.old[0]['handoffs'][1])]
        self.assertEqual(impacts(self.topology_rows(self.rows(COMPLETE, self.old, new))), ['conflict'])

    def test_complete_a_description_and_notes_change_stays_allowed_beside_exact_items(self):
        new = [entry('A', 'B', handoff('words', '2026-03-01', '2026-03-15', 'note'), self.old[0]['handoffs'][1])]
        self.assertEqual(self.rows(COMPLETE, self.old, new), [])

    def test_complete_a_reorder_of_handoffs_and_entries_still_gives_no_row(self):
        two = [entry('A', 'B', handoff('x'), handoff('y', '2026-05-01', '2026-05-02')), entry('B', 'C', handoff('z'))]
        swapped = [entry('B', 'C', handoff('z')), entry('A', 'B', handoff('y', '2026-05-01', '2026-05-02'), handoff('x'))]
        self.assertEqual(self.rows(COMPLETE, two, swapped), [])

    def test_complete_a_conflict_is_not_repeated_when_a_row_already_conflicts(self):
        new = [entry('A', 'B', {**handoff('d1', '2026-03-01', '2026-03-20'), 'owner': 'x'}, self.old[0]['handoffs'][1])]
        self.assertEqual(impacts(self.topology_rows(self.rows(COMPLETE, self.old, new))), ['conflict'])

    def test_in_progress_and_planning_keep_ignoring_the_extra_keys(self):
        new = [{**entry('A', 'B', {**self.old[0]['handoffs'][0], 'owner': 'x'}, self.old[0]['handoffs'][1]), 'label': 'y'}]
        for stage in (PLANNING, IN_PROGRESS):
            with self.subTest(stage=stage):
                self.assertEqual(self.rows(stage, self.old, new), [])

    def test_a_reorder_of_entries_is_no_change(self):
        old = [entry('A', 'B', handoff()), entry('B', 'C', handoff('x', '2026-05-01', '2026-05-02'))]
        self.assertEqual(self.rows(COMPLETE, old, list(reversed(old))), [])

    def test_unchanged_topology_gives_no_row(self):
        for stage in STAGES:
            self.assertEqual(self.rows(stage, self.old, [dict(e) for e in self.old]), [])

    def test_identical_handoffs_are_matched_whatever_their_position(self):
        # Swapping the two handoffs of a pair changes nothing: each one still exists unchanged.
        new = [entry('A', 'B', self.old[0]['handoffs'][1], self.old[0]['handoffs'][0])]
        for stage in STAGES:
            with self.subTest(stage=stage):
                self.assertEqual(self.rows(stage, self.old, new), [])

    def test_the_rest_are_matched_by_position_inside_a_pair(self):
        # Both handoffs change their dates: they pair up by position.
        new = [entry('A', 'B', handoff('d1', '2026-03-02', '2026-03-16'), handoff('d2', '', '2026-04-02'))]
        rows = self.topology_rows(self.rows(PLANNING, self.old, new))
        self.assertEqual(len(rows), 2)
        self.assertIn('handoff 1', rows[0].message)
        self.assertIn('handoff 2', rows[1].message)

    def test_a_handoff_inserted_in_the_middle_is_one_addition(self):
        h1, h2 = self.old[0]['handoffs']
        h3 = handoff('d3', '2026-05-01', '2026-05-05')
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.topology_rows(self.rows(stage, self.old, [entry('A', 'B', h1, h3, h2)]))
                self.assertEqual([r.impact for r in rows], [BY_STAGE[stage]])
                self.assertIn('handoff 2', rows[0].message)
                self.assertIn('added', rows[0].message)
                self.assertNotIn('moves', rows[0].message)

    def test_deleting_the_first_handoff_is_one_removal(self):
        h1, h2 = self.old[0]['handoffs']
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.topology_rows(self.rows(stage, self.old, [entry('A', 'B', h2)]))
                self.assertEqual([r.impact for r in rows], [BY_STAGE[stage]])
                self.assertIn('handoff 1', rows[0].message)
                self.assertIn('removed', rows[0].message)

    def test_an_untouched_handoff_outside_the_run_range_gets_no_upward_row_when_another_is_inserted(self):
        late = handoff('late', '2026-11-01', '2027-02-01')
        old = [entry('A', 'B', handoff('d1', '2026-03-01', '2026-03-15'), late)]
        new = [entry('A', 'B', old[0]['handoffs'][0], handoff('d3', '2026-05-01', '2026-05-05'), late)]
        for stage in (PLANNING, IN_PROGRESS):
            with self.subTest(stage=stage):
                rows = self.topology_rows(self.rows(stage, old, new))
                self.assertEqual(len(rows), 1)
                self.assertNotIn('falls outside', rows[0].message)

    def test_a_handoff_changed_beside_an_insertion_is_one_change_and_one_addition(self):
        h1, h2 = self.old[0]['handoffs']
        moved = handoff('d1', '2026-03-02', '2026-03-15')
        new = [entry('A', 'B', moved, handoff('d3', '2026-05-01', '2026-05-05'), h2)]
        rows = self.topology_rows(self.rows(PLANNING, self.old, new))
        self.assertEqual(len(rows), 2)
        self.assertIn('moves', rows[0].message)
        self.assertIn('added', rows[1].message)

    def test_the_other_pairs_do_not_matter(self):
        old = self.old + [entry('B', 'C', handoff('x', '2026-05-01', '2026-05-02'))]
        new = [self.old[0], entry('B', 'C', handoff('x', '2026-05-01', '2026-05-03'))]
        rows = self.topology_rows(self.rows(PLANNING, old, new))
        self.assertEqual(len(rows), 1)
        self.assertIn('B', rows[0].message)
        self.assertIn('C', rows[0].message)

    def test_the_stage_row_at_complete_says_how_to_go_on(self):
        rows = self.rows(COMPLETE, self.old, [])
        self.assertIn('Reopen', rows[0].message)

    def test_a_missing_topology_counts_as_empty(self):
        rows = run_rule(self.run, PLANNING, {'topology': self.old}, {})
        self.assertEqual(impacts(rows), ['info'])
        self.assertEqual(run_rule(self.run, PLANNING, {}, {'topology': []}), [])

    def test_an_unreadable_topology_falls_back_to_the_type_rule(self):
        rows = self.rows(IN_PROGRESS, self.old, 'oops')
        self.assertEqual(impacts(rows), ['warning'])
        self.assertIn('Structural', rows[0].message)

    # --- the upward rule against the run's own range

    def test_a_handoff_date_outside_the_run_range_adds_an_upward_row(self):
        new = [entry('A', 'B', handoff('d1', '2026-03-01', '2027-01-15'), self.old[0]['handoffs'][1])]
        for stage, impact in ((PLANNING, 'info'), (IN_PROGRESS, 'warning')):
            with self.subTest(stage=stage):
                rows = self.topology_rows(self.rows(stage, self.old, new))
                self.assertEqual(sorted(r.impact for r in rows), [impact, impact])
                outside = [r for r in rows if 'falls outside' in r.message]
                self.assertEqual(len(outside), 1)
                self.assertIn('2027-01-15', outside[0].message)
                self.assertIn('2026-12-31', outside[0].message)

    def test_a_handoff_start_before_the_run_start_is_outside(self):
        new = [entry('A', 'B', handoff('d1', '2025-12-01', '2026-03-15'), self.old[0]['handoffs'][1])]
        rows = self.topology_rows(self.rows(IN_PROGRESS, self.old, new))
        outside = [r for r in rows if 'falls outside' in r.message]
        self.assertEqual([r.impact for r in outside], ['warning'])
        self.assertIn('2025-12-01', outside[0].message)

    def test_one_row_per_offending_handoff_date(self):
        new = [entry('A', 'B', handoff('d1', '2025-12-01', '2027-01-15'), self.old[0]['handoffs'][1])]
        rows = self.topology_rows(self.rows(IN_PROGRESS, self.old, new))
        self.assertEqual(len([r for r in rows if 'falls outside' in r.message]), 2)

    def test_an_unchanged_outside_date_is_not_repeated(self):
        old = [entry('A', 'B', handoff('d1', '2026-03-01', '2027-01-15'))]
        new = [entry('A', 'B', handoff('d1', '2026-03-01', '2027-01-15', 'a note'), handoff('d2', '2026-04-01', '2026-04-02'))]
        rows = self.topology_rows(self.rows(IN_PROGRESS, old, new))
        self.assertFalse([r for r in rows if 'falls outside' in r.message])

    def test_a_description_change_never_triggers_the_upward_rule(self):
        old = [entry('A', 'B', handoff('d1', '2026-03-01', '2027-01-15'))]
        new = [entry('A', 'B', handoff('words', '2026-03-01', '2027-01-15'))]
        self.assertEqual(self.rows(IN_PROGRESS, old, new), [])

    def test_a_handoff_inside_the_range_has_no_upward_row(self):
        new = [entry('A', 'B', handoff('d1', '2026-01-01', '2026-12-31'), self.old[0]['handoffs'][1])]
        rows = self.topology_rows(self.rows(PLANNING, self.old, new))
        self.assertEqual(len(rows), 1)
        self.assertNotIn('falls outside', rows[0].message)

    def test_an_added_pair_is_checked_against_the_range(self):
        new = self.old + [entry('B', 'C', handoff('x', '2026-05-01', '2027-02-01'))]
        rows = self.topology_rows(self.rows(IN_PROGRESS, self.old, new))
        self.assertEqual(len([r for r in rows if 'falls outside' in r.message]), 1)

    def test_a_complete_run_gets_only_the_conflict(self):
        new = [entry('A', 'B', handoff('d1', '2026-03-01', '2027-01-15'), self.old[0]['handoffs'][1])]
        rows = self.topology_rows(self.rows(COMPLETE, self.old, new))
        self.assertEqual(impacts(rows), ['conflict'])

    def test_the_range_is_the_proposed_one_when_the_run_dates_change_too(self):
        new = [entry('A', 'B', handoff('d1', '2026-03-01', '2027-01-15'), self.old[0]['handoffs'][1])]
        rows = run_rule(
            self.run, PLANNING,
            {'topology': self.old, 'scheduled_start': '2026-01-01', 'scheduled_end': '2026-12-31'},
            {'topology': new, 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-06-30'},
        )
        self.assertFalse([r for r in rows if r.field == 'topology' and 'falls outside' in r.message])

    def test_a_run_without_dates_has_no_range(self):
        run = make('project_run', 'NoDates')
        new = [entry('A', 'B', handoff('d1', '2026-03-01', '2099-01-15'))]
        rows = run_rule(run, PLANNING, {'topology': []}, {'topology': new})
        self.assertFalse([r for r in rows if 'falls outside' in r.message])

    def test_topology_is_complete_partly_allowed_with_a_note(self):
        rule = run_rules.RULES['topology']
        self.assertFalse(getattr(rule, 'allowed_when_complete', False))
        self.assertIn('description', rule.complete_note)
        self.assertIn('notes', rule.complete_note)

    def test_the_query_count_does_not_depend_on_the_number_of_handoffs(self):
        def count(n):
            run = make('project_run', f'T{n}', scheduled_start='2026-01-01', scheduled_end='2026-12-31')
            old = [entry('A', 'B', *[handoff(f'd{i}') for i in range(n)])]
            new = [entry('A', 'B', *[handoff(f'd{i}', '2026-03-02', '2027-03-15') for i in range(n)])]
            context = ctx(run)
            with CaptureQueriesContext(connection) as queries:
                evaluate(run, IN_PROGRESS, {'topology': old, 'scheduled_start': '2026-01-01', 'scheduled_end': '2026-12-31'},
                         {'topology': new, 'scheduled_start': '2026-01-01', 'scheduled_end': '2026-12-31'}, context)
            return len(queries)

        self.assertEqual(count(1), count(8))


class ProjectRunWithDateRuleTest(TestCase):
    """name keeps working in the same submit as the date rule."""

    def setUp(self):
        ensure_family()
        self.project = make('project', 'P', scheduled_start='2026-01-01', scheduled_end='2026-12-31')
        self.current = {'name': 'R', 'scheduled_start': '2026-02-01', 'scheduled_end': '2026-11-30'}
        self.run = make('project_run', 'R', **{k: v for k, v in self.current.items() if k != 'name'})
        link(self.project, self.run, 'runs')
        link(self.run, make('model', 'M', scheduled_end='2026-11-01'), 'requires')

    def test_complete_name_allowed_while_the_date_conflicts(self):
        proposed = {**self.current, 'name': 'S', 'scheduled_end': '2026-10-31'}
        rows = run_rule(self.run, COMPLETE, self.current, proposed)
        self.assertEqual(
            sorted((r.field, r.impact) for r in rows),
            [('name', 'info'), ('scheduled_end', 'conflict')],
        )

    def test_complete_name_alone_applies(self):
        plan = plan_update(self.run, {**self.current, 'name': 'S'}, ctx=ctx(self.run), stage=COMPLETE)
        self.assertTrue(plan.can_apply)
        self.assertFalse(plan.needs_confirm)

    def test_in_progress_name_and_date_rows_together(self):
        proposed = {**self.current, 'name': 'S', 'scheduled_end': '2026-10-31'}
        rows = run_rule(self.run, IN_PROGRESS, self.current, proposed)
        own = {r.field: r.impact for r in rows if r.entity_id == self.run.pk}
        self.assertEqual(own['name'], 'info')
        self.assertTrue(any(r.kind == 'model' for r in rows))

    def test_the_date_rule_and_name_row_each_appear_once(self):
        proposed = {**self.current, 'name': 'S', 'scheduled_start': '2026-03-01', 'scheduled_end': '2026-10-31'}
        rows = run_rule(self.run, PLANNING, self.current, proposed)
        self.assertEqual(sum(1 for r in rows if r.field == 'name'), 1)

    def test_a_handoff_date_and_the_run_dates_in_one_submit(self):
        old = {**self.current, 'topology': [entry('A', 'B', handoff('d', '2026-03-01', '2026-03-15'))]}
        new = {
            **self.current, 'scheduled_end': '2026-12-15',
            'topology': [entry('A', 'B', handoff('d', '2026-03-01', '2026-12-01'))],
        }
        rows = run_rule(self.run, PLANNING, old, new)
        self.assertEqual(sorted({r.field for r in rows}), ['scheduled_end', 'topology'])


class ProjectRunCompleteEditableTest(TestCase):
    def test_lists_the_non_structural_fields_and_the_allowed_exceptions(self):
        self.assertEqual(complete_editable('project_run'), ['description', 'name'])

    def test_exactly_the_non_structural_fields_plus_the_marked_exceptions(self):
        non_structural = {
            name for name, ftype in run_rules.TYPES.items() if ftype is FieldType.NON_STRUCTURAL
        }
        marked = {
            name for name, rule in run_rules.RULES.items()
            if getattr(rule, 'allowed_when_complete', False)
        }
        self.assertEqual(marked, {'name'})
        self.assertEqual(non_structural, {'description'})
        self.assertEqual(set(complete_editable('project_run')), non_structural | marked)

    def test_topology_is_a_partial_field_with_a_qualifier(self):
        self.assertNotIn('topology', complete_editable('project_run'))
        self.assertIn(
            'topology (only the description and notes of a handoff)',
            complete_editable_labels('project_run'),
        )

    def test_the_labels_are_the_editable_names_plus_the_qualified_topology(self):
        self.assertEqual(
            complete_editable_labels('project_run'),
            [
                'description',
                'name',
                'topology (only the description and notes of a handoff)',
            ],
        )

    def test_every_locked_field_conflicts_while_complete(self):
        run = Entity(family='default', kind='project_run', name='R')
        locked = [
            n for n in run_rules.TYPES
            if n not in complete_editable('project_run') and n != 'topology'
        ]
        values = {
            'assumptions': (['a'], ['b']), 'requirements': ({'a': 1}, {'a': 2}),
            'scenarios': (['a'], ['b']), 'scheduled_start': ('2026-01-01', '2026-02-01'),
            'scheduled_end': ('2026-01-01', '2026-02-01'),
        }
        self.assertEqual(set(locked), set(values))
        for name in locked:
            old, new = values[name]
            with self.subTest(field=name):
                rows = evaluate(run, COMPLETE, {name: old}, {name: new}, Context(today=TODAY))
                self.assertIn('conflict', [r.impact for r in rows])

    def test_every_listed_label_is_really_editable_while_complete(self):
        run = Entity(family='default', kind='project_run', name='R')
        for name, (old, new) in {'name': ('R', 'S'), 'description': ('a', 'b')}.items():
            with self.subTest(field=name):
                rows = evaluate(run, COMPLETE, {name: old}, {name: new}, Context(today=TODAY))
                self.assertNotIn('conflict', [r.impact for r in rows])
        old = [entry('A', 'B', handoff('d', notes='n'))]
        new = [entry('A', 'B', handoff('changed', notes='other'))]
        self.assertEqual(
            evaluate(run, COMPLETE, {'topology': old}, {'topology': new}, Context(today=TODAY)), [],
        )
