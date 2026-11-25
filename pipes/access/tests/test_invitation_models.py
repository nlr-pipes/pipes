from django.test import TestCase

from pipes.access.models import AccessGroup, AccessInvitation, AccessRole, InvitationStatus


class AccessInvitationModelTest(TestCase):
    def test_create_bare_invitation(self):
        inv = AccessInvitation.objects.create(email='a@x.com', token='tok1')
        self.assertEqual(inv.status, InvitationStatus.PENDING)
        self.assertIsNone(inv.group)
        self.assertIsNone(inv.role)

    def test_create_group_invitation_and_str(self):
        role = AccessRole.objects.create(name='Contributor', level=2)
        group = AccessGroup.objects.create(name='G')
        inv = AccessInvitation.objects.create(email='a@x.com', group=group, role=role, token='tok2')
        self.assertIn('a@x.com', str(inv))
        self.assertIn('G', str(inv))

    def test_token_unique(self):
        AccessInvitation.objects.create(email='a@x.com', token='dup')
        with self.assertRaises(Exception):
            AccessInvitation.objects.create(email='b@x.com', token='dup')
