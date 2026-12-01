"""The shared date rule (ADR 0038 §5): `date_impacts` decides every date row of a project, project run,
model and task. Severity follows the stage of the descendant (downward rule) or of the edited entity
(upward rule); a Complete entity conflicts on any date change; extending the range is one `info` row."""
import datetime
from datetime import date

from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.common.date_range import (
    DATE_RULE_KINDS, changed_dates, date_impacts, date_text,
)
from pipes.family.contrib.default.policies.field_rules import Context, evaluate

PLANNING, IN_PROGRESS, COMPLETE = 'planning', 'in_progress', 'complete'
SEVERITY_DOWN_END = {PLANNING: 'info', IN_PROGRESS: 'warning', COMPLETE: 'conflict'}
SEVERITY_DOWN_START = {PLANNING: 'info', IN_PROGRESS: 'conflict', COMPLETE: 'conflict'}
SEVERITY_UP = {PLANNING: 'info', IN_PROGRESS: 'warning'}

# The hierarchy from the top: (kind, label of the edge to the next kind).
PATH = [
    ('project', 'runs'), ('project_run', 'requires'), ('model', 'performs'),
    ('model_run', 'produced'), ('dataset', 'used'), ('task', None),
]
KINDS = [kind for kind, _ in PATH]
# Pairs (edited kind, descendant kind) the downward rule covers.
DOWN_PAIRS = [
    ('project', 'project_run'), ('project', 'model'), ('project', 'task'),
    ('project_run', 'model'), ('project_run', 'task'), ('model', 'task'),
]
# Pairs (edited kind, ancestor kind) the upward rule covers.
UP_PAIRS = [(b, a) for a, b in DOWN_PAIRS]

TODAY = date(2026, 6, 1)


def make(kind, name=None, **metadata):
    name = name or kind
    entity = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(
        entity=entity, version=1, metadata={'name': name, **metadata}, is_current=True,
    )
    return entity


def link(source, target, label):
    return EntityRelationship.objects.create(source=source, target=target, label=label)


def dates(start, end):
    return {'scheduled_start': start, 'scheduled_end': end}


def mark_complete(entity):
    entity.completed_at = timezone.now()
    entity.save(update_fields=['completed_at'])


def set_stage(entity, stage):
    """Give `entity` (a project run, model or task, with no children yet) the derived `stage`."""
    if stage == PLANNING:
        return
    if entity.kind == 'task':
        version = entity.current_version
        version.metadata = {**version.metadata, 'status': 'RUNNING' if stage == IN_PROGRESS else 'SUCCESS'}
        version.save()
    elif stage == COMPLETE:
        mark_complete(entity)
    elif entity.kind == 'model':
        link(entity, make('model_run', f'MR of {entity.name}'), 'performs')
    elif entity.kind == 'project_run':
        model = make('model', f'M of {entity.name}')
        link(entity, model, 'requires')
        link(model, make('model_run', f'MR of {entity.name}'), 'performs')


def chain(top, bottom, top_dates=None, bottom_dates=None, bottom_stage=PLANNING, middle_dates=None):
    """Build the hierarchy from kind `top` down to kind `bottom`.

    Intermediate entities carry no dates (`middle_dates` maps a kind to its dates) so only `top` and
    `bottom` produce rows. Returns {kind: entity}.
    """
    middle_dates = middle_dates or {}
    built = {}
    previous = None
    label = None
    for kind, edge in PATH[KINDS.index(top):KINDS.index(bottom) + 1]:
        metadata = {}
        if kind == top and top_dates:
            metadata = top_dates
        elif kind == bottom and bottom_dates:
            metadata = bottom_dates
        elif kind in middle_dates:
            metadata = middle_dates[kind]
        entity = make(kind, f'{kind} {kind}', **metadata)
        if previous is not None:
            link(previous, entity, label)
        built[kind] = entity
        previous, label = entity, edge
    set_stage(built[bottom], bottom_stage)
    return built


def rows_for(entity, stage, **changes):
    """Date rows for editing `entity` (at `stage`) with `changes` laid over its stored metadata."""
    current = dict(entity.current_version.metadata)
    proposed = {**current, **changes}
    return date_impacts(entity, stage, current, proposed, Context(entity=entity, today=TODAY))


def summary(rows):
    return [(r.kind, r.field, r.impact) for r in rows]


