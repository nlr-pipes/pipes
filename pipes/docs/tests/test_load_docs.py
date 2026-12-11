import tempfile
import textwrap
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from wagtail.models import Page, Site

from pipes.docs.helpers.markdown_import import heading_anchors, heading_slug, inline, parse_blocks, resolve_doc_links
from pipes.docs.templatetags.docs_tags import heading_anchors as heading_anchors_filter
from pipes.docs.models import DocsMenu, DocsMenuItem, FullDoc, HomeDoc, SchemaDoc, SideDoc, ViewSideDocBinding


HOME = """\
# HomeDoc

- **Page type:** HomeDoc
- **Title:** PIPES Documentation

---

## Welcome

Intro **text**.
"""

FULL = """\
# FullDoc — Getting Started

- **Page type:** FullDoc
- **Title:** Getting Started with PIPES
- **Slug:** `getting-started`
- **Docs menu name:** Getting Started

---

## Before you start

Sign in, then explore. See [My Projects](doc:help-project-list).

| Link | Goes to |
|---|---|
| **Project Space** | Your projects |

```bash
pipes login
```
"""

SIDE = """\
# SideDoc — My Projects

- **Page type:** SideDoc
- **Title:** My Projects
- **Slug:** `help-project-list`
- **Attach to URL names:** `project_list`, `not_a_real_url_name`

---

This page lists projects. Read [Getting Started](doc:getting-started) and [Old](doc:no-such-page).
See [Before you start](doc:getting-started#before-you-start) and [Gone](doc:getting-started#nope).

> [!TIP]
> Use the **search** box.
"""


class MarkdownImportTest(SimpleTestCase):

    def test_inline_formatting(self):
        self.assertEqual(
            inline('**Bold**, *italic*, `x<y` and [a](https://e.org)'),
            '<b>Bold</b>, <i>italic</i>, <code>x&lt;y</code> and <a href="https://e.org">a</a>')

    def test_inline_code_can_be_plain_text(self):
        self.assertEqual(inline('run `pipes login`', code_tags=False), 'run pipes login')

    def test_escaped_asterisk_is_literal(self):
        self.assertEqual(inline('marked **\\***'), 'marked <b>*</b>')

    def test_headings_paragraphs_and_nested_lists_merge_into_one_rich_text_block(self):
        blocks = parse_blocks('## Title\n\nText.\n\n1. One\n   - Sub\n2. Two\n')
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]['type'], 'richtext')
        self.assertEqual(
            blocks[0]['html'],
            '<h2>Title</h2><p>Text.</p><ol><li>One<ul><li>Sub</li></ul></li><li>Two</li></ol>')

    def test_callout_table_and_code_blocks(self):
        blocks = parse_blocks(
            '> [!WARNING]\n> Careful.\n\n| A | B |\n|---|---|\n| **x** | y |\n\n```\nplain\n```\n')
        self.assertEqual([b['type'] for b in blocks], ['callout', 'table', 'code'])
        self.assertEqual(blocks[0], {'type': 'callout', 'kind': 'warning', 'html': '<p>Careful.</p>'})
        self.assertEqual(blocks[1]['rows'], [['A', 'B'], ['x', 'y']])
        self.assertEqual(blocks[2], {'type': 'code', 'lang': 'plaintext', 'text': 'plain'})


class DocLinkTest(SimpleTestCase):

    def test_doc_links_survive_parsing_and_resolve(self):
        html = inline('See [Guide](doc:curator-guide) and [Gone](doc:gone).')
        self.assertEqual(html, 'See <a href="doc:curator-guide">Guide</a> and <a href="doc:gone">Gone</a>.')
        resolved = resolve_doc_links(
            html, lambda slug, section: 'linktype="page" id="7"' if slug == 'curator-guide' else None)
        self.assertEqual(resolved, 'See <a linktype="page" id="7">Guide</a> and Gone.')

    def test_section_links_pass_the_section_to_the_resolver(self):
        html = inline('[Groups](doc:roles-and-access#managing-your-groups)')
        calls = []
        resolve_doc_links(html, lambda slug, section: calls.append((slug, section)))
        self.assertEqual(calls, [('roles-and-access', 'managing-your-groups')])


