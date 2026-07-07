from django.test import TestCase
from pipes.domain.impact import ImpactRow, ImpactPlan
from pipes.domain.models import Entity, EntityVersion
from pipes.family.common.policies import BaseUpdatePolicy


def make_entity(kind='project', name='E'):
    e = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(entity=e, version=1, metadata={'name': name}, is_current=True)
    return e


class ImpactRowTest(TestCase):
    def test_fields(self):
        row = ImpactRow(
            entity_id=1, entity_name='Run A', kind='project_run',
            direction='downstream', field='scheduled_start',
            current_value='2026-01-01', impact='warning',
            message='start before proposed',
        )
        self.assertEqual(row.entity_id, 1)
        self.assertEqual(row.impact, 'warning')

    def test_to_dict(self):
        row = ImpactRow(
            entity_id=2, entity_name='Run B', kind='project_run',
            direction='downstream', field='scheduled_end',
            current_value='2027-01-01', impact='conflict',
            message='end after proposed',
        )
        d = row.to_dict()
        self.assertEqual(d['entity_id'], 2)
        self.assertEqual(d['impact'], 'conflict')
        self.assertIn('message', d)


class ImpactPlanTest(TestCase):
    def test_can_apply_no_conflicts(self):
        project = make_entity(kind='project', name='P')
        row = ImpactRow(
            entity_id=99, entity_name='Run', kind='project_run',
            direction='downstream', field='scheduled_start',
            current_value='2026-01-01', impact='warning',
            message='soft warning',
        )
        plan = ImpactPlan(
            entity=project,
            change_summary=[{'field': 'scheduled_start', 'from': '2025-01-01', 'to': '2026-01-01'}],
            impacts=[row],
            can_apply=True,
        )
        d = plan.to_dict()
        self.assertTrue(d['can_apply'])
        self.assertEqual(len(d['impacts']), 1)
        self.assertEqual(d['entity_id'], project.pk)

    def test_can_apply_false_when_conflict(self):
        project = make_entity(kind='project', name='P2')
        row = ImpactRow(
            entity_id=88, entity_name='Run C', kind='project_run',
            direction='downstream', field='scheduled_end',
            current_value='2027-01-01', impact='conflict',
            message='hard conflict',
        )
        plan = ImpactPlan(
            entity=project,
            change_summary=[],
            impacts=[row],
            can_apply=False,
        )
        self.assertFalse(plan.can_apply)


class BaseUpdatePolicyTest(TestCase):
    def test_check_as_upstream_returns_empty(self):
        policy = BaseUpdatePolicy()
        parent = make_entity(kind='project', name='Parent')
        child = make_entity(kind='project_run', name='Child')
        EntityVersion.objects.create(entity=child, version=2, metadata={'name': 'Child'}, is_current=False)
        rows = policy.check_as_upstream(parent, {}, child, {})
        self.assertEqual(rows, [])

    def test_check_as_downstream_returns_empty(self):
        policy = BaseUpdatePolicy()
        parent = make_entity(kind='project', name='Par')
        child = make_entity(kind='project_run', name='Chi')
        rows = policy.check_as_downstream(child, {}, parent, {})
        self.assertEqual(rows, [])