class DateTextTest(SimpleTestCase):
    def test_takes_the_first_ten_characters(self):
        self.assertEqual(date_text('2026-03-01T10:00:00'), '2026-03-01')

    def test_accepts_a_date_object(self):
        self.assertEqual(date_text(datetime.date(2026, 3, 1)), '2026-03-01')

    def test_empty_values_give_an_empty_string(self):
        self.assertEqual(date_text(None), '')
        self.assertEqual(date_text(''), '')

    def test_changed_dates_compares_the_date_text(self):
        self.assertEqual(
            changed_dates({'scheduled_end': '2026-03-01T10:00'}, {'scheduled_end': '2026-03-01'}), set(),
        )
        self.assertEqual(
            changed_dates(dates('2026-01-01', '2026-02-01'), dates('2026-01-02', '2026-02-01')),
            {'scheduled_start'},
        )

    def test_the_kinds_with_a_date_rule(self):
        self.assertEqual(set(DATE_RULE_KINDS), {'project', 'project_run', 'model', 'task'})


class NarrowingEndTest(TestCase):
    """End moved earlier: severity by the stage of the descendant."""

    def test_every_kind_pair_and_descendant_stage(self):
        for top, bottom in DOWN_PAIRS:
            for stage, impact in SEVERITY_DOWN_END.items():
                with self.subTest(top=top, bottom=bottom, stage=stage):
                    built = chain(top, bottom, dates('2026-01-01', '2027-01-01'),
                                  dates('2026-03-01', '2026-12-01'), stage)
                    # Run-level descendants of a project hold a model below them; the dated row
                    # belongs to the descendant `bottom` only.
                    rows = rows_for(built[top], IN_PROGRESS, scheduled_end='2026-06-01')
                    self.assertEqual(summary(rows), [(bottom, 'scheduled_end', impact)])
                    row = rows[0]
                    self.assertEqual(row.entity_id, built[bottom].pk)
                    self.assertEqual(row.direction, 'downstream')
                    self.assertEqual(row.current_value, '2026-12-01')

    def test_planning_edited_entity_uses_the_same_rule(self):
        built = chain('model', 'task', dates('2026-01-01', '2027-01-01'),
                      dates('2026-03-01', '2026-12-01'), IN_PROGRESS)
        self.assertEqual(
            summary(rows_for(built['model'], PLANNING, scheduled_end='2026-06-01')),
            [('task', 'scheduled_end', 'warning')],
        )

    def test_message_keeps_the_text_and_names_the_stage(self):
        built = chain('project', 'project_run', dates('2026-01-01', '2027-01-01'),
                      dates('2026-03-01', '2026-12-01'), IN_PROGRESS)
        (row,) = rows_for(built['project'], IN_PROGRESS, scheduled_end='2026-11-01')
        self.assertTrue(
            row.message.startswith('project_run end 2026-12-01 falls after proposed end 2026-11-01.'),
            row.message,
        )
        self.assertIn('In Progress', row.message)

    def test_conflict_message_says_what_to_do(self):
        built = chain('project', 'project_run', dates('2026-01-01', '2027-01-01'),
                      dates('2026-03-01', '2026-12-01'), COMPLETE)
        (row,) = rows_for(built['project'], IN_PROGRESS, scheduled_end='2026-11-01')
        self.assertIn('Complete', row.message)
        self.assertIn('2026-12-01', row.message)

    def test_a_descendant_still_inside_the_range_gets_no_row(self):
        built = chain('project', 'project_run', dates('2026-01-01', '2027-01-01'),
                      dates('2026-03-01', '2026-12-01'), COMPLETE)
        rows = rows_for(built['project'], IN_PROGRESS, scheduled_end='2026-12-15')
        # Only the entity's own row; the Complete run is not touched.
        self.assertEqual(summary(rows), [('project', 'scheduled_end', 'info')])
        self.assertEqual(rows[0].entity_id, built['project'].pk)

    def test_the_date_text_semantics_ignore_a_time_part(self):
        built = chain('project', 'project_run', dates('2026-01-01', '2027-01-01'),
                      dates('2026-03-01', '2026-12-01T23:00:00'), COMPLETE)
        rows = rows_for(built['project'], IN_PROGRESS, scheduled_end='2026-12-01')
        self.assertEqual(summary(rows), [('project', 'scheduled_end', 'info')])

    def test_a_descendant_without_a_date_gets_no_row(self):
        built = chain('project', 'project_run', dates('2026-01-01', '2027-01-01'), None, COMPLETE)
        rows = rows_for(built['project'], IN_PROGRESS, scheduled_end='2026-02-01')
        self.assertEqual(summary(rows), [('project', 'scheduled_end', 'info')])

    def test_each_offending_descendant_gets_a_row_in_pk_order(self):
        project = make('project', 'P', **dates('2026-01-01', '2027-01-01'))
        first = make('project_run', 'R1', **dates('2026-02-01', '2026-12-01'))
        second = make('project_run', 'R2', **dates('2026-02-01', '2026-08-01'))
        link(project, first, 'runs')
        link(project, second, 'runs')
        mark_complete(second)
        rows = rows_for(project, IN_PROGRESS, scheduled_end='2026-06-01')
        self.assertEqual([(r.entity_id, r.impact) for r in rows],
                         [(first.pk, 'info'), (second.pk, 'conflict')])

    def test_the_end_added_to_an_open_range_narrows_it(self):
        built = chain('project', 'project_run', {'scheduled_start': '2026-01-01'},
                      dates('2026-03-01', '2026-12-01'), IN_PROGRESS)
        rows = rows_for(built['project'], IN_PROGRESS, scheduled_end='2026-06-01')
        self.assertEqual(summary(rows), [('project_run', 'scheduled_end', 'warning')])