class HeadingAnchorTest(SimpleTestCase):

    def test_heading_slug(self):
        self.assertEqual(heading_slug('Managing your groups'), 'managing-your-groups')
        self.assertEqual(heading_slug('Step 1 — Edit'), 'step-1-edit')
        self.assertEqual(heading_slug('<b>Roles</b> &amp; Access'), 'roles-access')
        self.assertEqual(heading_slug('!!!'), 'section')

    def test_anchors_for_parsed_blocks_dedupe_repeats(self):
        blocks = parse_blocks('## Actions\n\ntext\n\n## Actions\n\n### Who can do what\n')
        self.assertEqual(heading_anchors(blocks), {'actions', 'actions-2', 'who-can-do-what'})

    def test_filter_adds_ids_and_links(self):
        out = heading_anchors_filter('<h2>Managing your groups</h2><p>x</p><h3 class="c">Managing your groups</h3>')
        self.assertIn('<h2 id="managing-your-groups">Managing your groups<a class="heading-anchor" '
                      'href="#managing-your-groups"', out)
        self.assertIn('<h3 class="c" id="managing-your-groups-2">', out)
        self.assertIn('<p>x</p>', out)

    def test_filter_keeps_existing_ids_and_ignores_h1(self):
        out = heading_anchors_filter('<h1>Title</h1><h2 id="custom">Custom</h2>')
        self.assertIn('<h1>Title</h1>', out)
        self.assertIn('<h2 id="custom">Custom<a class="heading-anchor" href="#custom"', out)


class LoadDocsCommandTest(TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.source = Path(self.tmp.name)
        (self.source / 'full-docs').mkdir()
        (self.source / 'side-docs' / 'project-space').mkdir(parents=True)
        (self.source / 'home-doc.md').write_text(HOME)
        (self.source / 'full-docs' / '01-getting-started.md').write_text(FULL)
        (self.source / 'side-docs' / 'project-space' / 'project-list.md').write_text(SIDE)

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, *args):
        out = StringIO()
        call_command('load_docs', '--source', str(self.source), *args, stdout=out)
        return out.getvalue()

    def test_creates_pages_bindings_and_menu(self):
        output = self.load()

        home = HomeDoc.objects.get()
        self.assertTrue(home.live)
        self.assertEqual(Site.objects.get(is_default_site=True).root_page_id, home.pk)

        full = FullDoc.objects.get(slug='getting-started')
        self.assertEqual(full.title, 'Getting Started with PIPES')
        self.assertEqual(full.get_parent().pk, home.pk)
        self.assertEqual([b.block_type for b in full.content], ['richtext', 'table', 'code'])
        self.assertEqual(full.content[1].value['data'], [['Link', 'Goes to'], ['Project Space', 'Your projects']])
        self.assertEqual(full.content[2].value['language'], 'bash')

        side = SideDoc.objects.get(slug='help-project-list')
        self.assertEqual([b.block_type for b in side.content], ['richtext', 'callout'])
        self.assertEqual(side.content[1].value['type'], 'tip')

        self.assertEqual(ViewSideDocBinding.objects.get(view_name='project_list').page_id, side.pk)
        self.assertFalse(ViewSideDocBinding.objects.filter(view_name='not_a_real_url_name').exists())
        self.assertIn('no URL with this name', output)

        item = DocsMenuItem.objects.get()
        self.assertEqual((item.name, item.link_id, item.page.name), ('Getting Started', full.pk, 'Main'))

        # doc: links become Wagtail page links, including to pages created later in the same run.
        self.assertIn(f'<a linktype="page" id="{side.pk}">My Projects</a>', full.content[0].value.source)
        self.assertIn(f'<a linktype="page" id="{full.pk}">Getting Started</a>', side.content[0].value.source)
        self.assertIn(' and Old.', side.content[0].value.source)
        self.assertIn('<a href="/docs/getting-started/#before-you-start">Before you start</a>',
                      side.content[0].value.source)
        self.assertIn(f'<a linktype="page" id="{full.pk}">Gone</a>', side.content[0].value.source)
        self.assertIn('Unresolved doc links: getting-started#nope, no-such-page', output)

        schema = SchemaDoc.objects.get()
        self.assertEqual((schema.slug, schema.get_parent().pk), ('schemas', home.pk))

    def test_pages_render(self):
        self.load()
        self.assertEqual(self.client.get('/docs/').status_code, 200)
        self.assertEqual(self.client.get('/docs/schemas/').status_code, 200)
        page = self.client.get('/docs/getting-started/')
        self.assertContains(page, 'Your projects')
        self.assertContains(page, '<a href="/docs/help-project-list/">My Projects</a>', html=True)
        self.assertContains(page, '<h2 id="before-you-start">')
        self.assertContains(page, 'href="#before-you-start"')

    def test_rerun_is_idempotent(self):
        self.load()
        output = self.load()
        self.assertEqual(HomeDoc.objects.count(), 1)
        self.assertEqual(FullDoc.objects.count(), 1)
        self.assertEqual(SideDoc.objects.count(), 1)
        self.assertEqual(ViewSideDocBinding.objects.count(), 1)
        self.assertEqual(DocsMenuItem.objects.count(), 1)
        self.assertIn('3 unchanged', output)
        self.assertEqual(SchemaDoc.objects.count(), 1)

    def test_changed_markdown_is_kept_without_update_and_applied_with_update(self):
        self.load()
        path = self.source / 'full-docs' / '01-getting-started.md'
        path.write_text(FULL.replace('Sign in, then explore.', 'Sign in first.'))

        output = self.load()
        self.assertIn('differs, kept', output)
        self.assertIn('Sign in, then explore.', FullDoc.objects.get().content[0].value.source)

        output = self.load('--update')
        self.assertIn('1 updated', output)
        self.assertIn('Sign in first.', FullDoc.objects.get().content[0].value.source)

    def test_update_repoints_bindings(self):
        self.load()
        stray = Page.get_first_root_node().add_child(instance=SideDoc(title='Old', slug='old', content='[]'))
        ViewSideDocBinding.objects.filter(view_name='project_list').update(page=stray)

        self.load()
        self.assertEqual(ViewSideDocBinding.objects.get(view_name='project_list').page_id, stray.pk)
        self.load('--update')
        self.assertEqual(
            ViewSideDocBinding.objects.get(view_name='project_list').page_id,
            SideDoc.objects.get(slug='help-project-list').pk)

    def test_dry_run_saves_nothing(self):
        site_root = Site.objects.get(is_default_site=True).root_page_id
        output = self.load('--dry-run')
        self.assertIn('DRY RUN', output)
        self.assertFalse(HomeDoc.objects.exists())
        self.assertFalse(ViewSideDocBinding.objects.exists())
        self.assertFalse(DocsMenu.objects.exists())
        self.assertEqual(Site.objects.get(is_default_site=True).root_page_id, site_root)

    def test_existing_home_doc_becomes_the_site_root(self):
        home = Page.get_first_root_node().add_child(instance=HomeDoc(title='Docs', slug='docs', content='[]'))
        site = Site.objects.get(is_default_site=True)
        self.assertNotEqual(site.root_page_id, home.pk)
        output = self.load()
        self.assertEqual(HomeDoc.objects.count(), 1)
        self.assertEqual(Site.objects.get(pk=site.pk).root_page_id, home.pk)
        self.assertIn('root set to HomeDoc', output)
        self.assertNotIn('root NOT changed', self.load())

    def test_existing_custom_site_root_is_not_replaced(self):
        site = Site.objects.get(is_default_site=True)
        custom = Page.get_first_root_node().add_child(instance=FullDoc(title='Custom', slug='custom', content='[]'))
        site.root_page = custom
        site.save()
        output = self.load()
        self.assertIn('root NOT changed', output)
        self.assertEqual(Site.objects.get(pk=site.pk).root_page_id, custom.pk)


