from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.domain.models import Entity


def make_entity(family='default', kind='project', name='Test'):
    return Entity.objects.create(family=family, kind=kind, name=name)


class EntityContextMixinTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity = make_entity()
        self.client.force_login(self.user)

    def test_pipeline_with_valid_k_sets_entity_in_context(self):
        url = reverse('entity_pipeline', kwargs={'pk': self.entity.pk})
        response = self.client.get(url + f'?k={self.entity.pk}')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['entity'].pk, self.entity.pk)

    def test_pipeline_without_k_entity_is_none(self):
        url = reverse('entity_pipeline', kwargs={'pk': self.entity.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['entity'])

    def test_timeline_renders(self):
        url = reverse('entity_timeline', kwargs={'pk': self.entity.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
