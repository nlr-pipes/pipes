from django.template.loader import render_to_string
from django.test import TestCase

from pipes.catalog.helpers import lifecycle
from pipes.catalog.templatetags.catalog_tags import (
    history_lines, status_badge_class, status_label,
)
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_master, make_roles, make_user,
)


class CurationPartialsTests(TestCase):
    def setUp(self):
        make_roles()
        self.admin = make_user('admin')
        self.owner = make_user('owner')
        self.curator = make_user('curator')
        self.viewer = make_user('viewer')
        self.curator.first_name, self.curator.last_name = 'Cora', 'Tor'
        self.curator.save()
        self.catalog = make_catalog('Cat', admin=self.admin)
        self.entity = make_master('M', owner=self.owner)
        bind(self.curator, self.catalog, 'Curator')
        self.item = make_catalog_item(self.catalog, self.entity)

    def test_stepper_marks_current_step_and_actors(self):
        steps = lifecycle.stepper_steps(self.item)
        self.assertEqual([s['state'] for s in steps],
                         ['done', 'current', 'todo', 'todo', 'optional'])
        self.assertEqual(steps[0]['actor'], self.owner)
        item = lifecycle.start_curation(self.item, self.curator)
        self.assertEqual(lifecycle.stepper_steps(item)[2]['state'], 'current')
        item = lifecycle.curate(item, self.curator)
        steps = lifecycle.stepper_steps(item)
        self.assertEqual([s['state'] for s in steps[:4]], ['done'] * 4)
        self.assertEqual(steps[3]['actor'], self.curator)
        self.assertEqual(steps[4]['state'], 'optional')

    def test_whats_next_curator_message_lists_requirements(self):
        nxt = lifecycle.whats_next(self.item, self.curator)
        self.assertEqual(nxt['role'], 'curator')
        self.assertIn('In Curation', nxt['message'])
        self.assertTrue(nxt['requirements'])

    def test_whats_next_admin_lists_waiting_curators(self):
        nxt = lifecycle.whats_next(self.item, self.admin)
        self.assertEqual(nxt['role'], 'admin')
        self.assertEqual(nxt['waiting_on'], ['Cora Tor'])
        self.assertIn('Waiting on Curators: Cora Tor (Ungrouped)', nxt['message'])

    def test_whats_next_owner_message(self):
        nxt = lifecycle.whats_next(self.item, self.owner)
        self.assertEqual(nxt['role'], 'owner')
        self.assertIn('With the catalog', nxt['message'])

    def test_whats_next_none_for_plain_viewer(self):
        self.assertIsNone(lifecycle.whats_next(self.item, self.viewer))

    def test_blocked_approve_public_reason_when_not_curated(self):
        blocked = lifecycle.blocked_actions(self.item, self.curator)
        self.assertIn(
            {'action': 'approve_public', 'label': 'Approve Public',
             'reason': 'Requires Version Curated'}, blocked)
        self.assertEqual(lifecycle.blocked_actions(self.item, self.viewer), [])

    def test_history_lines_newest_first(self):
        self.assertEqual(history_lines('a\n\nb\nc'), ['c', 'b', 'a'])
        self.assertEqual(history_lines(''), [])

    def test_status_filters(self):
        self.assertEqual(status_label('in_curation'), 'In Curation')
        self.assertEqual(status_badge_class('version_curated'), 'k-status-curated')
        self.assertEqual(status_badge_class('in_curation'), 'k-status-in-curation')
        self.assertEqual(status_badge_class('curation_required'), 'k-status-required')

    def test_partials_render(self):
        item = lifecycle.start_curation(self.item, self.curator)
        ctx = {
            'item': item, 'steps': lifecycle.stepper_steps(item),
            'whats_next': lifecycle.whats_next(item, self.curator),
            'blocked': lifecycle.blocked_actions(item, self.curator),
        }
        html = render_to_string('partials/curation-stepper.html', ctx)
        self.assertIn('Version Initialized', html)
        self.assertIn('Approved Public', html)
        self.assertIn('Cora Tor', html)
        html = render_to_string('partials/curation-whats-next.html', ctx)
        self.assertIn("What's next", html)
        self.assertIn('Approve Public: Requires Version Curated', html)
        html = render_to_string('partials/curation-history.html', ctx)
        self.assertIn('Curation Required → In Curation', html)
        self.assertNotIn('<form', html)

    def test_history_partial_shows_multiline_comment_on_one_line(self):
        lifecycle.append_history(
            self.item, self.curator, 'Note', 'ok\n2026-01-01 10:00 · Admin · Approved Public set')
        html = render_to_string('partials/curation-history.html', {'item': self.item})
        self.assertEqual(html.count('<li>'), 1)
        self.assertIn('ok 2026-01-01 10:00', html)