class NarrowingStartTest(TestCase):
    """Start moved later: started In Progress/Complete descendants conflict, Planning ones are info."""

    def test_every_kind_pair_and_descendant_stage(self):
        for top, bottom in DOWN_PAIRS:
            for stage, impact in SEVERITY_DOWN_START.items():
                with self.subTest(top=top, bottom=bottom, stage=stage):
                    built = chain(top, bottom, dates('2026-01-01', '2027-01-01'),
                                  dates('2026-03-01', '2026-12-01'), stage)
                    rows = rows_for(built[top], IN_PROGRESS, scheduled_start='2026-06-01')
                    self.assertEqual(summary(rows), [(bottom, 'scheduled_start', impact)])
                    self.assertEqual(rows[0].entity_id, built[bottom].pk)
                    self.assertEqual(rows[0].current_value, '2026-03-01')

    def test_message_keeps_the_text(self):
        built = chain('project', 'project_run', dates('2026-01-01', '2027-01-01'),
                      dates('2026-01-15', '2026-12-01'), IN_PROGRESS)
        (row,) = rows_for(built['project'], IN_PROGRESS, scheduled_start='2026-02-01')
        self.assertTrue(
            row.message.startswith('project_run start 2026-01-15 falls before proposed start 2026-02-01.'),
            row.message,
        )

    def test_a_started_descendant_that_starts_on_or_after_the_new_start_gets_no_row(self):
        built = chain('project', 'project_run', dates('2026-01-01', '2027-01-01'),
                      dates('2026-03-01', '2026-12-01'), IN_PROGRESS)
        for new_start in ('2026-02-01', '2026-03-01'):
            rows = rows_for(built['project'], IN_PROGRESS, scheduled_start=new_start)
            self.assertEqual(summary(rows), [('project', 'scheduled_start', 'info')], new_start)

    def test_a_start_that_clears_is_an_extension(self):
        built = chain('project', 'project_run', dates('2026-01-01', '2027-01-01'),
                      dates('2026-03-01', '2026-12-01'), COMPLETE)
        rows = rows_for(built['project'], IN_PROGRESS, scheduled_start='')
        self.assertEqual(summary(rows), [('project', 'scheduled_start', 'info')])


