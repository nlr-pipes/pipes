from django.test import TestCase
from pipes.family.contrib.default.policies.DefaultUpdatePolicy import DefaultUpdatePolicy
from pipes.family.contrib.default.policies.ModelUpdatePolicy import ModelUpdatePolicy
from pipes.family.common.policies import BaseUpdatePolicy


class DefaultUpdatePolicyTest(TestCase):
    def setUp(self):
        self.orchestrator = DefaultUpdatePolicy()

    def test_get_policy_for_known_kind_returns_instance(self):
        for kind in ('project', 'project_run', 'model', 'model_run', 'dataset', 'task'):
            policy = self.orchestrator.get_policy_for_kind(kind)
            self.assertIsInstance(policy, BaseUpdatePolicy)

    def test_get_policy_for_unknown_kind_returns_base(self):
        policy = self.orchestrator.get_policy_for_kind('unknown_kind')
        self.assertIsInstance(policy, BaseUpdatePolicy)
        self.assertEqual(type(policy), BaseUpdatePolicy)


class ModelUpdatePolicyTest(TestCase):
    def setUp(self):
        from pipes.domain.models import Entity, EntityVersion
        self.model = Entity.objects.create(family='default', kind='model', name='M')
        EntityVersion.objects.create(entity=self.model, version=1, metadata={'name': 'M', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'}, is_current=True)
        self.model_run = Entity.objects.create(family='default', kind='model_run', name='MR')
        EntityVersion.objects.create(entity=self.model_run, version=1, metadata={'name': 'MR', 'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01'}, is_current=True)

    def test_check_as_upstream_warns_when_shrinking_end(self):
        policy = ModelUpdatePolicy()
        policy.stage = 'in_progress'
        proposed = {'scheduled_start': '2026-01-01', 'scheduled_end': '2026-11-01'}
        child_meta = {'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01'}
        rows = policy.check_as_upstream(self.model, proposed, self.model_run, child_meta)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].impact, 'warning')
        self.assertEqual(rows[0].field, 'scheduled_end')

    def test_check_as_upstream_no_warning_when_expanding(self):
        policy = ModelUpdatePolicy()
        policy.stage = 'in_progress'
        proposed = {'scheduled_start': '2026-01-01', 'scheduled_end': '2028-01-01'}
        child_meta = {'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01'}
        rows = policy.check_as_upstream(self.model, proposed, self.model_run, child_meta)
        self.assertEqual(rows, [])


class TeamUpdatePolicyTest(TestCase):
    def setUp(self):
        from pipes.domain.models import Entity, EntityRelationship, EntityVersion
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={
                'display_name': 'Default',
                'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
            },
        )

        def make(kind, name, meta=None):
            entity = Entity.objects.create(family='default', kind=kind, name=name)
            EntityVersion.objects.create(
                entity=entity, version=1, metadata=meta or {'name': name}, is_current=True
            )
            return entity

        self.make = make
        self.team = make('team', 'Alpha', {'name': 'Alpha', 'members': []})
        self.model = make('model', 'M1', {'name': 'M1', 'modeling_team': 'Alpha'})
        EntityRelationship.objects.create(source=self.team, target=self.model, label='affiliated')

    def analyze(self, changes):
        from pipes.domain.impact import ImpactAnalyzer
        return ImpactAnalyzer(self.team, changes).analyze()

    def test_orchestrator_maps_team_to_team_policy(self):
        from pipes.family.contrib.default.policies.TeamUpdatePolicy import TeamUpdatePolicy
        policy = DefaultUpdatePolicy().get_policy_for_kind('team')
        self.assertIsInstance(policy, TeamUpdatePolicy)

    def test_rename_warns_once_per_affiliated_model(self):
        from pipes.domain.models import EntityRelationship
        second = self.make('model', 'M2', {'name': 'M2', 'modeling_team': 'Alpha'})
        EntityRelationship.objects.create(source=self.team, target=second, label='affiliated')
        plan = self.analyze({'name': 'Beta'})
        self.assertEqual(len(plan.impacts), 2)
        self.assertEqual({r.entity_id for r in plan.impacts}, {self.model.pk, second.pk})
        for row in plan.impacts:
            self.assertEqual(row.impact, 'warning')
            self.assertEqual(row.kind, 'model')
            self.assertEqual(row.direction, 'downstream')
            self.assertEqual(row.field, 'modeling_team')
            self.assertEqual(row.current_value, 'Alpha')
        self.assertTrue(plan.can_apply)

    def test_model_naming_another_team_is_not_flagged(self):
        from pipes.domain.models import EntityRelationship
        other = self.make('model', 'M3', {'name': 'M3', 'modeling_team': 'Zeta'})
        EntityRelationship.objects.create(source=self.team, target=other, label='affiliated')
        plan = self.analyze({'name': 'Beta'})
        self.assertEqual([r.entity_id for r in plan.impacts], [self.model.pk])

    def test_unchanged_name_has_no_impact(self):
        self.assertEqual(self.analyze({'name': 'Alpha'}).impacts, [])
        self.assertEqual(self.analyze({'name': ' Alpha '}).impacts, [])
        self.assertEqual(self.analyze({'description': 'new'}).impacts, [])

    def test_non_model_descendants_are_not_flagged(self):
        from pipes.domain.models import EntityRelationship
        run = self.make('model_run', 'MR', {'name': 'MR', 'modeling_team': 'Alpha'})
        EntityRelationship.objects.create(source=self.model, target=run, label='performs')
        plan = self.analyze({'name': 'Beta'})
        self.assertEqual([r.kind for r in plan.impacts], ['model'])
