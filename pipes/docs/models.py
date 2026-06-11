from django.db import models
from django.http import Http404
from django.shortcuts import render

from wagtail.admin.panels import FieldPanel, InlinePanel, MultiFieldPanel, PageChooserPanel
from wagtail.blocks import RichTextBlock
from wagtail.contrib.routable_page.models import RoutablePageMixin, path
from wagtail.fields import StreamField
from wagtail.models import Page, Orderable
from wagtail.snippets.models import register_snippet
from modelcluster.fields import ParentalKey
from modelcluster.models import ClusterableModel

from .registry import SCHEMA_REGISTRY
from .utils import get_pydantic_model_schema_data


@register_snippet
class DocsMenu(ClusterableModel):
    name = models.CharField(max_length=120)
    slug = models.SlugField(unique=True, help_text="Unique identifier for this menu.")

    panels = [
        MultiFieldPanel([
            FieldPanel("name"),
            FieldPanel("slug"),
        ], heading="Menu"),
        InlinePanel("menuitems", label="Menu Items")
    ]

    class Meta:
        verbose_name = 'Docs Menu'
        verbose_name_plural = 'Docs Menus'
        db_table = 'pipes_docs_menus'

    def __str__(self):
        return self.name


class DocsMenuItem(Orderable):
    name = models.CharField(max_length=60)
    link = models.ForeignKey(
        "FullDoc",
        verbose_name="Link",
        null=True,
        blank=True,
        related_name="+",
        on_delete=models.SET_NULL
    )
    page = ParentalKey("DocsMenu", related_name="menuitems", on_delete=models.CASCADE)

    panels = [
        FieldPanel("name"),
        PageChooserPanel("link")
    ]

    class Meta:
        verbose_name = 'Docs Menu Item'
        verbose_name_plural = 'Docs Menu Items'
        db_table = 'pipes_docs_menuitems'

    def __str__(self):
        return self.name


class ContextMixin:

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        context = self._set_sidebar_context(request, context)

        menu = DocsMenu.objects.first()
        menuitems = {}
        if menu:
            for item in menu.menuitems.all():
                menuitems[item.name] = item.link
        context['menuitems'] = menuitems
        return context

    def _set_sidebar_context(self, request, context):
        context['right_sidebar_expanded'] = False
        context['right_sidebar_toggle_icon_hidden'] = True

        # Left sidebar collapsed for unauthenticated users
        if not request.user.is_authenticated:
            context['left_sidebar_collapsed'] = True
        return context


class HomeDoc(ContextMixin, Page):
    max_count = 1
    template = "home-doc-page.html"

    content = StreamField([
        ('section', RichTextBlock()),
    ])

    content_panels = Page.content_panels + [
        FieldPanel('content', heading="Content"),
    ]

    class Meta:
        verbose_name = 'Home Doc'
        verbose_name_plural = 'Home Doc'
        ordering = ['-first_published_at']
        db_table = 'pipes_docs_home'


class SideDoc(Page):
    template = "side-doc-page.html"

    content = StreamField([
        ('section', RichTextBlock()),
    ])

    content_panels = Page.content_panels + [
        FieldPanel('content', heading="Content"),
    ]

    class Meta:
        verbose_name = 'Side Doc'
        verbose_name_plural = 'Side Docs'
        ordering = ['-first_published_at']
        db_table = 'pipes_docs_side'


class FullDoc(ContextMixin, Page):
    template = "full-doc-page.html"

    content = StreamField([
        ('section', RichTextBlock()),
    ])

    content_panels = Page.content_panels + [
        FieldPanel('content', heading="Content"),
    ]

    class Meta:
        verbose_name = 'Full Doc'
        verbose_name_plural = 'Full Docs'
        ordering = ['-first_published_at']
        db_table = 'pipes_docs_full'


class SchemaDoc(RoutablePageMixin, ContextMixin, Page):
    """
    The main page for schema documentation.

    Supporting routes include:
    - /schemas/
    - /schemas/<schema_name>/
    """
    template = "schema-doc-index-page.html"
    max_count = 1

    content = StreamField([
        ('section', RichTextBlock()),
    ])

    content_panels = Page.content_panels + [
        FieldPanel('content', heading="Content"),
    ]

    class Meta:
        verbose_name = 'Schema Doc'
        verbose_name_plural = 'Schema Docs'
        ordering = ['-first_published_at']
        db_table = 'pipes_docs_schema'

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)

        # Schema index data
        context['schema_info_list'] = [
            {
                'name': name,
                'display_name': registry['display_name'],
                'description': registry['description'],
                'url': self.url + f'{name}/',
            }
            for name, registry in SCHEMA_REGISTRY.items()
        ]
        return context

    @path('project/')
    def project_schema(self, request):
        return self._render_schema_page(request, 'project')

    @path('project_run/')
    def project_run_schema(self, request):
        return self._render_schema_page(request, 'project_run')

    def _render_schema_page(self, request, schema_name):
        if schema_name not in SCHEMA_REGISTRY:
            raise Http404("Schema not found.")

        registry = SCHEMA_REGISTRY[schema_name]
        pydantic_model = registry['pydantic_model']

        context = self.get_context(request)
        context['schema_name'] = schema_name
        context['schema_data'] = get_pydantic_model_schema_data(pydantic_model)

        return render(request, 'schema-doc-detail-page.html', context)

