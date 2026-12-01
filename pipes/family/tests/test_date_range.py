"""Shared date-range helper and the date rules of the project, project run and model policies
(ADR 0037 §4): warnings only while the changed entity is In Progress and only for a date that changed."""
from django.test import TestCase

from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.common.date_range import date_text, range_impacts
from pipes.family.contrib.default.policies.ModelUpdatePolicy import ModelUpdatePolicy
from pipes.family.contrib.default.policies.ProjectRunUpdatePolicy import ProjectRunUpdatePolicy
from pipes.family.contrib.default.policies.ProjectUpdatePolicy import ProjectUpdatePolicy

PLANNING, IN_PROGRESS, COMPLETE = 'planning', 'in_progress', 'complete'


def make(kind, name, **metadata):
    entity = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(
        entity=entity, version=1, metadata={'name': name, **metadata}, is_current=True,
    )
    return entity


def link(source, target, label):
    return EntityRelationship.objects.create(source=source, target=target, label=label)


def merged(entity, **changes):
    return {**entity.current_version.metadata, **changes}


def meta(entity):
    return entity.current_version.metadata


def set_meta(entity, **changes):
    version = entity.current_version
    version.metadata = {**version.metadata, **changes}
    version.save()


def with_stage(policy_cls, stage):
    policy = policy_cls()
    policy.stage = stage
    return policy


class DateTextTest(TestCase):
    def test_takes_the_first_ten_characters(self):
        self.assertEqual(date_text('2026-03-01T10:00:00'), '2026-03-01')

    def test_accepts_a_date_object(self):
        import datetime
        self.assertEqual(date_text(datetime.date(2026, 3, 1)), '2026-03-01')

    def test_empty_values_give_an_empty_string(self):
        self.assertEqual(date_text(None), '')
        self.assertEqual(date_text(''), '')


class RangeImpactsTest(TestCase):
    def setUp(self):
        self.project = make('project', 'P', scheduled_start='2026-01-01', scheduled_end='2027-01-01')
        self.run = make('project_run', 'R', scheduled_start='2026-01-15', scheduled_end='2026-12-01')

    def test_child_rows_only_for_a_changed_date(self):
        # Start moved past the run's start; the end is unchanged although it would also clash.
        proposed = merged(self.project, scheduled_start='2026-02-01', scheduled_end='2026-06-01')
        rows = range_impacts(self.project, proposed, self.run, meta(self.run), 'downstream')
        self.assertEqual({r.field for r in rows}, {'scheduled_start', 'scheduled_end'})
        proposed = merged(self.project, scheduled_start='2026-02-01')
        rows = range_impacts(self.project, proposed, self.run, meta(self.run), 'downstream')
        self.assertEqual([r.field for r in rows], ['scheduled_start'])

    def test_child_row_text_and_target(self):
        proposed = merged(self.project, scheduled_end='2026-11-01')
        (row,) = range_impacts(self.project, proposed, self.run, meta(self.run), 'downstream')
        self.assertEqual(row.entity_id, self.run.pk)
        self.assertEqual(row.direction, 'downstream')
        self.assertEqual(row.impact, 'warning')
        self.assertEqual(row.current_value, '2026-12-01')
        self.assertEqual(row.message, 'project_run end 2026-12-01 falls after proposed end 2026-11-01.')

    def test_parent_rows_only_for_a_changed_date(self):
        proposed = merged(self.run, scheduled_end='2027-06-01')
        (row,) = range_impacts(self.run, proposed, self.project, meta(self.project), 'upstream')
        self.assertEqual(row.entity_id, self.run.pk)
        self.assertEqual(row.direction, 'upstream')
        self.assertEqual(row.field, 'scheduled_end')
        self.assertEqual(
            row.message, 'Proposed end 2027-06-01 falls after parent project end 2027-01-01.',
        )

    def test_nothing_when_no_date_changed(self):
        self.assertEqual(
            range_impacts(self.run, merged(self.run, description='x'),
                          self.project, meta(self.project), 'upstream'),
            [],
        )

    def test_missing_dates_give_no_rows(self):
        bare = make('project_run', 'Bare')
        proposed = merged(self.project, scheduled_end='2026-06-01')
        self.assertEqual(range_impacts(self.project, proposed, bare, meta(bare), 'downstream'), [])


