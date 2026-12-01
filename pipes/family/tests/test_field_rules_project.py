"""Project field rules (ADR 0038 §4, project rows): one test per row and stage.

`name` and `owner` are allowed at every stage; `milestones` are compared per milestone; `scenarios`
by name; `requirements` block once work has started; `assumptions`/`sensitivities` follow the type
table; `title` and `description` never give a row.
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
from pipes.family.contrib.default.policies.field_rules import project as project_rules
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


def run_rule(entity, stage, current, proposed, today=TODAY):
    return evaluate(entity, stage, current, proposed, Context(entity=entity, today=today))


def impacts(rows):
    return sorted(r.impact for r in rows)


def ms(name, date_text, description=''):
    return {'name': name, 'description': description, 'date': date_text}


def sc(name, description=''):
    return {'name': name, 'description': description}


class ProjectNameTest(TestCase):
    def setUp(self):
        self.project = make('project', 'P')

    def test_allowed_at_every_stage_as_info(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = run_rule(self.project, stage, {'name': 'P'}, {'name': 'Q'})
                self.assertEqual([(r.field, r.impact) for r in rows], [('name', 'info')])

    def test_the_row_lists_the_number_of_entities_under_the_project(self):
        run = make('project_run', 'R')
        model = make('model', 'M')
        link(self.project, run, 'runs')
        link(run, model, 'requires')
        rows = run_rule(self.project, PLANNING, {'name': 'P'}, {'name': 'Q'})
        self.assertIn('2 entities', rows[0].message)
        self.assertEqual(rows[0].current_value, 'P')

    def test_one_entity_is_singular(self):
        link(self.project, make('project_run', 'R'), 'runs')
        rows = run_rule(self.project, PLANNING, {'name': 'P'}, {'name': 'Q'})
        self.assertIn('1 entity', rows[0].message)

    def test_no_entities_under_the_project(self):
        rows = run_rule(self.project, PLANNING, {'name': 'P'}, {'name': 'Q'})
        self.assertIn('No other entity', rows[0].message)

    def test_a_team_is_not_counted(self):
        link(self.project, make('team', 'T'), '_contains')
        rows = run_rule(self.project, PLANNING, {'name': 'P'}, {'name': 'Q'})
        self.assertIn('No other entity', rows[0].message)

    def test_unchanged_name_gives_no_row(self):
        self.assertEqual(run_rule(self.project, COMPLETE, {'name': 'P'}, {'name': 'P'}), [])

    def test_the_rule_is_marked_allowed_when_complete(self):
        self.assertTrue(project_rules.RULES['name'].allowed_when_complete)


class ProjectOwnerTest(TestCase):
    def setUp(self):
        self.project = make('project', 'P')
        self.old = {'name': 'A B', 'email': 'a@x.org'}
        self.new = {'name': 'C D', 'email': 'c@x.org'}

    def test_allowed_at_every_stage_as_info(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = run_rule(self.project, stage, {'owner': self.old}, {'owner': self.new})
                self.assertEqual([(r.field, r.impact) for r in rows], [('owner', 'info')])

    def test_the_row_shows_the_current_owner(self):
        rows = run_rule(self.project, PLANNING, {'owner': self.old}, {'owner': self.new})
        self.assertIn('A B', str(rows[0].current_value))

    def test_the_rule_is_marked_allowed_when_complete(self):
        self.assertTrue(project_rules.RULES['owner'].allowed_when_complete)


class ProjectMilestonesTest(TestCase):
    def setUp(self):
        self.project = make('project', 'P')
        self.past = ms('Kickoff', '2026-01-15')
        self.future = ms('Review', '2026-12-01')

    def rows(self, stage, old, new, today=TODAY):
        return run_rule(self.project, stage, {'milestones': old}, {'milestones': new}, today=today)

    # --- Complete
    def test_complete_a_description_change_is_allowed(self):
        rows = self.rows(COMPLETE, [self.past], [{**self.past, 'description': 'new text'}])
        self.assertEqual(impacts(rows), ['info'])

    def test_complete_a_name_change_is_allowed(self):
        rows = self.rows(COMPLETE, [self.past], [ms('Start', '2026-01-15')])
        self.assertEqual(impacts(rows), ['info'])

    def test_complete_a_date_change_conflicts(self):
        rows = self.rows(COMPLETE, [self.past], [ms('Kickoff', '2026-02-01')])
        self.assertEqual(impacts(rows), ['conflict'])
        self.assertIn('Kickoff', rows[0].message)
        self.assertIn('date', rows[0].message)

    def test_complete_an_added_milestone_conflicts(self):
        rows = self.rows(COMPLETE, [self.past], [self.past, self.future])
        self.assertEqual(impacts(rows), ['conflict'])
        self.assertIn('Review', rows[0].message)

    def test_complete_a_removed_milestone_conflicts(self):
        rows = self.rows(COMPLETE, [self.past, self.future], [self.past])
        self.assertEqual(impacts(rows), ['conflict'])
        self.assertIn('Review', rows[0].message)

    def test_complete_a_rename_with_a_new_date_conflicts(self):
        rows = self.rows(COMPLETE, [self.past], [ms('Start', '2026-02-01')])
        self.assertEqual(impacts(rows), ['conflict', 'conflict'])

    def test_complete_conflict_names_what_to_do(self):
        rows = self.rows(COMPLETE, [self.past], [ms('Kickoff', '2026-02-01')])
        self.assertIn('Reopen', rows[0].message)

    def test_complete_allowed_and_blocked_changes_together(self):
        rows = self.rows(
            COMPLETE, [self.past, self.future],
            [{**self.past, 'description': 'x'}, ms('Review', '2027-01-01')],
        )
        self.assertEqual(impacts(rows), ['conflict', 'info'])

    def test_complete_an_extra_key_on_a_milestone_conflicts(self):
        rows = self.rows(COMPLETE, [self.past], [{**self.past, 'owner': 'someone'}])
        self.assertEqual(impacts(rows), ['conflict'])
        self.assertIn('Reopen', rows[0].message)

    def test_complete_a_date_changed_only_in_its_time_part_conflicts(self):
        rows = self.rows(COMPLETE, [self.past], [{**self.past, 'date': '2026-01-15T15:00:00'}])
        self.assertEqual(impacts(rows), ['conflict'])

    def test_complete_an_extra_key_beside_an_allowed_name_change_conflicts(self):
        rows = self.rows(COMPLETE, [self.past], [{**ms('Start', '2026-01-15'), 'owner': 'x'}])
        self.assertIn('conflict', impacts(rows))

    def test_complete_an_extra_key_on_a_renamed_or_described_milestone_still_allows_the_rest(self):
        rows = self.rows(COMPLETE, [self.past], [{**self.past, 'description': 'x'}])
        self.assertEqual(impacts(rows), ['info'])

    def test_complete_a_conflict_is_not_repeated_when_a_row_already_conflicts(self):
        rows = self.rows(COMPLETE, [self.past], [{**ms('Kickoff', '2026-02-01'), 'owner': 'x'}])
        self.assertEqual(impacts(rows), ['conflict'])

    def test_in_progress_and_planning_do_not_compare_the_extra_keys(self):
        for stage in (PLANNING, IN_PROGRESS):
            with self.subTest(stage=stage):
                changed = [{**self.past, 'owner': 'x', 'date': '2026-01-15T15:00:00'}]
                self.assertEqual(self.rows(stage, [self.past], changed), [])

    # --- In Progress
    def test_in_progress_changing_a_past_milestone_warns(self):
        rows = self.rows(IN_PROGRESS, [self.past], [ms('Kickoff', '2026-02-01')])
        self.assertEqual(impacts(rows), ['warning'])

    def test_in_progress_a_description_change_on_a_past_milestone_warns(self):
        rows = self.rows(IN_PROGRESS, [self.past], [{**self.past, 'description': 'x'}])
        self.assertEqual(impacts(rows), ['warning'])

    def test_in_progress_a_rename_of_a_past_milestone_warns(self):
        rows = self.rows(IN_PROGRESS, [self.past], [ms('Start', '2026-01-15')])
        self.assertEqual(impacts(rows), ['warning'])

    def test_in_progress_removing_a_past_milestone_warns(self):
        rows = self.rows(IN_PROGRESS, [self.past, self.future], [self.future])
        self.assertEqual(impacts(rows), ['warning'])

    def test_in_progress_changing_a_future_milestone_is_info(self):
        rows = self.rows(IN_PROGRESS, [self.future], [ms('Review', '2027-01-01')])
        self.assertEqual(impacts(rows), ['info'])

    def test_in_progress_removing_a_future_milestone_is_info(self):
        rows = self.rows(IN_PROGRESS, [self.past, self.future], [self.past])
        self.assertEqual(impacts(rows), ['info'])

    def test_in_progress_adding_a_milestone_is_info(self):
        rows = self.rows(IN_PROGRESS, [self.past], [self.past, self.future])
        self.assertEqual(impacts(rows), ['info'])

    def test_in_progress_a_milestone_dated_today_is_not_in_the_past(self):
        today_ms = ms('Today', TODAY.isoformat())
        rows = self.rows(IN_PROGRESS, [today_ms], [ms('Today', '2026-07-01')])
        self.assertEqual(impacts(rows), ['info'])

    def test_in_progress_the_old_date_decides_not_the_new_one(self):
        rows = self.rows(IN_PROGRESS, [self.past], [ms('Kickoff', '2027-01-01')])
        self.assertEqual(impacts(rows), ['warning'])
        rows = self.rows(IN_PROGRESS, [self.future], [ms('Review', '2026-01-01')])
        self.assertEqual(impacts(rows), ['info'])

    def test_in_progress_the_clock_is_the_context_today(self):
        old, new = [self.past], [ms('Kickoff', '2026-02-01')]
        self.assertEqual(impacts(self.rows(IN_PROGRESS, old, new, today=date(2026, 1, 1))), ['info'])
        self.assertEqual(impacts(self.rows(IN_PROGRESS, old, new, today=date(2026, 3, 1))), ['warning'])

    def test_in_progress_a_timestamp_date_compares_as_date_text(self):
        old = [ms('Kickoff', '2026-01-15T00:00:00')]
        rows = self.rows(IN_PROGRESS, old, [ms('Kickoff', '2026-01-15')])
        self.assertEqual(rows, [])

    # --- Planning
    def test_planning_any_change_is_info(self):
        for old, new in (
            ([self.past], [ms('Kickoff', '2026-02-01')]),
            ([self.past], []),
            ([], [self.future]),
        ):
            with self.subTest(old=old, new=new):
                self.assertEqual(impacts(self.rows(PLANNING, old, new)), ['info'])

    def test_planning_the_plan_lists_the_other_milestones(self):
        other = ms('Midway', '2026-09-01')
        rows = self.rows(PLANNING, [self.past, other], [ms('Kickoff', '2026-02-01'), other])
        self.assertEqual(len(rows), 1)
        self.assertIn('Midway', rows[0].message)
        self.assertIn('2026-09-01', rows[0].message)

    def test_planning_the_changed_milestone_is_not_listed_among_the_others(self):
        other = ms('Midway', '2026-09-01')
        rows = self.rows(PLANNING, [self.past, other], [ms('Kickoff', '2026-02-01'), other])
        others = rows[0].message.split('Other milestones:')[1]
        self.assertNotIn('Kickoff', others)

    def test_planning_no_other_milestone(self):
        rows = self.rows(PLANNING, [self.past], [])
        self.assertIn('no other milestone', rows[0].message.lower())

    def test_other_stages_do_not_list_the_other_milestones(self):
        other = ms('Midway', '2026-09-01')
        for stage in (IN_PROGRESS, COMPLETE):
            rows = self.rows(stage, [self.future, other], [ms('Review', '2027-01-01'), other])
            self.assertNotIn('Midway', rows[0].message)

    # --- shape
    def test_an_unchanged_list_gives_no_row(self):
        for stage in STAGES:
            self.assertEqual(self.rows(stage, [self.past], [dict(self.past)]), [])

    def test_a_reorder_of_milestones_gives_no_row(self):
        for stage in STAGES:
            self.assertEqual(self.rows(stage, [self.past, self.future], [self.future, self.past]), [])

    def test_one_row_per_changed_milestone(self):
        rows = self.rows(
            PLANNING, [self.past, self.future],
            [ms('Kickoff', '2026-02-01'), ms('Review', '2027-01-01'), ms('New', '2027-06-01')],
        )
        self.assertEqual(len(rows), 3)
        self.assertEqual({r.field for r in rows}, {'milestones'})

    def test_a_same_date_pairing_prefers_the_same_description_in_either_list_order(self):
        gone = ms('A', '2026-03-01', 'plan')
        other = ms('C', '2026-03-01', 'something else')
        twin = ms('D', '2026-03-01', 'plan')
        results = []
        for added in ([other, twin], [twin, other]):
            rows = self.rows(PLANNING, [gone], added)
            self.assertEqual(len(rows), 2)
            results.append(sorted(r.message.split('. ')[0] for r in rows))
        self.assertEqual(results[0], results[1])
        self.assertIn("milestone 'A' is renamed to 'D'", results[0])
        self.assertIn("milestone 'C' (2026-03-01) is added", results[0])

    def test_a_same_date_pairing_matches_exact_descriptions_across_all_removals_first(self):
        old = [ms('A', '2026-03-01', 'p'), ms('B', '2026-03-01', 'q')]
        c, d = ms('C', '2026-03-01', 'q'), ms('D', '2026-03-01', 'z')
        results = []
        for added in ([c, d], [d, c]):
            rows = self.rows(PLANNING, old, added)
            self.assertEqual(len(rows), 2)
            results.append(sorted(r.message.split('. ')[0] for r in rows))
        self.assertEqual(results[0], results[1])
        self.assertEqual(
            results[0], ["milestone 'A' is renamed to 'D'", "milestone 'B' is renamed to 'C'"],
        )

    def test_a_same_date_pairing_without_a_same_description_takes_the_first(self):
        rows = self.rows(PLANNING, [ms('A', '2026-03-01', 'x')],
                         [ms('C', '2026-03-01', 'y'), ms('D', '2026-03-01', 'z')])
        text = ' | '.join(r.message for r in rows)
        self.assertIn("milestone 'A' is renamed to 'C'", text)
        self.assertIn("milestone 'D' (2026-03-01) is added", text)

    def test_a_milestone_is_matched_by_name_not_position(self):
        rows = self.rows(IN_PROGRESS, [self.past, self.future], [self.future, ms('Kickoff', '2026-02-01')])
        self.assertEqual(impacts(rows), ['warning'])

    def test_a_list_that_cannot_be_compared_falls_back_to_the_type_rule(self):
        for stage in STAGES:
            rows = self.rows(stage, ['plain'], ['other'])
            self.assertEqual(impacts(rows), [BY_STAGE[stage]])
            self.assertIn('Key Non-structural', rows[0].message)

    def test_duplicate_names_fall_back_to_the_type_rule(self):
        rows = self.rows(COMPLETE, [self.past, self.past], [self.past])
        self.assertEqual(impacts(rows), ['conflict'])
        self.assertIn('Key Non-structural', rows[0].message)

    def test_a_missing_list_counts_as_empty(self):
        rows = run_rule(self.project, PLANNING, {}, {'milestones': [self.past]})
        self.assertEqual(impacts(rows), ['info'])

    def test_the_rule_does_not_read_the_clock(self):
        # The same context gives the same answer whatever the real date is.
        rows_a = self.rows(IN_PROGRESS, [self.past], [], today=date(2020, 1, 1))
        rows_b = self.rows(IN_PROGRESS, [self.past], [], today=date(2030, 1, 1))
        self.assertEqual((impacts(rows_a), impacts(rows_b)), (['info'], ['warning']))

    def test_milestones_is_not_complete_allowed_as_a_whole(self):
        self.assertFalse(getattr(project_rules.RULES['milestones'], 'allowed_when_complete', False))
        self.assertEqual(
            project_rules.RULES['milestones'].complete_note, 'only the name and description of a milestone',
        )


class ProjectScenariosTest(TestCase):
    def setUp(self):
        self.project = make('project', 'P')
        self.run = make('project_run', 'R1', scenarios=['base', 'high'])
        self.model = make('model', 'M1', scenario_mappings=[
            {'model_scenario': 'm-base', 'project_scenarios': ['base']},
            {'model_scenario': 'm-high', 'project_scenarios': ['high', 'base']},
        ])
        link(self.project, self.run, 'runs')
        link(self.run, self.model, 'requires')

    def rows(self, stage, old, new):
        return run_rule(self.project, stage, {'scenarios': old}, {'scenarios': new})

    def test_an_added_name_by_stage(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.rows(stage, [sc('base')], [sc('base'), sc('low')])
                self.assertEqual([(r.field, r.impact) for r in rows], [('scenarios', BY_STAGE[stage])])
                self.assertIn("'low'", rows[0].message)

    def test_a_removed_name_by_stage(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.rows(stage, [sc('base'), sc('low')], [sc('base')])
                self.assertEqual(impacts(rows), [BY_STAGE[stage]])
                self.assertIn("'low'", rows[0].message)

    def test_a_rename_is_a_removal_plus_an_addition(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.rows(stage, [sc('base')], [sc('baseline')])
                self.assertEqual(impacts(rows), [BY_STAGE[stage]] * 2)
                text = ' '.join(r.message for r in rows)
                self.assertIn("'base'", text)
                self.assertIn("'baseline'", text)

    def test_a_removal_lists_the_project_runs_and_model_mappings_that_use_the_name(self):
        rows = self.rows(IN_PROGRESS, [sc('base'), sc('high')], [sc('high')])
        self.assertEqual(len(rows), 1)
        message = rows[0].message
        self.assertIn("project run 'R1'", message)
        self.assertIn('scenarios', message)
        self.assertIn("model 'M1'", message)
        self.assertIn('scenario_mappings', message)
        self.assertIn('m-base', message)
        self.assertIn('m-high', message)

    def test_a_removal_lists_only_the_users_of_that_name(self):
        other = make('project_run', 'R2', scenarios=['mid'])
        link(self.project, other, 'runs')
        rows = self.rows(PLANNING, [sc('base'), sc('mid')], [sc('mid')])
        self.assertIn("project run 'R1'", rows[0].message)
        self.assertNotIn("'R2'", rows[0].message)

    def test_each_removed_name_has_its_own_row_and_list(self):
        rows = self.rows(IN_PROGRESS, [sc('base'), sc('high')], [])
        self.assertEqual(len(rows), 2)
        by_name = {("'base'" in r.message): r for r in rows}
        self.assertEqual(len(by_name), 2)

    def test_a_removed_name_nobody_uses_says_so(self):
        rows = self.rows(PLANNING, [sc('unused')], [])
        self.assertIn('No project run or model uses', rows[0].message)

    def test_an_added_name_lists_nothing(self):
        rows = self.rows(PLANNING, [sc('base')], [sc('base'), sc('new')])
        self.assertNotIn("project run 'R1'", rows[0].message)

    def test_a_description_edit_on_an_unchanged_name_is_a_key_like_stage_row(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                rows = self.rows(stage, [sc('base', 'a')], [sc('base', 'b')])
                self.assertEqual([(r.field, r.impact) for r in rows], [('scenarios', BY_STAGE[stage])])
                self.assertIn('Structural', rows[0].message)

    def test_a_reorder_with_unchanged_names_and_descriptions_gives_no_row(self):
        for stage in STAGES:
            with self.subTest(stage=stage):
                self.assertEqual(self.rows(stage, [sc('a', 'x'), sc('b')], [sc('b'), sc('a', 'x')]), [])
                self.assertEqual(self.rows(stage, ['a', 'b'], ['b', 'a']), [])

    def test_a_reorder_together_with_a_description_edit_is_still_graded(self):
        rows = self.rows(COMPLETE, [sc('a', 'x'), sc('b')], [sc('b'), sc('a', 'y')])
        self.assertEqual(impacts(rows), ['conflict'])
        self.assertIn('Structural', rows[0].message)

    def test_a_removed_name_whose_mapping_has_no_model_scenario_is_not_printed_as_none(self):
        model = make('model', 'M2', scenario_mappings=[{'project_scenarios': ['legacy']}])
        link(self.run, model, 'requires')
        rows = self.rows(IN_PROGRESS, [sc('legacy')], [])
        self.assertIn("model 'M2'", rows[0].message)
        self.assertNotIn('None', rows[0].message)
        self.assertIn('(unnamed)', rows[0].message)

    def test_a_rename_plus_a_description_edit_adds_the_stage_row(self):
        rows = self.rows(PLANNING, [sc('a', 'x'), sc('b')], [sc('a', 'y'), sc('c')])
        self.assertEqual(len(rows), 3)

    def test_unchanged_scenarios_give_no_row(self):
        for stage in STAGES:
            self.assertEqual(self.rows(stage, [sc('base')], [sc('base')]), [])

    def test_plain_string_scenarios_are_compared_by_name(self):
        rows = self.rows(IN_PROGRESS, ['base', 'high'], ['high'])
        self.assertEqual(impacts(rows), ['warning'])
        self.assertIn("project run 'R1'", rows[0].message)

    def test_an_unreadable_list_falls_back_to_the_type_rule(self):
        rows = self.rows(IN_PROGRESS, [1, 2], [3])
        self.assertEqual(impacts(rows), ['warning'])
        self.assertIn('Structural', rows[0].message)

    def test_the_descendant_metadata_is_fetched_once_for_any_number_of_users(self):
        for i in range(6):
            run = make('project_run', f'X{i}', scenarios=['base'])
            link(self.project, run, 'runs')
        context = ctx(self.project)
        old, new = {'scenarios': [sc('base'), sc('high')]}, {'scenarios': []}
        evaluate(self.project, IN_PROGRESS, old, new, context)  # warm: hierarchy and metadata loaded
        with CaptureQueriesContext(connection) as warm:
            evaluate(self.project, IN_PROGRESS, old, new, context)
        self.assertEqual(len(warm), 0)
        small = self._query_count(2)
        large = self._query_count(12)
        self.assertEqual(small, large)

    def _query_count(self, runs):
        project = make('project', f'Q{runs}')
        for i in range(runs):
            run = make('project_run', f'Q{runs}-{i}', scenarios=['base'])
            link(project, run, 'runs')
            link(run, make('model', f'QM{runs}-{i}', scenario_mappings=[
                {'model_scenario': 'm', 'project_scenarios': ['base']}]), 'requires')
        context = ctx(project)
        with CaptureQueriesContext(connection) as queries:
            evaluate(project, IN_PROGRESS, {'scenarios': [sc('base'), sc('x')]}, {'scenarios': []}, context)
        return len(queries)


class ProjectRequirementsTest(TestCase):
    def setUp(self):
        ensure_family()
        self.project = make('project', 'P')
        self.old = [{'name': 'budget', 'value': 10}]
        self.new = [{'name': 'budget', 'value': 20}]

    def rows(self, stage):
        return run_rule(self.project, stage, {'requirements': self.old}, {'requirements': self.new})

    def test_planning_is_info(self):
        rows = self.rows(PLANNING)
        self.assertEqual([(r.field, r.impact) for r in rows], [('requirements', 'info')])

    def test_in_progress_conflicts_because_work_has_started(self):
        rows = self.rows(IN_PROGRESS)
        self.assertEqual(impacts(rows), ['conflict'])
        self.assertIn('work has started', rows[0].message)
        self.assertIn('create a new project', rows[0].message)

    def test_complete_conflicts(self):
        rows = self.rows(COMPLETE)
        self.assertEqual(impacts(rows), ['conflict'])
        self.assertIn('create a new project', rows[0].message)

    def test_unchanged_requirements_give_no_row(self):
        for stage in STAGES:
            self.assertEqual(
                run_rule(self.project, stage, {'requirements': self.old}, {'requirements': self.old}), [],
            )

    def test_a_project_with_a_model_run_below_it_is_in_progress(self):
        # The stage that `plan_update` derives for it (work started = a descendant is In Progress).
        run = make('project_run', 'R')
        model = make('model', 'M')
        link(self.project, run, 'runs')
        link(run, model, 'requires')
        link(model, make('model_run', 'MR'), 'performs')
        plan = plan_update(
            self.project, {'name': 'P', 'requirements': self.new}, ctx=ctx(self.project),
        )
        self.assertFalse(plan.can_apply)
        self.assertEqual([r.impact for r in plan.impacts if r.field == 'requirements'], ['conflict'])


class ProjectByTypeTest(TestCase):
    """assumptions and sensitivities are Key Non-structural (the engine default); title and
    description are Non-structural and never give a row."""

    def setUp(self):
        self.project = make('project', 'P')

    def test_assumptions_and_sensitivities_by_stage(self):
        for name in ('assumptions', 'sensitivities'):
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    self.assertIs(field_rules.field_type('project', name), FieldType.KEY)
                    rows = run_rule(
                        self.project, stage, {name: [{'name': 'a', 'description': ''}]},
                        {name: [{'name': 'b', 'description': ''}]},
                    )
                    self.assertEqual([(r.field, r.impact) for r in rows], [(name, BY_STAGE[stage])])
                    self.assertIn('Key Non-structural', rows[0].message)

    def test_title_and_description_never_give_a_row(self):
        for name in ('title', 'description'):
            for stage in STAGES:
                with self.subTest(field=name, stage=stage):
                    self.assertEqual(run_rule(self.project, stage, {name: 'old'}, {name: 'new'}), [])

    def test_no_rules_are_registered_for_them(self):
        for name in ('title', 'description', 'assumptions', 'sensitivities'):
            self.assertNotIn(name, project_rules.RULES)


class ProjectWithDateRuleTest(TestCase):
    """name and owner keep working in the same submit as the date rule."""

    def setUp(self):
        ensure_family()
        self.current = {
            'name': 'P', 'owner': {'name': 'A'}, 'scheduled_start': '2026-01-01',
            'scheduled_end': '2026-12-31',
        }
        self.project = make('project', 'P', **{k: v for k, v in self.current.items() if k != 'name'})
        link(self.project, make('project_run', 'R', scheduled_end='2026-12-01'), 'runs')

    def test_complete_name_and_owner_allowed_while_the_date_conflicts(self):
        proposed = {**self.current, 'name': 'Q', 'owner': {'name': 'B'}, 'scheduled_end': '2026-11-30'}
        rows = run_rule(self.project, COMPLETE, self.current, proposed)
        self.assertEqual(
            sorted((r.field, r.impact) for r in rows),
            [('name', 'info'), ('owner', 'info'), ('scheduled_end', 'conflict')],
        )

    def test_complete_name_and_owner_alone_apply(self):
        plan = plan_update(
            self.project, {**self.current, 'name': 'Q', 'owner': {'name': 'B'}}, ctx=ctx(self.project),
            stage=COMPLETE,
        )
        self.assertTrue(plan.can_apply)
        self.assertFalse(plan.needs_confirm)

    def test_in_progress_name_owner_and_date_rows_together(self):
        proposed = {**self.current, 'name': 'Q', 'owner': {'name': 'B'}, 'scheduled_end': '2026-11-30'}
        rows = run_rule(self.project, IN_PROGRESS, self.current, proposed)
        by_field = {r.field: r.impact for r in rows if r.entity_id == self.project.pk}
        self.assertEqual(by_field['name'], 'info')
        self.assertEqual(by_field['owner'], 'info')
        self.assertTrue(any(r.field == 'scheduled_end' or r.kind == 'project_run' for r in rows))

    def test_the_date_rule_still_runs_once(self):
        proposed = {**self.current, 'name': 'Q', 'scheduled_start': '2026-02-01', 'scheduled_end': '2026-11-30'}
        rows = run_rule(self.project, PLANNING, self.current, proposed)
        self.assertEqual(sum(1 for r in rows if r.field == 'name'), 1)


class ProjectCompleteEditableTest(TestCase):
    def test_lists_the_non_structural_fields_and_the_allowed_exceptions(self):
        self.assertEqual(
            complete_editable('project'), ['description', 'name', 'owner', 'title'],
        )

    def test_exactly_the_non_structural_fields_plus_the_marked_exceptions(self):
        non_structural = {
            name for name, ftype in project_rules.TYPES.items() if ftype is FieldType.NON_STRUCTURAL
        }
        marked = {
            name for name, rule in project_rules.RULES.items()
            if getattr(rule, 'allowed_when_complete', False)
        }
        self.assertEqual(marked, {'name', 'owner'})
        self.assertEqual(set(complete_editable('project')), non_structural | marked)

    def test_milestones_are_decided_a_partial_field_with_a_qualifier(self):
        self.assertNotIn('milestones', complete_editable('project'))
        self.assertIn(
            'milestones (only the name and description of a milestone)',
            complete_editable_labels('project'),
        )

    def test_labels_for_a_kind_without_partial_fields_are_the_field_names(self):
        self.assertEqual(
            complete_editable_labels('model'),
            ['description', 'display name', 'modeling team', 'name', 'other', 'type'],
        )

    def test_every_listed_label_is_really_editable_while_complete(self):
        project = Entity(family='default', kind='project', name='P')
        probes = {
            'name': ('P', 'Q'), 'owner': ({'name': 'A'}, {'name': 'B'}), 'title': ('a', 'b'),
            'description': ('a', 'b'),
        }
        for name, (old, new) in probes.items():
            with self.subTest(field=name):
                rows = evaluate(project, COMPLETE, {name: old}, {name: new}, Context(today=TODAY))
                self.assertNotIn('conflict', [r.impact for r in rows])

    def test_every_locked_field_conflicts_while_complete(self):
        project = Entity(family='default', kind='project', name='P')
        locked = [
            n for n in project_rules.TYPES
            if n not in complete_editable('project') and n != 'milestones'
        ]
        for name in locked:
            with self.subTest(field=name):
                rows = evaluate(
                    project, COMPLETE, {name: [sc('a')]}, {name: [sc('b')]}, Context(today=TODAY),
                )
                self.assertIn('conflict', [r.impact for r in rows])
