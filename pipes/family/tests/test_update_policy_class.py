from django.test import TestCase

from pipes.family.contrib.default.policies import DefaultUpdatePolicy
from pipes.family.models import Family
from pipes.family.utils import get_update_policy_class


class GetUpdatePolicyClassTest(TestCase):
    def test_default_family_returns_its_own_policy(self):
        Family.objects.create(
            name='default', display_name='Default',
            validator='pipes.family.contrib.default.validators.DefaultValidator',
        )
        self.assertIs(get_update_policy_class('default'), DefaultUpdatePolicy)

    def test_family_without_policies_module_falls_back_to_default_policy(self):
        Family.objects.create(
            name='ifac', display_name='IFAC',
            validator='pipes.family.contrib.ifac.validators.IfacValidator',
        )
        self.assertIs(get_update_policy_class('ifac'), DefaultUpdatePolicy)

    def test_family_without_validator_returns_none(self):
        Family.objects.create(name='bare', display_name='Bare', validator='')
        self.assertIsNone(get_update_policy_class('bare'))