class ExtendingTest(TestCase):
    def setUp(self):
        self.project = make('project', 'P', **dates('2026-01-01', '2027-01-01'))
        self.runs = []
        for stage in (PLANNING, IN_PROGRESS, COMPLETE):
            run = make('project_run', f'R {stage}', **dates('2026-03-01', '2026-12-01'))
            link(self.project, run, 'runs')
            set_stage(run, stage)
            self.runs.append(run)

    def test_end_later_is_one_info_row_for_the_entity(self):
        for stage in (PLANNING, IN_PROGRESS):
            with self.subTest(stage=stage):
                rows = rows_for(self.project, stage, scheduled_end='2028-01-01')
                self.assertEqual(summary(rows), [('project', 'scheduled_end', 'info')])
                self.assertEqual(rows[0].entity_id, self.project.pk)
                self.assertEqual(rows[0].current_value, '2027-01-01')

    def test_start_earlier_is_one_info_row(self):
        rows = rows_for(self.project, IN_PROGRESS, scheduled_start='2025-06-01')
        self.assertEqual(summary(rows), [('project', 'scheduled_start', 'info')])

    def test_no_per_descendant_rows_even_when_a_descendant_clashed_before(self):
        # The run ends after the proposed end, but the range still grew: one row, no descendant rows.
        project = make('project', 'P', **dates('2026-01-01', '2026-06-01'))
        run = make('project_run', 'R', **dates('2026-03-01', '2026-12-01'))
        link(project, run, 'runs')
        mark_complete(run)
        rows = rows_for(project, IN_PROGRESS, scheduled_end='2026-09-01')
        self.assertEqual(summary(rows), [('project', 'scheduled_end', 'info')])

    def test_the_message_names_the_field_and_both_values(self):
        (row,) = rows_for(self.project, IN_PROGRESS, scheduled_end='2028-01-01')
        for part in ('scheduled_end', '2027-01-01', '2028-01-01'):
            self.assertIn(part, row.message)

    def test_both_dates_extended_give_one_row_per_field(self):
        rows = rows_for(self.project, IN_PROGRESS,
                        scheduled_start='2025-01-01', scheduled_end='2028-01-01')
        self.assertEqual(sorted(r.field for r in rows), ['scheduled_end', 'scheduled_start'])
        self.assertEqual({r.impact for r in rows}, {'info'})

    def test_an_end_that_clears_is_an_extension(self):
        rows = rows_for(self.project, IN_PROGRESS, scheduled_end=None)
        self.assertEqual(summary(rows), [('project', 'scheduled_end', 'info')])

    def test_extending_one_date_and_narrowing_the_other(self):
        rows = rows_for(self.project, IN_PROGRESS, scheduled_start='2025-06-01', scheduled_end='2026-06-01')
        self.assertEqual(
            sorted(summary(rows)),
            sorted([
                ('project', 'scheduled_start', 'info'),
                ('project_run', 'scheduled_end', 'info'),
                ('project_run', 'scheduled_end', 'warning'),
                ('project_run', 'scheduled_end', 'conflict'),
            ]),
        )


