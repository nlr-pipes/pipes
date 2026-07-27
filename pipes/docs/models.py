from django.db import models
from django.http import Http404
from django.shortcuts import render

from wagtail.admin.panels import FieldPanel, InlinePanel, MultiFieldPanel, PageChooserPanel
from wagtail.contrib.routable_page.models import RoutablePageMixin, path
from wagtail.fields import StreamField
from wagtail.models import Page, Orderable

from .blocks import ContentBlock
from modelcluster.fields import ParentalKey
from modelcluster.models import ClusterableModel

from .registry import SCHEMA_REGISTRY, get_schema_class
from .utils import get_pydantic_model_schema_data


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
        menuitems = list(menu.menuitems.select_related('link').order_by('sort_order')) if menu else []
        context['menuitems'] = menuitems
        context['schema_registry'] = SCHEMA_REGISTRY

        if request.user.is_authenticated and request.user.is_superuser:
            context['full_doc_pages'] = list(FullDoc.objects.filter(live=True).order_by('title'))
        else:
            context['full_doc_pages'] = []

        return context

    def _set_sidebar_context(self, request, context):
        context['right_sidebar_expanded'] = False
        context['right_sidebar_toggle_icon_hidden'] = True
        context['right_sidebar_hidden'] = True
        context['hide_family_switcher'] = True

        if not request.user.is_authenticated:
            context['left_sidebar_hidden'] = True
            context['docs_container_class'] = 'container py-4'
        else:
            context['docs_container_class'] = 'container-fluid px-4 my-4'
        return context


class HomeDoc(ContextMixin, Page):
    max_count = 1
    template = "home-doc-page.html"

    content = StreamField(ContentBlock(), blank=True, use_json_field=True)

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

    content = StreamField(ContentBlock(), blank=True, use_json_field=True)

    content_panels = Page.content_panels + [
        FieldPanel('content', heading="Content"),
    ]

    class Meta:
        verbose_name = 'Side Doc'
        verbose_name_plural = 'Side Docs'
        ordering = ['-first_published_at']
        db_table = 'pipes_docs_side'


class ViewSideDocBinding(models.Model):
    view_name = models.CharField(max_length=200, unique=True)
    page = models.ForeignKey(
        "SideDoc",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bindings",
    )

    class Meta:
        verbose_name = 'View SideDoc Binding'
        verbose_name_plural = 'View SideDoc Bindings'
        db_table = "pipes_docs_view_sidedoc_binding"

    def __str__(self):
        return f"{self.view_name} → {self.page}"


class FullDoc(ContextMixin, Page):
    template = "full-doc-page.html"

    content = StreamField(ContentBlock(), blank=True, use_json_field=True)

    content_panels = Page.content_panels + [
        FieldPanel('content', heading="Content"),
    ]

    class Meta:
        verbose_name = 'Full Doc'
        verbose_name_plural = 'Full Docs'
        ordering = ['-first_published_at']
        db_table = 'pipes_docs_full'


class SchemaDoc(RoutablePageMixin, ContextMixin, Page):
    template = "schema-doc-index-page.html"
    max_count = 1

    content = StreamField(ContentBlock(), blank=True, use_json_field=True)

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
        context['schema_registry'] = SCHEMA_REGISTRY
        return context

    @path('<str:family>/<str:class_name>/')
    def schema_detail(self, request, family, class_name):
        model_class = get_schema_class(family, class_name)
        if model_class is None:
            raise Http404("Schema not found.")
        context = self.get_context(request)
        context['family'] = family
        context['class_name'] = class_name
        context['schema_data'] = get_pydantic_model_schema_data(model_class)
        return render(request, 'schema-doc-detail-page.html', context)

