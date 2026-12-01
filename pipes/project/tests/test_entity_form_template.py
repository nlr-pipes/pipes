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
