from pipes.docs.models import ViewSideDocBinding
from pipes.docs.utils import _is_orphaned

# Wagtail serves all CMS pages through a single view name.
# For these we key the binding on the URL path instead.
_WAGTAIL_VIEW_NAMES = {'wagtail_serve', 'wagtailcore_serve'}


def _binding_key(view_name, request):
    """Return the key used to look up a ViewSideDocBinding for this request."""
    if view_name in _WAGTAIL_VIEW_NAMES:
        return request.path.rstrip('/') or '/'
    return view_name


def side_doc_context(request):
    resolver_match = getattr(request, 'resolver_match', None)
    view_name = getattr(resolver_match, 'view_name', None)
    if not view_name:
        return {'side_doc_pages': []}

    key = _binding_key(view_name, request)

    binding = (
        ViewSideDocBinding.objects
        .filter(view_name=key)
        .select_related('page')
        .first()
    )

    side_doc_page = binding.page if binding else None
    orphaned = _is_orphaned(binding) if binding else False

    ctx = {
        'side_doc_page': side_doc_page,
        'side_doc_view_name': key,
        'side_doc_binding_orphaned': orphaned,
    }

    is_wagtail_view = view_name in _WAGTAIL_VIEW_NAMES
    if not is_wagtail_view and side_doc_page is None and not orphaned:
        if not (hasattr(request, 'user') and request.user.is_superuser):
            ctx['right_sidebar_hidden'] = True

    if hasattr(request, 'user') and request.user.is_superuser:
        from pipes.docs.models import SideDoc
        ctx['side_doc_pages'] = list(SideDoc.objects.filter(live=True).order_by('title'))
    else:
        ctx['side_doc_pages'] = []

    return ctx