class UpwardTest(TestCase):
    """A date outside the range of an ancestor that carries dates: Planning `info`, In Progress `warning`."""

    def test_every_kind_pair_and_edited_stage(self):
        for edited, ancestor in UP_PAIRS:
            for stage, impact in SEVERITY_UP.items():
                for field, bad in (('scheduled_end', '2030-01-01'), ('scheduled_start', '2020-01-01')):
                    with self.subTest(edited=edited, ancestor=ancestor, stage=stage, field=field):
                        built = chain(ancestor, edited, dates('2026-01-01', '2027-01-01'),
                                      dates('2026-03-01', '2026-12-01'))
                        rows = rows_for(built[edited], stage, **{field: bad})
                        self.assertEqual(summary(rows), [(edited, field, impact)])
                        self.assertEqual(rows[0].entity_id, built[edited].pk)
                        self.assertEqual(rows[0].direction, 'upstream')

    def test_one_row_per_offending_ancestor(self):
        built = chain(
            'project', 'task', dates('2026-01-01', '2027-01-01'), dates('2026-05-01', '2026-08-01'),
            middle_dates={'project_run': dates('2026-02-01', '2026-12-01'),
                          'model': dates('2026-04-01', '2026-09-01')},
        )
        rows = rows_for(built['task'], IN_PROGRESS, scheduled_end='2026-12-15')
        # Past the model and the run, still inside the project.
        self.assertEqual(len(rows), 2)
        self.assertEqual({r.impact for r in rows}, {'warning'})
        messages = ' '.join(r.message for r in rows)
        self.assertIn('parent model end 2026-09-01', messages)
        self.assertIn('parent project_run end 2026-12-01', messages)

    def test_message_keeps_the_text(self):
        built = chain('project', 'project_run', dates('2026-01-01', '2027-01-01'),
                      dates('2026-03-01', '2026-12-01'))
        (row,) = rows_for(built['project_run'], IN_PROGRESS, scheduled_end='2027-06-01')
        self.assertTrue(
            row.message.startswith('Proposed end 2027-06-01 falls after parent project end 2027-01-01.'),
            row.message,
        )
        (row,) = rows_for(built['project_run'], PLANNING, scheduled_start='2025-06-01')
        self.assertTrue(
            row.message.startswith('Proposed start 2025-06-01 falls before parent project start 2026-01-01.'),
            row.message,
        )

    def test_inside_the_ancestor_range_only_the_own_info_row(self):
        built = chain('project', 'task', dates('2026-01-01', '2027-01-01'), dates('2026-05-01', '2026-08-01'))
        rows = rows_for(built['task'], IN_PROGRESS, scheduled_end='2026-09-01')
        self.assertEqual(summary(rows), [('task', 'scheduled_end', 'info')])

    def test_an_ancestor_without_dates_gives_no_row(self):
        built = chain('project', 'task', None, dates('2026-05-01', '2026-08-01'))
        rows = rows_for(built['task'], IN_PROGRESS, scheduled_end='2030-01-01')
        self.assertEqual(summary(rows), [('task', 'scheduled_end', 'info')])

    def test_the_date_text_semantics_ignore_a_time_part(self):
        built = chain('project', 'task', dates('2026-01-01', '2027-01-01T10:00:00'),
                      dates('2026-05-01', '2026-08-01'))
        rows = rows_for(built['task'], IN_PROGRESS, scheduled_end='2027-01-01T23:59:00')
        self.assertEqual(summary(rows), [('task', 'scheduled_end', 'info')])

    def test_only_a_changed_date_is_checked(self):
        # The stored start already lies before the project's; editing the end adds no start row.
        built = chain('project', 'task', dates('2026-01-01', '2027-01-01'), dates('2020-05-01', '2026-08-01'))
        rows = rows_for(built['task'], IN_PROGRESS, scheduled_end='2026-09-01')
        self.assertEqual(summary(rows), [('task', 'scheduled_end', 'info')])

    def test_a_peer_model_reached_by_a_handoff_is_not_an_ancestor(self):
        built = chain('project_run', 'model', dates('2026-01-01', '2027-01-01'),
                      dates('2026-03-01', '2026-12-01'))
        peer = make('model', 'Peer', **dates('2026-03-01', '2026-04-01'))
        link(peer, built['model'], 'handoff')
        rows = rows_for(built['model'], IN_PROGRESS, scheduled_end='2026-12-15')
        self.assertEqual(summary(rows), [('model', 'scheduled_end', 'info')])

    def test_the_downward_and_upward_rules_apply_together(self):
        built = chain(
            'project', 'task', dates('2026-01-01', '2027-01-01'), dates('2026-05-01', '2026-08-01'),
            middle_dates={'model': dates('2026-04-01', '2026-09-01')}, bottom_stage=IN_PROGRESS,
        )
        # Model start moves later than the task's and earlier than the project's.
        rows = rows_for(built['model'], IN_PROGRESS, scheduled_start='2025-01-01')
        self.assertEqual(summary(rows), [('model', 'scheduled_start', 'warning')])
        rows = rows_for(built['model'], IN_PROGRESS, scheduled_start='2026-06-01')
        self.assertEqual(summary(rows), [('task', 'scheduled_start', 'conflict')])


class CompleteEntityTest(TestCase):
    def test_any_date_change_is_a_conflict_for_every_kind(self):
        for kind in DATE_RULE_KINDS:
            with self.subTest(kind=kind):
                entity = make(kind, 'E', **dates('2026-01-01', '2027-01-01'))
                for changes, fields in (
                    ({'scheduled_end': '2027-06-01'}, ['scheduled_end']),
                    ({'scheduled_start': '2025-06-01'}, ['scheduled_start']),
                    ({'scheduled_start': '2026-06-01', 'scheduled_end': '2026-09-01'},
                     ['scheduled_end', 'scheduled_start']),
                ):
                    rows = rows_for(entity, COMPLETE, **changes)
                    self.assertEqual([r.field for r in rows], fields)
                    self.assertEqual({r.impact for r in rows}, {'conflict'})
                    self.assertEqual({r.entity_id for r in rows}, {entity.pk})
                    self.assertIn('Reopen it first.', rows[0].message)

    def test_no_descendant_rows_when_complete(self):
        built = chain('project', 'project_run', dates('2026-01-01', '2027-01-01'),
                      dates('2026-03-01', '2026-12-01'), IN_PROGRESS)
        rows = rows_for(built['project'], COMPLETE, scheduled_end='2026-06-01')
        self.assertEqual(summary(rows), [('project', 'scheduled_end', 'conflict')])

    def test_the_message_names_the_kind(self):
        entity = make('project_run', 'R', **dates('2026-01-01', '2027-01-01'))
        (row,) = rows_for(entity, COMPLETE, scheduled_end='2026-06-01')
        self.assertIn('while the Project Run is Complete', row.message)
        self.assertIn('scheduled_end', row.message)


