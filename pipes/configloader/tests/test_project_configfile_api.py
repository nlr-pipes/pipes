import os
from rest_framework.test import APITestCase
from rest_framework import status
from django.contrib.auth import get_user_model

User = get_user_model()


class ProjectConfigFileAPITest(APITestCase):

    def setUp(self):
        # self.user = User.objects.create_user(
        #     username='testuser',
        #     password='testpass123'
        # )
        # self.client.force_authenticate(user=self.user)

        # Path to test TOML file
        self.test_toml_path = os.path.join(
            os.path.dirname(__file__),
            'data',
            'test-project.toml'
        )

    def test_project_intake_with_toml(self):
        """Test posting TOML configuration to ProjectIntakeAPI"""
        # Read TOML data from file
        with open(self.test_toml_path, 'r') as f:
            toml_data = f.read()

        # Post to the API endpoint
        response = self.client.post(
            '/api/config/create/',  # Update with actual endpoint
            data={'data': toml_data},
            format='json'
        )

        # Assert response
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        # Add more assertions based on expected response
        # self.assertIn('id', response.data)
        # self.assertIn('name', response.data)

    def test_project_intake_without_configuration(self):
        """Test posting without configuration data"""
        response = self.client.post(
            '/api/config/create/',
            data={},
            format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    # def test_project_intake_unauthenticated(self):
    #     """Test posting without authentication"""
    #     self.client.force_authenticate(user=None)

    #     with open(self.test_toml_path, 'r') as f:
    #         toml_data = f.read()

    #     response = self.client.post(
    #         '/api/config/create/',
    #         data={'configuration': toml_data},
    #         format='json'
    #     )

    #     self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
