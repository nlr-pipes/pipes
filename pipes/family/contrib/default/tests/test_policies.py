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
        proposed = {'scheduled_start': '2026-01-01', 'scheduled_end': '2026-11-01'}
        child_meta = {'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01'}
        rows = policy.check_as_upstream(self.model, proposed, self.model_run, child_meta)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].impact, 'warning')
        self.assertEqual(rows[0].field, 'scheduled_end')

    def test_check_as_upstream_no_warning_when_expanding(self):
        policy = ModelUpdatePolicy()
        proposed = {'scheduled_start': '2026-01-01', 'scheduled_end': '2028-01-01'}
        child_meta = {'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01'}
        rows = policy.check_as_upstream(self.model, proposed, self.model_run, child_meta)
        self.assertEqual(rows, [])