class NoDateChangeTest(TestCase):
    def test_a_change_that_touches_no_date_gives_no_rows(self):
        built = chain('project', 'project_run', dates('2026-01-01', '2027-01-01'),
                      dates('2026-01-15', '2026-12-31'), IN_PROGRESS)
        for stage in (PLANNING, IN_PROGRESS, COMPLETE):
            with self.subTest(stage=stage):
                self.assertEqual(rows_for(built['project'], stage, description='x'), [])

    def test_a_date_that_only_changes_its_time_part_gives_no_row_when_not_complete(self):
        entity = make('project', 'P', **dates('2026-01-01', '2027-01-01'))
        self.assertEqual(rows_for(entity, IN_PROGRESS, scheduled_end='2027-01-01T08:00'), [])

    def test_a_missing_date_on_both_sides_gives_no_row(self):
        entity = make('project', 'P')
        self.assertEqual(rows_for(entity, IN_PROGRESS), [])

    def test_a_date_with_no_value_before_and_after_gives_no_row(self):
        entity = make('project', 'P', scheduled_end=None)
        self.assertEqual(rows_for(entity, IN_PROGRESS, scheduled_end=''), [])


class OwnRowTest(TestCase):
    def test_a_task_with_no_ancestor_dates_and_a_changed_date_still_lists_the_change(self):
        task = make('task', 'T', **dates('2026-05-01', '2026-08-01'))
        (row,) = rows_for(task, PLANNING, scheduled_end='2026-09-01')
        self.assertEqual((row.impact, row.field, row.entity_id), ('info', 'scheduled_end', task.pk))
        self.assertIn('2026-08-01', row.message)
        self.assertIn('2026-09-01', row.message)


class TaskHasNoDescendantsTest(TestCase):
    def test_narrowing_a_task_costs_no_more_queries_than_extending_it(self):
        task = make('task', 'T', **dates('2026-05-01', '2026-08-01'))
        current = dict(task.current_version.metadata)

        def run(end):
            context = Context(entity=task, today=TODAY)
            return date_impacts(task, IN_PROGRESS, current, {**current, 'scheduled_end': end}, context)

        with CaptureQueriesContext(connection) as extending:
            run('2026-09-01')
        # Extending never looks below the task; narrowing must not either (the task has no descendants).
        with self.assertNumQueries(len(extending)):
            rows = run('2026-07-01')
        self.assertEqual([r.impact for r in rows], ['info'])


class EngineIntegrationTest(TestCase):
    """`evaluate` hands the date fields of the four kinds to the date rule and nothing else."""

    def evaluate(self, entity, stage, **changes):
        current = dict(entity.current_version.metadata)
        return evaluate(entity, stage, current, {**current, **changes}, Context(entity=entity, today=TODAY))

    def test_a_date_field_gets_the_date_rule_not_the_structural_row(self):
        for kind in DATE_RULE_KINDS:
            with self.subTest(kind=kind):
                entity = make(kind, 'E', **dates('2026-01-01', '2027-01-01'))
                rows = self.evaluate(entity, IN_PROGRESS, scheduled_end='2028-01-01')
                # The Structural In Progress row would be a warning; the date rule says info.
                self.assertEqual(summary(rows), [(kind, 'scheduled_end', 'info')])
                self.assertNotIn('Structural', rows[0].message)

    def test_both_dates_and_another_field_give_one_set_of_rows(self):
        entity = make('model', 'M', **dates('2026-01-01', '2027-01-01'), assumptions=[])
        rows = self.evaluate(entity, IN_PROGRESS, scheduled_start='2025-01-01',
                             scheduled_end='2028-01-01', assumptions=['a'])
        self.assertEqual(sorted(r.field for r in rows), ['assumptions', 'scheduled_end', 'scheduled_start'])

    def test_complete_conflicts_through_the_engine(self):
        entity = make('task', 'T', **dates('2026-01-01', '2027-01-01'))
        rows = self.evaluate(entity, COMPLETE, scheduled_end='2028-01-01')
        self.assertEqual(summary(rows), [('task', 'scheduled_end', 'conflict')])

    def test_a_kind_without_a_stage_gets_no_rows(self):
        team = make('team', 'T', **dates('2026-01-01', '2027-01-01'))
        self.assertEqual(self.evaluate(team, None, scheduled_end='2028-01-01'), [])
        entity = make('project', 'P', **dates('2026-01-01', '2027-01-01'))
        self.assertEqual(self.evaluate(entity, None, scheduled_end='2028-01-01'), [])

    def test_a_model_run_and_a_dataset_carry_no_date_rule(self):
        for kind in ('model_run', 'dataset'):
            entity = make(kind, 'E')
            # Not a date-rule kind: the generic field rules decide (an unlisted field is Structural).
            rows = self.evaluate(entity, IN_PROGRESS, scheduled_end='2028-01-01')
            self.assertEqual([r.impact for r in rows], ['warning'])


