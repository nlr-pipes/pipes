"""Template context shared by every documentation page (Wagtail pages and the search page)."""


def docs_page_context(request, context):
    """Add the docs sidebar and layout entries to `context` and return it."""
    from pipes.docs.models import DocsMenu, FullDoc
    from pipes.docs.registry import SCHEMA_REGISTRY

    context['right_sidebar_expanded'] = False
    context['right_sidebar_toggle_icon_hidden'] = True
    context['right_sidebar_hidden'] = True
    context['hide_family_switcher'] = True
    if not request.user.is_authenticated:
        context['left_sidebar_hidden'] = True
        context['docs_container_class'] = 'container py-4'
    else:
        context['docs_container_class'] = 'container-fluid px-4 my-4'

    menu = DocsMenu.objects.first()
    context['menuitems'] = list(menu.menuitems.select_related('link').order_by('sort_order')) if menu else []
    context['schema_registry'] = SCHEMA_REGISTRY
    if request.user.is_authenticated and request.user.is_superuser:
        context['full_doc_pages'] = list(FullDoc.objects.filter(live=True).order_by('title'))
    else:
        context['full_doc_pages'] = []
    return context
