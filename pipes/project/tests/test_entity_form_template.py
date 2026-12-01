"""The rendered update-form field, read back as a browser would submit it."""

import re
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
