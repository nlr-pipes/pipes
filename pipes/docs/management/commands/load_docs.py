from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.urls import get_resolver
from django.utils.text import slugify
from wagtail.models import Page, Site

from pipes.docs.helpers.markdown_import import discover, heading_anchors, resolve_doc_links
from pipes.docs.models import (
    DocsMenu, DocsMenuItem, FullDoc, HomeDoc, SchemaDoc, SideDoc, ViewSideDocBinding,
)

MENU_NAME = 'Main'


class Command(BaseCommand):
    help = (
        'Create the documentation pages, SideDoc URL bindings and docs menu from the Markdown '
        'sources in docs/wagtail/. Safe to re-run: existing pages, bindings and menu items are '
        'left alone unless --update is given.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--source', default=str(Path(settings.BASE_DIR) / 'docs' / 'wagtail'),
            help='Folder holding home-doc.md, full-docs/ and side-docs/ (default: docs/wagtail).',
        )
        parser.add_argument(
            '--update', action='store_true',
            help='Overwrite existing pages whose content differs from the Markdown (publishing a new '
                 'revision), re-point bindings to the Markdown page, and rename menu items. '
                 'Edits made in Wagtail to those pages are replaced.',
        )
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Report what would change without saving anything.',
        )

    def handle(self, *args, **options):
        source = Path(options['source'])
        if not (source / 'full-docs').is_dir() and not (source / 'side-docs').is_dir():
            raise CommandError(f'No full-docs/ or side-docs/ folder in {source}')
        self.update = options['update']
        self.counts = {'created': 0, 'updated': 0, 'unchanged': 0, 'skipped': 0}
        self.url_names = {k for k in get_resolver().reverse_dict.keys() if isinstance(k, str)}
        self.missing_links = set()

        home_doc, full_docs, side_docs = discover(source, code_tags=False)

        with transaction.atomic():
            # Pass 1: make sure every page exists, so doc:<slug> links can resolve to page ids.
            home, home_created = self._ensure_home(home_doc)
            self._ensure_schema_doc(home)
            full_pages = [(doc, *self._ensure_page(FullDoc, home, doc)) for doc in full_docs]
            side_pages = [(doc, *self._ensure_page(SideDoc, home, doc)) for doc in side_docs]
            self.pages = {p.slug: p for p in Page.objects.child_of(home)}
            self.pages[home.slug] = home
            self.anchors = {doc['slug']: heading_anchors(doc['blocks'])
                            for doc in full_docs + side_docs if doc['slug']}
            if home_doc:
                self.anchors[home.slug] = heading_anchors(home_doc['blocks'])

            # Pass 2: write content, with links resolved.
            if home_doc:
                self._apply(home, HomeDoc, home_doc, home_created, f'HomeDoc "{home.title}"')
            for page_class, pages in ((FullDoc, full_pages), (SideDoc, side_pages)):
                for doc, page, created in pages:
                    if page is not None:
                        self._apply(page, page_class, doc, created, f"{page_class.__name__} {doc['title']!r}")

            bindings = self._load_bindings((doc, page) for doc, page, _ in side_pages)
            menu = self._load_menu((doc, page) for doc, page, _ in full_pages)
            if options['dry_run']:
                transaction.set_rollback(True)

        c = self.counts
        summary = (f"Pages: {c['created']} created, {c['updated']} updated, {c['unchanged']} unchanged, "
                   f"{c['skipped']} skipped. Bindings: {bindings}. Menu items: {menu}.")
        if self.missing_links:
            summary += f" Unresolved doc links: {', '.join(sorted(self.missing_links))}."
        if options['dry_run']:
            summary = 'DRY RUN, nothing saved. ' + summary
        self.stdout.write(self.style.SUCCESS(summary))

    # ---- output --------------------------------------------------------------

    def _line(self, label, status, detail='', style=None):
        text = f'{label:<45}→  {status}' + (f' ({detail})' if detail else '')
        self.stdout.write(style(text) if style else text)

    # ---- content -------------------------------------------------------------

    def _warn_link(self, key, status, detail):
        if key not in self.missing_links:
            self.missing_links.add(key)
            self._line(f'Link doc:{key}', status, detail, style=self.style.WARNING)

    def _resolve(self, slug, section):
        """Attributes for a ``doc:<slug>`` / ``doc:<slug>#<section>`` link, or None to unlink.

        A whole-page link is a Wagtail internal page link, so it survives page moves. Wagtail page
        links can't carry a fragment, so a section link is stored as the page's URL plus ``#section``.
        """
        page = self.pages.get(slug)
        if page is None:
            self._warn_link(slug, 'no page with this slug', 'shown as plain text')
            return None
        if section is None:
            return f'linktype="page" id="{page.pk}"'
        anchors = self.anchors.get(slug)
        if anchors is not None and section not in anchors:
            self._warn_link(f'{slug}#{section}', 'no heading with this anchor', 'linked to the page instead')
            return f'linktype="page" id="{page.pk}"'
        return f'href="{page.url}#{section}"'

    def _raw_stream(self, blocks):
        raw = []
        for block in blocks:
            if block['type'] == 'richtext':
                raw.append({'type': 'richtext', 'value': resolve_doc_links(block['html'], self._resolve)})
            elif block['type'] == 'callout':
                raw.append({'type': 'callout', 'value': {
                    'type': block['kind'], 'body': resolve_doc_links(block['html'], self._resolve)}})
            elif block['type'] == 'table':
                raw.append({'type': 'table', 'value': {
                    'data': block['rows'],
                    'first_row_is_table_header': True,
                    'first_col_is_header': False,
                    'table_header_choice': 'row',
                    'table_caption': '',
                }})
            elif block['type'] == 'code':
                raw.append({'type': 'code', 'value': {'language': block['lang'], 'code': block['text']}})
        return raw

    def _stream(self, page_class, doc):
        """Return the doc's validated StreamField value for `page_class`."""
        stream_block = page_class._meta.get_field('content').stream_block
        try:
            return stream_block.clean(stream_block.to_python(self._raw_stream(doc['blocks'])))
        except ValidationError as exc:
            raise CommandError(f"{doc['file']}: content does not validate: {exc}") from exc

    @staticmethod
    def _comparable(stream_value):
        return [(child.block_type, child.block.get_prep_value(child.value)) for child in stream_value]

    @staticmethod
    def _publish(page):
        page.save_revision().publish()

    # ---- pages ---------------------------------------------------------------

    def _ensure_home(self, doc):
        # The root doc is the HomeDoc whose Promote slug is "docs" (served at /docs/).
        home = HomeDoc.objects.filter(slug='docs').first() or HomeDoc.objects.first()
        if home is not None:
            # A HomeDoc made by hand never got the site pointed at it; do it now (a no-op once it is the root).
            self._point_site_at(home)
            return home, False
        root = Page.get_first_root_node()
        if root is None:
            raise CommandError('Wagtail has no root page. Run migrate first.')
        title = doc['title'] if doc else 'PIPES Documentation'
        home = root.add_child(instance=HomeDoc(title=title, slug='docs', content='[]'))
        if doc is None:
            self._publish(home)
            self.counts['created'] += 1
            self._line(f'HomeDoc "{title}"', 'created', style=self.style.SUCCESS)
        self._point_site_at(home)
        return home, True

    def _point_site_at(self, home):
        """Serve the new HomeDoc at /docs/ when the site still shows Wagtail's placeholder page."""
        site = Site.objects.filter(is_default_site=True).first()
        if site is None:
            Site.objects.create(hostname='localhost', port=80, root_page=home, is_default_site=True)
            self._line('Default site', 'created with HomeDoc as root', style=self.style.SUCCESS)
            return
        current = site.root_page.specific
        if current.pk == home.pk:
            return
        if type(current) is Page:  # Wagtail's generic "Welcome to your new Wagtail site!" page
            site.root_page = home
            site.save()
            self._line(f'Site "{site}"', 'root set to HomeDoc', f'was "{current.title}"', style=self.style.SUCCESS)
        else:
            self._line(f'Site "{site}"', 'root NOT changed',
                       f'it is "{current.title}"; set it to the HomeDoc in Wagtail → Settings → Sites',
                       style=self.style.WARNING)

    def _ensure_schema_doc(self, home):
        """Create the Schema Reference page the docs sidebar links to, if there is none."""
        if SchemaDoc.objects.exists():
            return
        if Page.objects.child_of(home).filter(slug='schemas').exists():
            self._line('SchemaDoc "Schema Reference"', 'skipped', 'slug "schemas" is taken', style=self.style.WARNING)
            return
        page = home.add_child(instance=SchemaDoc(title='Schema Reference', slug='schemas', content='[]'))
        self._publish(page)
        self.counts['created'] += 1
        self._line('SchemaDoc "Schema Reference"', 'created', style=self.style.SUCCESS)

    def _ensure_page(self, page_class, parent, doc):
        """Return (page, created) for the doc's slug, or (None, False) if the slug is taken."""
        slug = doc['slug'] or slugify(doc['title'])
        existing = Page.objects.child_of(parent).filter(slug=slug).first()
        if existing is None:
            return parent.add_child(instance=page_class(title=doc['title'], slug=slug, content='[]')), True
        if isinstance(existing.specific, page_class):
            return existing.specific, False
        self.counts['skipped'] += 1
        self._line(f"{page_class.__name__} {doc['title']!r}", 'skipped',
                   f'slug "{slug}" is taken by a {type(existing.specific).__name__}', style=self.style.WARNING)
        return None, False

    def _apply(self, page, page_class, doc, created, label):
        content = self._stream(page_class, doc)
        if created:
            page.content = content
            self._publish(page)
            self.counts['created'] += 1
            self._line(label, 'created', style=self.style.SUCCESS)
        elif page.title == doc['title'] and self._comparable(page.content) == self._comparable(content):
            self.counts['unchanged'] += 1
            self._line(label, 'unchanged')
        elif self.update:
            page.title = doc['title']
            page.content = content
            self._publish(page)
            self.counts['updated'] += 1
            self._line(label, 'updated', style=self.style.SUCCESS)
        else:
            self.counts['skipped'] += 1
            self._line(label, 'differs, kept', 'use --update to overwrite', style=self.style.WARNING)

    # ---- bindings and menu ---------------------------------------------------

    def _load_bindings(self, side_pages):
        created = repointed = 0
        for doc, page in side_pages:
            if page is None:
                continue
            for view_name in doc['urls']:
                if view_name not in self.url_names:
                    self._line(f'Binding {view_name}', 'skipped', 'no URL with this name', style=self.style.WARNING)
                    continue
                binding = ViewSideDocBinding.objects.filter(view_name=view_name).first()
                if binding is None:
                    ViewSideDocBinding.objects.create(view_name=view_name, page=page)
                    created += 1
                elif binding.page_id != page.pk:
                    if self.update:
                        binding.page = page
                        binding.save(update_fields=['page'])
                        repointed += 1
                    else:
                        self._line(f'Binding {view_name}', 'kept',
                                   f'points to page {binding.page_id}; use --update to re-point',
                                   style=self.style.WARNING)
        return f'{created} created, {repointed} re-pointed'

    def _load_menu(self, full_pages):
        menu = DocsMenu.objects.filter(name=MENU_NAME).first()
        if menu is None:
            menu = DocsMenu.objects.create(name=MENU_NAME, slug=slugify(MENU_NAME))
        items = {item.link_id: item for item in menu.menuitems.all()}
        order = menu.menuitems.count()
        added = renamed = 0
        for doc, page in full_pages:
            if page is None:
                continue
            name = (doc['menu'] or doc['title'])[:60]
            item = items.get(page.pk)
            if item is None:
                DocsMenuItem.objects.create(name=name, link=page, page=menu, sort_order=order)
                order += 1
                added += 1
            elif self.update and item.name != name:
                item.name = name
                item.save(update_fields=['name'])
                renamed += 1
        return f'{added} added, {renamed} renamed'