class DatePolicyStageTest(TestCase):
    """The project, project run and model date rules."""

    def setUp(self):
        self.project = make('project', 'P', scheduled_start='2026-01-01', scheduled_end='2027-01-01')
        self.run = make('project_run', 'R', scheduled_start='2026-03-01', scheduled_end='2026-12-01')
        self.model = make('model', 'M', scheduled_start='2026-04-01', scheduled_end='2026-09-01')
        self.task = make('task', 'T', scheduled_start='2026-05-01', scheduled_end='2026-08-01')
        link(self.project, self.run, 'runs')
        link(self.run, self.model, 'requires')

    def child_rows(self, policy_cls, entity, child, stage, **changes):
        policy = with_stage(policy_cls, stage)
        return policy.check_as_upstream(entity, merged(entity, **changes), child, meta(child))

    def parent_rows(self, policy_cls, entity, parent, stage, **changes):
        policy = with_stage(policy_cls, stage)
        return policy.check_as_downstream(entity, meta(entity), parent, merged(entity, **changes))

    def test_project_child_rule_fires_only_in_progress(self):
        for cls, entity, child in ((ProjectUpdatePolicy, self.project, self.run),
                                   (ProjectRunUpdatePolicy, self.run, self.model),
                                   (ModelUpdatePolicy, self.model, self.task)):
            with self.subTest(policy=cls.__name__):
                bad = {'scheduled_end': '2026-01-01'}
                self.assertEqual(len(self.child_rows(cls, entity, child, IN_PROGRESS, **bad)), 1)
                self.assertEqual(self.child_rows(cls, entity, child, PLANNING, **bad), [])
                self.assertEqual(self.child_rows(cls, entity, child, COMPLETE, **bad), [])

    def test_child_rule_ignores_an_unrelated_edit(self):
        # The stored dates already clash with the child; an edit of another field adds no row.
        set_meta(self.model, scheduled_end='2026-06-01')
        self.assertEqual(
            self.child_rows(ModelUpdatePolicy, self.model, self.task, IN_PROGRESS, description='x'),
            [],
        )

    def test_parent_rule_fires_only_in_progress(self):
        for cls, entity, parent in ((ProjectRunUpdatePolicy, self.run, self.project),
                                    (ModelUpdatePolicy, self.model, self.run)):
            with self.subTest(policy=cls.__name__):
                bad = {'scheduled_end': '2030-01-01'}
                self.assertEqual(len(self.parent_rows(cls, entity, parent, IN_PROGRESS, **bad)), 1)
                self.assertEqual(self.parent_rows(cls, entity, parent, PLANNING, **bad), [])
                self.assertEqual(self.parent_rows(cls, entity, parent, COMPLETE, **bad), [])

    def test_parent_rule_ignores_an_unrelated_edit(self):
        set_meta(self.run, scheduled_end='2030-01-01')
        self.assertEqual(
            self.parent_rows(ProjectRunUpdatePolicy, self.run, self.project, IN_PROGRESS,
                             description='x'),
            [],
        )

    def test_model_parent_rule_text(self):
        (row,) = self.parent_rows(ModelUpdatePolicy, self.model, self.run, IN_PROGRESS,
                                  scheduled_start='2026-02-01')
        self.assertEqual(row.field, 'scheduled_start')
        self.assertEqual(row.impact, 'warning')
        self.assertEqual(
            row.message, 'Proposed start 2026-02-01 falls before parent project_run start 2026-03-01.',
        )
