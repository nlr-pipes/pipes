from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.test import APITestCase


class LegacyConfigFileCreateAPITest(APITestCase):
    """Tests for the legacy ConfigFileCreateAPI endpoint (pre-ADR-0004 stub)."""

    def setUp(self):
        self.user = User.objects.create_user(username='testuser', password='testpass123!!')
        self.client.force_authenticate(user=self.user)

    def test_empty_payload_returns_400(self):
        response = self.client.post('/api/config/create/', data={}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_valid_payload_returns_201(self):
        response = self.client.post(
            '/api/config/create/',
            data={
                'type': 'project',
                'project': {
                    'name': 'test',
                    'owner': {
                        'first_name': 'Test',
                        'last_name': 'User',
                        'email': 'test@example.com',
                    },
                    'scheduled_start': '2024-01-01',
                    'scheduled_end': '2024-12-31',
                },
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
