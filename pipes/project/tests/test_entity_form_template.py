"""The rendered update-form field, read back as a browser would submit it."""

import re
from enum import Enum
from html import unescape

from django.template.loader import render_to_string
from django.test import SimpleTestCase
from pydantic import BaseModel

from pipes.domain.helpers.entity_form import (
    build_entity_form_fields,
    read_entity_form_submission,
)
from pipes.domain.tests.form_helpers import post_from_fields
from pipes.family.contrib.default.schemas.project import ProjectSchema
from pipes.family.contrib.default.schemas.project_run import ProjectRunSchema

TEXTAREA = re.compile(r'<textarea[^>]*>(.*?)</textarea>', re.DOTALL)


def browser_post(schema_class, meta, name):
    """Render field ``name`` and return what a browser would submit for its untouched textarea."""
    fields = {f.name: f for f in build_entity_form_fields(meta, schema_class)}
    html = render_to_string('partials/entity-form-field.html', {'f': fields[name]})
    match = TEXTAREA.search(html)
    assert match, html
    content = match.group(1)
    if content.startswith('\n'):  # the HTML parser drops the first LF after <textarea>
        content = content[1:]
    value = unescape(content).replace('\n', '\r\n')  # a form submit normalises newlines to CRLF
    post = post_from_fields(list(fields.values()))
    post[fields[name].post_name] = value
    return post


def run_meta(**over):
    meta = {
        'name': 'R',
        'scheduled_start': '2026-01-01',
        'scheduled_end': '2026-02-01',
    }
    meta.update(over)
    return meta


class Local(BaseModel):
    description: str = ''


class BrowserRoundTripTests(SimpleTestCase):
    def assertRoundTrips(self, schema_class, meta, name):
        post = browser_post(schema_class, meta, name)
        self.assertEqual(read_entity_form_submission(meta, schema_class, post), meta)

    def test_list_values_survive_an_untouched_browser_submit(self):
        for value in (['', 'a'], ['', ''], ['a', '', 'b'], ['  x'], [' ', 'a'], [], ['a', ''], [''],
                      ['<b>"x"</b>', '&amp;']):
            self.assertRoundTrips(ProjectRunSchema, run_meta(assumptions=value), 'assumptions')

    def test_dict_values_survive_an_untouched_browser_submit(self):
        for value in ({}, {'a': [1, 2]}, {'é': '<i>'}):
            self.assertRoundTrips(ProjectRunSchema, run_meta(requirements=value), 'requirements')

    def test_text_area_values_survive_an_untouched_browser_submit(self):
        for value in ('\nfoo', 'foo\n', 'a\n\nb', 'plain'):
            self.assertRoundTrips(Local, {'description': value}, 'description')
            self.assertRoundTrips(ProjectSchema, {'name': 'P', 'description': value}, 'description')


class HiddenLabelTests(SimpleTestCase):
    """Embedded fields keep an accessible name even though the visible label is the section summary."""

    def render(self, **extra):
        fields = {f.name: f for f in build_entity_form_fields(run_meta(assumptions=['a']), ProjectRunSchema)}
        field = fields['assumptions']
        return field, render_to_string('partials/entity-form-field.html', {'f': field, **extra})

    def test_hide_label_keeps_a_visually_hidden_label_for_the_control(self):
        field, html = self.render(hide_label=True)
        self.assertIn(f'<label class="visually-hidden" for="id_{field.post_name}">{field.label}</label>', html)
        self.assertIn(f'<textarea class="form-control form-control-sm" id="id_{field.post_name}"', html)

    def test_normal_render_has_the_visible_label_and_nothing_hidden(self):
        field, html = self.render()
        self.assertNotIn('visually-hidden', html)
        self.assertIn(f'<label class="form-label small fw-semibold" for="id_{field.post_name}">', html)


class StatusChoice(str, Enum):
    PENDING = 'PENDING'
    RUNNING = 'RUNNING'


class SelectHolder(BaseModel):
    status: StatusChoice = StatusChoice.PENDING
    mode: StatusChoice | None = None


class StepHolder(BaseModel):
    name: str = ''
    status: StatusChoice = StatusChoice.PENDING