class QueryCountTest(TestCase):
    def count(self, build_descendants):
        project = make('project', 'P', **dates('2026-01-01', '2027-01-01'))
        for index in range(build_descendants):
            run = make('project_run', f'R{index}', **dates('2026-03-01', '2026-12-01'))
            link(project, run, 'runs')
            model = make('model', f'M{index}', **dates('2026-04-01', '2026-09-01'))
            link(run, model, 'requires')
            link(model, make('model_run', f'MR{index}'), 'performs')
            if index % 2:
                mark_complete(run)
        current = dict(project.current_version.metadata)
        proposed = {**current, 'scheduled_end': '2026-06-01', 'scheduled_start': '2026-08-01'}
        with CaptureQueriesContext(connection) as queries:
            rows = date_impacts(project, IN_PROGRESS, current, proposed, Context(entity=project, today=TODAY))
        self.assertGreaterEqual(len(rows), build_descendants)
        return len(queries)

    def test_the_query_count_does_not_grow_with_the_descendants(self):
        self.assertEqual(self.count(2), self.count(10))

    def test_the_upward_rule_does_not_grow_either(self):
        def count(siblings):
            built = chain('project', 'task', dates('2026-01-01', '2027-01-01'),
                          dates('2026-05-01', '2026-08-01'),
                          middle_dates={'project_run': dates('2026-02-01', '2026-12-01'),
                                        'model': dates('2026-04-01', '2026-09-01')})
            for index in range(siblings):
                link(built['dataset'], make('task', f'S{index}', **dates('2026-05-01', '2026-08-01')), 'used')
            current = dict(built['task'].current_version.metadata)
            proposed = {**current, 'scheduled_end': '2030-01-01'}
            with CaptureQueriesContext(connection) as queries:
                rows = date_impacts(built['task'], IN_PROGRESS, current, proposed,
                                    Context(entity=built['task'], today=TODAY))
            self.assertEqual(len(rows), 3)
            return len(queries)

        self.assertEqual(count(0), count(8))

    def test_stages_are_read_once(self):
        from unittest import mock
        from pipes.family.contrib.default.policies import field_rules

        project = make('project', 'P', **dates('2026-01-01', '2027-01-01'))
        run = make('project_run', 'R', **dates('2026-03-01', '2026-12-01'))
        link(project, run, 'runs')
        current = dict(project.current_version.metadata)
        proposed = {**current, 'scheduled_end': '2026-06-01', 'scheduled_start': '2026-08-01'}
        with mock.patch.object(field_rules, 'stages_for', wraps=field_rules.stages_for) as spy:
            date_impacts(project, IN_PROGRESS, current, proposed, Context(entity=project, today=TODAY))
        self.assertEqual(spy.call_count, 1)

    def test_an_extension_loads_nothing(self):
        project = make('project', 'P', **dates('2026-01-01', '2027-01-01'))
        run = make('project_run', 'R', **dates('2026-03-01', '2026-12-01'))
        link(project, run, 'runs')
        context = Context(entity=project, today=TODAY)
        current = dict(project.current_version.metadata)
        context.kind_label(project)
        with self.assertNumQueries(0):
            date_impacts(project, IN_PROGRESS, current, {**current, 'scheduled_end': '2028-01-01'}, context)
