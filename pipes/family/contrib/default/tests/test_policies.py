from django.test import TestCase
from pipes.family.contrib.default.policies.DefaultUpdatePolicy import DefaultUpdatePolicy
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
