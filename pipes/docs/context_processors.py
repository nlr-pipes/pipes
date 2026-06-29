from pipes.docs.models import ViewSideDocBinding
from pipes.docs.utils import _is_orphaned

# View name prefixes that belong to Wagtail page rendering.
# ContextMixin already manages right_sidebar for these — don't override.
_WAGTAIL_VIEW_NAMES = {'wagtail_serve', 'wagtailcore_serve'}


def side_doc_context(request):
    resolver_match = getattr(request, 'resolver_match', None)
    view_name = getattr(resolver_match, 'view_name', None)
    if not view_name:
        return {'side_doc_pages': []}

    binding = (
        ViewSideDocBinding.objects
        .filter(view_name=view_name)
        .select_related('page')
        .first()
    )

    side_doc_page = binding.page if binding else None
    orphaned = _is_orphaned(binding) if binding else False

    ctx = {
        'side_doc_page': side_doc_page,
        'side_doc_view_name': view_name,
        'side_doc_binding_orphaned': orphaned,
    }

    # Only set right_sidebar_hidden for non-Wagtail views when there's nothing to show
    is_wagtail_view = view_name in _WAGTAIL_VIEW_NAMES
    if not is_wagtail_view and side_doc_page is None and not orphaned:
        if not (hasattr(request, 'user') and request.user.is_superuser):
            ctx['right_sidebar_hidden'] = True

    # Inject side_doc_pages for superusers (used by Task 4 right sidebar chooser)
    if hasattr(request, 'user') and request.user.is_superuser:
        from pipes.docs.models import SideDoc
        ctx['side_doc_pages'] = list(SideDoc.objects.filter(live=True).order_by('title'))
    else:
        ctx['side_doc_pages'] = []

    return ctx