class RowsHolder(BaseModel):
    steps: list[StepHolder] = []


class SelectInRowsRenderTests(SimpleTestCase):
    def test_a_rows_field_with_an_enum_child_renders_a_select_with_index_placeholders(self):
        fields = {f.name: f for f in build_entity_form_fields({'steps': [{'name': 'a', 'status': 'RUNNING'}]}, RowsHolder)}
        html = render_to_string('partials/entity-form-field.html', {'f': fields['steps']})
        self.assertIn('<select class="form-select form-select-sm" id="id_steps.__INDEX__.status" name="steps.__INDEX__.status">', html)
        self.assertIn('<select class="form-select form-select-sm" id="id_steps.0.status" name="steps.0.status">', html)
        self.assertIn('<option value="RUNNING" selected>', html)


class SelectRenderTests(SimpleTestCase):
    """The `select` branch of the field partial."""

    def render(self, meta, name='status', **extra):
        fields = {f.name: f for f in build_entity_form_fields(meta, SelectHolder)}
        return render_to_string('partials/entity-form-field.html', {'f': fields[name], **extra})

    def options(self, html):
        return re.findall(r'<option value="([^"]*)"([^>]*)>', html)

    def test_select_markup_label_and_options(self):
        html = self.render({'status': 'RUNNING'})
        self.assertIn('<label class="form-label small fw-semibold" for="id_status">status</label>', html)
        self.assertIn('<select class="form-select form-select-sm" id="id_status" name="status">', html)
        self.assertEqual(
            [(value, 'selected' in attrs) for value, attrs in self.options(html)],
            [('PENDING', False), ('RUNNING', True)],
        )

    def test_required_field_with_a_stored_value_has_no_empty_option(self):
        html = self.render({'status': 'PENDING'})
        self.assertNotIn('value=""', html)

    def test_no_stored_value_gets_a_selected_empty_option_first(self):
        for meta in ({}, {'status': None}):
            html = self.render(meta)
            options = self.options(html)
            self.assertEqual(options[0][0], '', meta)
            self.assertIn('selected', options[0][1])
            self.assertEqual([v for v, _ in options], ['', 'PENDING', 'RUNNING'])
            self.assertFalse(any('selected' in attrs for _, attrs in options[1:]))

    def test_optional_field_always_has_an_empty_option(self):
        html = self.render({'mode': 'RUNNING'}, name='mode')
        options = self.options(html)
        self.assertEqual([v for v, _ in options], ['', 'PENDING', 'RUNNING'])
        self.assertNotIn('selected', options[0][1])
        self.assertIn('selected', options[2][1])

    def test_out_of_enum_value_is_an_extra_selected_option(self):
        html = self.render({'status': 'BLUE<b>'})
        options = self.options(html)
        self.assertEqual([v for v, _ in options], ['PENDING', 'RUNNING', 'BLUE&lt;b&gt;'])
        self.assertIn('selected', options[2][1])
        self.assertNotIn('<b>', html)
        self.assertEqual(html.count('selected'), 1)

    def test_help_text_and_hidden_label(self):
        html = self.render({'status': 'PENDING'}, hide_label=True)
        self.assertIn('<label class="visually-hidden" for="id_status">status</label>', html)
        self.assertNotIn('form-label', html)

    def test_untouched_browser_submit_is_identity(self):
        for meta in ({}, {'status': 'RUNNING'}, {'status': 'RUNNING', 'mode': None}, {'status': 'X'}):
            fields = build_entity_form_fields(meta, SelectHolder)
            html = self.render(meta)
            selected = re.search(r'<option value="([^"]*)" selected', html)
            post = post_from_fields(fields)
            post['status'] = unescape(selected.group(1)) if selected else ''
            self.assertEqual(read_entity_form_submission(meta, SelectHolder, post), meta, meta)

    def test_other_widgets_are_unchanged(self):
        fields = {f.name: f for f in build_entity_form_fields(run_meta(), ProjectRunSchema)}
        html = render_to_string('partials/entity-form-field.html', {'f': fields['name']})
        self.assertNotIn('<select', html)
        self.assertIn('<input type="text" class="form-control form-control-sm" id="id_name" name="name"', html)
