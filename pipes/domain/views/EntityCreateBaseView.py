from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.shortcuts import redirect, render
from django.views import View

from pipes.domain.helpers.entity_create import create_entity_from_metadata
from pipes.domain.helpers.entity_form import (
    build_entity_form_fields,
    read_entity_form_submission,
)
from pipes.domain.helpers.entity_update import (
    VALIDATOR_MAP,
    user_can_update,
    validate_new_metadata,
)
from pipes.domain.models import Entity
from pipes.family.utils import get_kind_label

EDITOR_LEVEL = 3


class EntityCreateBaseView(LoginRequiredMixin, View):
    """Fill in a blank form, validate it, and create a new entity under a parent.

    Subclasses set ``kind``, ``template_name`` and ``parent_label`` (the relationship label
    from the parent to the new entity) and override ``get_parent``, ``get_success_url``,
    ``get_cancel_url`` and ``get_breadcrumbs`` to fit their URL scheme and layout. The
    creator needs the Editor role on the parent (or an owning project of it).
    """

    kind: str = ''
    template_name: str | None = None
    parent_label: str = ''

    def get_parent(self, request, **kwargs) -> Entity:
        raise NotImplementedError

    def get_success_url(self, entity) -> str:
        raise NotImplementedError

    def get_cancel_url(self, parent) -> str:
        raise NotImplementedError

    def get_breadcrumbs(self, parent) -> list[tuple[str, str | None]]:
        return []

    def get_sidebar_entity(self, parent) -> Entity:
        """The entity the left sidebar is built around."""
        return parent

    # -- request handling --------------------------------------------------

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        name = type(self).__name__
        if not self.template_name:
            raise ImproperlyConfigured(f'{name} must set template_name.')
        if not self.parent_label:
            raise ImproperlyConfigured(f'{name} must set parent_label.')
        if not self.kind or self.kind not in VALIDATOR_MAP:
            raise ImproperlyConfigured(f'{name} must set a kind that has a validator.')
        self.parent = self.get_parent(request, **kwargs)
        if not user_can_update(request.user, self.parent, min_level=EDITOR_LEVEL):
            raise PermissionDenied
        self.schema_class = VALIDATOR_MAP[self.kind].SCHEMA_CLASS
        self.label = get_kind_label(self.parent.family, self.kind)
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        return self.render_form(request, {})

    def post(self, request, *args, **kwargs):
        proposed = read_entity_form_submission({}, self.schema_class, request.POST)
        metadata, errors = validate_new_metadata(self.kind, self.parent, proposed)
        if errors:
            return self.render_form(request, proposed, errors=errors)
        entity = create_entity_from_metadata(
            self.kind, self.parent, self.parent_label, metadata, request.user
        )
        messages.success(request, f'{self.label} "{metadata["name"]}" created.')
        return redirect(self.get_success_url(entity))

    # -- helpers -----------------------------------------------------------

    def render_form(self, request, metadata, errors=None):
        return render(request, self.template_name, {
            'entity': self.get_sidebar_entity(self.parent),
            'parent': self.parent,
            'kind': self.kind,
            'label': self.label,
            'fields': build_entity_form_fields(metadata, self.schema_class),
            'errors': errors or [],
            'cancel_url': self.get_cancel_url(self.parent),
            'breadcrumbs': self.get_breadcrumbs(self.parent),
        })
