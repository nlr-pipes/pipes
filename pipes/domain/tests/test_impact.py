from django.test import TestCase
from pipes.domain.impact import ImpactRow, ImpactPlan, ImpactAnalyzer
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.family.common.policies import BaseUpdatePolicy
from pipes.family.models import Family, FamilyKind


def make_entity(kind='project', name='E'):
    e = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(entity=e, version=1, metadata={'name': name}, is_current=True)
    return e


def make_entity_with_version(kind='project', name='E', metadata=None):
    e = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(
        entity=e, version=1,
        metadata=metadata or {'name': name},
        is_current=True,
    )
    return e


def make_rel(source, target, label='runs'):
    return EntityRelationship.objects.create(source=source, target=target, label=label)


def ensure_default_family():
    family, _ = Family.objects.get_or_create(
        name='default',
        defaults={
            'display_name': 'Default',
            'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
        }
    )
    return family


class ImpactRowTest(TestCase):
    def test_fields(self):
        row = ImpactRow(
            entity_id=1, entity_name='Run A', kind='project_run',
            direction='downstream', field='scheduled_start',
            current_value='2026-01-01', impact='warning',
            message='start before proposed',
        )
        self.assertEqual(row.entity_id, 1)
        self.assertEqual(row.impact, 'warning')

    def test_to_dict(self):
        row = ImpactRow(
            entity_id=2, entity_name='Run B', kind='project_run',
            direction='downstream', field='scheduled_end',
            current_value='2027-01-01', impact='conflict',
            message='end after proposed',
        )
        d = row.to_dict()
        self.assertEqual(d['entity_id'], 2)
        self.assertEqual(d['impact'], 'conflict')
        self.assertIn('message', d)


class ImpactPlanTest(TestCase):
    def test_can_apply_no_conflicts(self):
        project = make_entity(kind='project', name='P')
        row = ImpactRow(
            entity_id=99, entity_name='Run', kind='project_run',
            direction='downstream', field='scheduled_start',
            current_value='2026-01-01', impact='warning',
            message='soft warning',
        )
        plan = ImpactPlan(
            entity=project,
            change_summary=[{'field': 'scheduled_start', 'from': '2025-01-01', 'to': '2026-01-01'}],
            impacts=[row],
            can_apply=True,
        )
        d = plan.to_dict()
        self.assertTrue(d['can_apply'])
        self.assertEqual(len(d['impacts']), 1)
        self.assertEqual(d['entity_id'], project.pk)

    def test_can_apply_false_when_conflict(self):
        project = make_entity(kind='project', name='P2')
        row = ImpactRow(
            entity_id=88, entity_name='Run C', kind='project_run',
            direction='downstream', field='scheduled_end',
            current_value='2027-01-01', impact='conflict',
            message='hard conflict',
        )
        plan = ImpactPlan(
            entity=project,
            change_summary=[],
            impacts=[row],
            can_apply=False,
        )
        self.assertFalse(plan.can_apply)


def impact_row(impact, **over):
    values = dict(
        entity_id=1, entity_name='R', kind='project_run', direction='downstream',
        field='scheduled_end', current_value='2026-12-01', impact=impact, message='m',
    )
    values.update(over)
    return ImpactRow(**values)


