from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.access.models import GroupResourceBinding, AccessRole, UserResourceBinding
from pipes.configloader.models import ConfigRecord
from pipes.project.models import Project

VALID_TOML = """
type = "project"

[project]
name = "bindtest"
title = "Binding Test Project"
scheduled_start = "2024-01-01"
scheduled_end = "2024-12-31"

[project.owner]
first_name = "Jane"
last_name = "Doe"
email = "jane@example.com"
username = "jdoe"
"""


class ConfigSubmitAdminBindingTest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='submitter', password='pass123!!')
        self.admin_role = AccessRole.objects.create(name='Admin', level=4)
        self.client.force_authenticate(user=self.user)

    def test_submit_creates_admin_urb_for_submitter_on_project(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'Bind Test Config'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        project = Project.objects.get(metadata__name='bindtest')
        ct_project = ContentType.objects.get_for_model(Project)
        self.assertTrue(
            UserResourceBinding.objects.filter(
                user=self.user,
                content_type=ct_project,
                object_id=project.pk,
                role=self.admin_role,
            ).exists()
        )


class ConfigSubmitGroupPropagationTest(APITestCase):
    """
    Tests for group binding propagation from ConfigRecord to Project during submit.

    Note: test_submit_propagates_config_group_bindings_to_project is deferred.
    The API uses ConfigRecord.objects.create(), so a ConfigRecord cannot be
    pre-bound before submission — there is no pk to bind against until the API
    creates it inside the transaction. A positive propagation test requires a
    different approach (e.g. a signal or post-submit fixture) and is out of scope
    for this change.
    """

    def setUp(self):
        self.user = User.objects.create_user(username='submitter2', password='pass123!!')
        self.admin_role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.viewer_role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.client.force_authenticate(user=self.user)

    def test_submit_with_no_group_bindings_creates_no_group_bindings_on_project(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'no-groups'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        project = Project.objects.get(metadata__name='bindtest')
        ct_project = ContentType.objects.get_for_model(Project)
        self.assertFalse(
            GroupResourceBinding.objects.filter(
                content_type=ct_project,
                object_id=project.pk,
            ).exists()
        )
