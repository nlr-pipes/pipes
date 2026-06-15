from django.test import TestCase
from pipes.family.contrib.default.schemas.model import ModelHandoff, ModelTopology
from pipes.family.contrib.default.schemas.project_run import ProjectRunSchemaV1


class ModelHandoffSchemaTest(TestCase):

    def test_valid_handoff(self):
        h = ModelHandoff(description='Load profiles', scheduled_end='2023-06-30')
        self.assertEqual(h.description, 'Load profiles')
        self.assertEqual(h.scheduled_end, '2023-06-30')
        self.assertEqual(h.scheduled_start, '')
        self.assertEqual(h.notes, '')

    def test_handoff_requires_description(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ModelHandoff(scheduled_end='2023-06-30')

    def test_handoff_requires_scheduled_end(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ModelHandoff(description='Load profiles')


class ModelTopologySchemaTest(TestCase):

    def test_valid_topology(self):
        t = ModelTopology(from_model='dsgrid', to_model='rpm')
        self.assertEqual(t.from_model, 'dsgrid')
        self.assertEqual(t.to_model, 'rpm')
        self.assertEqual(t.handoffs, [])

    def test_topology_with_handoffs(self):
        t = ModelTopology(
            from_model='dsgrid',
            to_model='rpm',
            handoffs=[ModelHandoff(description='EV locations', scheduled_end='2023-07-10')],
        )
        self.assertEqual(len(t.handoffs), 1)
        self.assertEqual(t.handoffs[0].description, 'EV locations')

    def test_topology_requires_from_model(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ModelTopology(to_model='rpm')

    def test_topology_requires_to_model(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ModelTopology(from_model='dsgrid')


class ProjectRunSchemaTopologyTest(TestCase):

    def test_topology_defaults_to_empty(self):
        pr = ProjectRunSchemaV1(
            name='Run1',
            scheduled_start='2024-01-01',
            scheduled_end='2024-12-31',
        )
        self.assertEqual(pr.topology, [])

    def test_topology_is_parsed(self):
        pr = ProjectRunSchemaV1(
            name='Run1',
            scheduled_start='2024-01-01',
            scheduled_end='2024-12-31',
            topology=[
                {'from_model': 'dsgrid', 'to_model': 'rpm', 'handoffs': []}
            ],
        )
        self.assertEqual(len(pr.topology), 1)
        self.assertEqual(pr.topology[0].from_model, 'dsgrid')