class SeverityTest(TestCase):
    def test_the_three_severities_are_accepted(self):
        for level in ('info', 'warning', 'conflict'):
            self.assertEqual(impact_row(level).impact, level)

    def test_an_unknown_severity_is_refused(self):
        for level in ('error', 'Warning', '', None):
            with self.assertRaises(ValueError):
                impact_row(level)

    def test_the_analyzer_refuses_a_policy_row_with_an_unknown_severity(self):
        from unittest import mock
        from pipes.family.contrib.default.policies.ProjectUpdatePolicy import ProjectUpdatePolicy
        ensure_default_family()
        project = make_entity_with_version(kind='project', name='P')
        run = make_entity_with_version(kind='project_run', name='R')
        make_rel(project, run, label='runs')
        bad = impact_row('warning')
        bad.impact = 'severe'  # bypasses construction; the analyzer must still refuse it
        with mock.patch.object(ProjectUpdatePolicy, 'check_as_upstream', return_value=[bad]):
            with self.assertRaises(ValueError):
                ImpactAnalyzer(project, {'description': 'x'}).analyze()

    def test_needs_confirm_is_false_for_an_empty_plan(self):
        plan = ImpactPlan(entity=make_entity())
        self.assertFalse(plan.needs_confirm)

    def test_needs_confirm_is_false_for_info_rows_only(self):
        plan = ImpactPlan(entity=make_entity(), impacts=[impact_row('info'), impact_row('info')])
        self.assertFalse(plan.needs_confirm)
        self.assertTrue(plan.can_apply)

    def test_needs_confirm_is_true_with_a_warning(self):
        plan = ImpactPlan(entity=make_entity(), impacts=[impact_row('info'), impact_row('warning')])
        self.assertTrue(plan.needs_confirm)

    def test_needs_confirm_is_true_with_a_warning_next_to_a_conflict(self):
        plan = ImpactPlan(
            entity=make_entity(), impacts=[impact_row('warning'), impact_row('conflict')],
            can_apply=False,
        )
        self.assertTrue(plan.needs_confirm)

    def test_needs_confirm_is_false_with_a_conflict_alone(self):
        plan = ImpactPlan(entity=make_entity(), impacts=[impact_row('conflict')], can_apply=False)
        self.assertFalse(plan.needs_confirm)

    def test_to_dict_carries_needs_confirm(self):
        project = make_entity()
        self.assertFalse(ImpactPlan(entity=project, impacts=[impact_row('info')]).to_dict()['needs_confirm'])
        self.assertTrue(ImpactPlan(entity=project, impacts=[impact_row('warning')]).to_dict()['needs_confirm'])

    def test_the_analyzer_does_not_block_on_a_warning_or_info_row(self):
        from unittest import mock
        from pipes.family.contrib.default.policies.ProjectUpdatePolicy import ProjectUpdatePolicy
        ensure_default_family()
        project = make_entity_with_version(kind='project', name='P')
        run = make_entity_with_version(kind='project_run', name='R')
        make_rel(project, run, label='runs')
        rows = [impact_row('info'), impact_row('warning')]
        with mock.patch.object(ProjectUpdatePolicy, 'check_as_upstream', return_value=rows):
            plan = ImpactAnalyzer(project, {'description': 'x'}).analyze()
        self.assertTrue(plan.can_apply)
        self.assertTrue(plan.needs_confirm)


class BaseUpdatePolicyTest(TestCase):
    def test_check_as_upstream_returns_empty(self):
        policy = BaseUpdatePolicy()
        parent = make_entity(kind='project', name='Parent')
        child = make_entity(kind='project_run', name='Child')
        EntityVersion.objects.create(entity=child, version=2, metadata={'name': 'Child'}, is_current=False)
        rows = policy.check_as_upstream(parent, {}, child, {})
        self.assertEqual(rows, [])

    def test_check_as_downstream_returns_empty(self):
        policy = BaseUpdatePolicy()
        parent = make_entity(kind='project', name='Par')
        child = make_entity(kind='project_run', name='Chi')
        rows = policy.check_as_downstream(child, {}, parent, {})
        self.assertEqual(rows, [])