class RepositoryDocsValidateTest(TestCase):
    """Every page in docs/wagtail/ must load as valid Wagtail content."""

    def test_repository_sources_load(self):
        source = Path(settings.BASE_DIR) / 'docs' / 'wagtail'
        if not source.is_dir():
            self.skipTest('docs/wagtail/ is not present')
        out = StringIO()
        call_command('load_docs', '--source', str(source), stdout=out)
        output = out.getvalue()
        self.assertNotIn('no URL with this name', output)
        self.assertNotIn('Unresolved doc links', output)
        self.assertIn(' 0 skipped', output)
        self.assertEqual(FullDoc.objects.count(), len(list((source / 'full-docs').glob('*.md'))))
        self.assertEqual(SideDoc.objects.count(), len(list((source / 'side-docs').rglob('*.md'))))


class SafeLinkTest(SimpleTestCase):

    def test_unsafe_link_schemes_render_as_text(self):
        self.assertEqual(inline('[x](javascript:evil) [y](data:text/html,z)'), 'x y')

    def test_quotes_in_urls_cannot_break_out_of_the_attribute(self):
        self.assertEqual(inline('[x](https://e.org/a"b)'), '<a href="https://e.org/a&quot;b">x</a>')

    def test_relative_and_mailto_links_are_kept(self):
        self.assertEqual(inline('[d](/docs/) [m](mailto:a@b.org)'),
                         '<a href="/docs/">d</a> <a href="mailto:a@b.org">m</a>')