class ImpactAnalyzerNoConflictTest(TestCase):
    def setUp(self):
        ensure_default_family()
        self.project = make_entity_with_version(
            kind='project', name='P',
            metadata={'name': 'P', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        self.run = make_entity_with_version(
            kind='project_run', name='R',
            metadata={'name': 'R', 'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01'},
        )
        make_rel(self.project, self.run, label='runs')

    def test_no_impacts_when_expanding_window(self):
        # Expanding scheduled_end — run is within new range, no warnings
        analyzer = ImpactAnalyzer(self.project, {'scheduled_end': '2028-01-01'})
        plan = analyzer.analyze()
        self.assertEqual(plan.impacts, [])
        self.assertTrue(plan.can_apply)

    def test_change_summary_built_correctly(self):
        analyzer = ImpactAnalyzer(self.project, {'scheduled_end': '2028-01-01'})
        plan = analyzer.analyze()
        self.assertEqual(len(plan.change_summary), 1)
        self.assertEqual(plan.change_summary[0]['field'], 'scheduled_end')
        self.assertEqual(plan.change_summary[0]['from'], '2027-01-01')
        self.assertEqual(plan.change_summary[0]['to'], '2028-01-01')

    def test_no_impacts_for_isolated_entity(self):
        # Entity with no relationships
        lone = make_entity_with_version(
            kind='project', name='Lone',
            metadata={'name': 'Lone', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        analyzer = ImpactAnalyzer(lone, {'scheduled_end': '2026-06-01'})
        plan = analyzer.analyze()
        self.assertEqual(plan.impacts, [])


class ImpactAnalyzerDateTest(TestCase):
    def setUp(self):
        ensure_default_family()
        self.project = make_entity_with_version(
            kind='project', name='P',
            metadata={'name': 'P', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        # Run starts before proposed new project start
        self.run = make_entity_with_version(
            kind='project_run', name='R',
            metadata={'name': 'R', 'scheduled_start': '2026-01-15', 'scheduled_end': '2026-12-01'},
        )
        make_rel(self.project, self.run, label='runs')

    def test_the_policies_add_no_date_rows(self):
        # Dates are decided by the shared date rule in the field-rules engine
        # (pipes/family/tests/test_date_range.py), not by the update policies.
        for stage in (None, 'planning', 'in_progress', 'complete'):
            for changes in ({'scheduled_start': '2026-02-01'}, {'scheduled_end': '2026-11-01'}):
                with self.subTest(stage=stage, changes=changes):
                    plan = ImpactAnalyzer(self.project, changes, stage=stage).analyze()
                    self.assertEqual(plan.impacts, [])
                    self.assertTrue(plan.can_apply)

    def test_unrelated_edit_gets_no_date_rows(self):
        plan = ImpactAnalyzer(self.project, {'description': 'x'}, stage='in_progress').analyze()
        self.assertEqual(plan.impacts, [])


class AnalyzerStageTest(TestCase):
    def setUp(self):
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.entity = Entity.objects.create(family='default', kind='model', name='M')
        EntityVersion.objects.create(entity=self.entity, version=1, metadata={'name': 'M'}, is_current=True)

    def _seen_stage(self, **kwargs):
        from unittest import mock
        from pipes.family.contrib.default.policies.DefaultUpdatePolicy import DefaultUpdatePolicy
        seen = []
        original = DefaultUpdatePolicy.get_policy_for_kind

        def spy(orchestrator, kind):
            policy = original(orchestrator, kind)
            seen.append(policy)
            return policy

        with mock.patch.object(DefaultUpdatePolicy, 'get_policy_for_kind', spy):
            ImpactAnalyzer(self.entity, {'description': 'x'}, **kwargs).analyze()
        return seen[0].stage

    def test_base_policy_defaults_to_planning(self):
        from pipes.family.common.policies import BaseUpdatePolicy
        self.assertEqual(BaseUpdatePolicy().stage, 'planning')

    def test_analyzer_hands_the_derived_stage_to_the_policy(self):
        self.assertEqual(self._seen_stage(), 'planning')
        run = Entity.objects.create(family='default', kind='model_run', name='MR')
        EntityRelationship.objects.create(source=self.entity, target=run, label='performs')
        self.assertEqual(self._seen_stage(), 'in_progress')

    def test_analyzer_hands_an_explicit_stage_to_the_policy(self):
        self.assertEqual(self._seen_stage(stage='complete'), 'complete')

    def test_kind_without_a_stage_leaves_the_policy_at_planning(self):
        team = Entity.objects.create(family='default', kind='team', name='T')
        EntityVersion.objects.create(entity=team, version=1, metadata={'name': 'T'}, is_current=True)
        from unittest import mock
        from pipes.family.contrib.default.policies.DefaultUpdatePolicy import DefaultUpdatePolicy
        seen = []
        original = DefaultUpdatePolicy.get_policy_for_kind

        def spy(orchestrator, kind):
            policy = original(orchestrator, kind)
            seen.append(policy)
            return policy

        with mock.patch.object(DefaultUpdatePolicy, 'get_policy_for_kind', spy):
            ImpactAnalyzer(team, {'description': 'x'}).analyze()
        self.assertEqual(seen[0].stage, 'planning')

    def test_a_given_stage_is_not_derived_again(self):
        from unittest import mock
        with mock.patch('pipes.domain.helpers.stage.entity_stage') as derive:
            ImpactAnalyzer(self.entity, {'description': 'x'}, stage='in_progress').analyze()
        derive.assert_not_called()


class ImpactQueryCountTest(TestCase):
    """The review's query count does not grow with the number of descendants (ADR 0038 §7)."""

    def setUp(self):
        ensure_default_family()

    def _project_with_runs(self, count):
        project = make_entity_with_version(
            kind='project', name=f'P{count}',
            metadata={'name': f'P{count}', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        for i in range(count):
            run = make_entity_with_version(
                kind='project_run', name=f'R{count}-{i}',
                metadata={'name': f'R{count}-{i}', 'scheduled_start': '2026-02-01',
                          'scheduled_end': '2026-12-01'},
            )
            make_rel(project, run, label='runs')
            model = make_entity_with_version(kind='model', name=f'M{count}-{i}')
            make_rel(run, model, label='requires')
        return project

    def _count(self, entity, proposed, **kwargs):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from pipes.domain.helpers.entity_update import plan_update
        with CaptureQueriesContext(connection) as queries:
            plan_update(entity, proposed, **kwargs)
        return len(queries)

    def test_a_project_plan_issues_the_same_queries_for_1_and_10_descendants(self):
        small, large = self._project_with_runs(1), self._project_with_runs(10)
        for proposed in ({'description': 'x'}, {'scheduled_end': '2026-06-01'}):
            with self.subTest(proposed=proposed):
                self.assertEqual(self._count(small, proposed), self._count(large, proposed))

    def test_the_analyzer_skips_the_loops_of_a_policy_that_overrides_nothing(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        small, large = self._project_with_runs(1), self._project_with_runs(10)
        counts = []
        for project in (small, large):
            with CaptureQueriesContext(connection) as queries:
                ImpactAnalyzer(project, {'description': 'x'}, stage='planning').analyze()
            counts.append(len(queries))
        self.assertEqual(counts[0], counts[1])

    def _team_with_models(self, count):
        team = make_entity_with_version(kind='team', name=f'T{count}', metadata={'name': f'T{count}', 'members': []})
        for i in range(count):
            model = make_entity_with_version(
                kind='model', name=f'TM{count}-{i}',
                metadata={'name': f'TM{count}-{i}', 'modeling_team': f'T{count}'},
            )
            make_rel(team, model, label='affiliated')
        return team

    def test_a_team_rename_issues_the_same_queries_for_1_and_10_affiliated_models(self):
        small, large = self._team_with_models(1), self._team_with_models(10)
        self.assertEqual(
            self._count(small, {'name': 'Renamed1'}), self._count(large, {'name': 'Renamed10'}),
        )

    def test_a_team_rename_still_warns_once_per_affiliated_model(self):
        team = self._team_with_models(10)
        from pipes.domain.helpers.entity_update import plan_update
        plan = plan_update(team, {'name': 'Renamed'})
        self.assertEqual(len(plan.impacts), 10)


class PlanHashTest(TestCase):
    def rows(self):
        def row(field, message):
            return ImpactRow(
                entity_id=7, entity_name='R', kind='project_run', direction='downstream',
                field=field, current_value=None, impact='warning', message=message,
            )
        return [row('scheduled_end', 'ends after'), row(None, 'is still In Progress'), row('scheduled_end', 'b')]

    def test_rows_mixing_no_field_and_a_field_hash_without_error_in_any_order(self):
        from pipes.domain.helpers.entity_update import plan_hash
        rows = self.rows()
        hashes = {
            plan_hash(ImpactPlan(entity=None, impacts=list(order)))
            for order in (rows, list(reversed(rows)), [rows[1], rows[2], rows[0]])
        }
        self.assertEqual(len(hashes), 1)
        self.assertEqual(len(hashes.pop()), 16)

    def test_a_different_row_gives_a_different_hash(self):
        from pipes.domain.helpers.entity_update import plan_hash
        rows = self.rows()
        self.assertNotEqual(
            plan_hash(ImpactPlan(entity=None, impacts=rows)),
            plan_hash(ImpactPlan(entity=None, impacts=rows[:2])),
        )
