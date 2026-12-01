import json
from functools import cached_property

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.views.decorators.clickjacking import xframe_options_sameorigin

from pipes.domain.helpers.entity_form import (
    build_entity_form_fields,
    read_entity_form_submission,
)
from pipes.domain.helpers.entity_update import (
    apply_update,
    form_fingerprint,
    plan_hash,
    plan_update,
    schema_class_for,
    user_can_update,
    validate_metadata,
)
from pipes.domain.helpers.stage import (
    STAGE_LABELS,
    STAGE_ROW_FIELD,
    entity_stage,
    has_stored_mark,
)
from pipes.domain.models import Entity
from pipes.family.contrib.default.policies.field_rules import complete_editable_labels
from pipes.family.utils import get_kind_label

EDITOR_LEVEL = 3
NO_CHANGES_MESSAGE = 'No changes to apply.'
BAD_PROPOSAL_MESSAGE = 'The proposed changes could not be read. Review your edits and try again.'
UNCONFIRMED_MESSAGE = 'Tick “I have reviewed these impacts” to apply.'
PLAN_CHANGED_MESSAGE = 'The impacts changed since you reviewed them. Review them again.'

# The review table lists the impacts that block first, then those to confirm, then the notes.
SEVERITY_ORDER = {'conflict': 0, 'warning': 1, 'info': 2}
FLAGGED_SEVERITIES = ('warning', 'conflict')

# Values of the hidden `proposed_stage` field that carries the stage choice through the review step.
STAGE_COMPLETE = 'complete'
STAGE_OPEN = 'open'


def _reject_constant(name):
    raise ValueError(f'Non-finite JSON constant: {name}')


def parse_json_object(text) -> dict | None:
    """Parse ``text`` as a JSON object; None for anything else (incl. NaN/Infinity)."""
    try:
        value = json.loads(text or '', parse_constant=_reject_constant)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


class EntityUpdateBaseView(LoginRequiredMixin, View):
    """Edit -> review -> apply flow for one entity's metadata.

    Subclasses set ``kind`` and ``template_name`` and override ``get_entity``,
    ``get_success_url``, ``get_cancel_url`` and ``get_breadcrumbs`` to fit their
    URL scheme and layout.

    A subclass that sets ``embed_template_name`` also serves the flow inside an
    iframe (``?embed=1`` on GET, ``embed=1`` in every POST): chrome-free pages,
    framable by this origin only, and a done page instead of the success
    redirect (see ADR 0031).
    """

    kind: str = ''
    template_name: str | None = None
    embed_template_name: str | None = None
    done_template_name = 'entity-update-done.html'
    embed = False

    def get_entity(self, request, **kwargs) -> Entity:
        return get_object_or_404(Entity, pk=kwargs['pk'])

    def get_success_url(self, entity) -> str:
        raise NotImplementedError

    def get_cancel_url(self, entity) -> str:
        raise NotImplementedError

    def get_breadcrumbs(self, entity) -> list[tuple[str, str | None]]:
        return []

    def get_sidebar_entity(self, entity) -> Entity:
        """The entity the left sidebar is built around (the project, for a run)."""
        return entity

    # -- request handling --------------------------------------------------

    def dispatch(self, request, *args, **kwargs):
        self.embed = request.GET.get('embed') == '1' or request.POST.get('embed') == '1'
        response = self.dispatch_update(request, *args, **kwargs)
        if self.embed:
            # Same-origin framing for every embed response, redirects included.
            response = xframe_options_sameorigin(lambda _request: response)(request)
        return response

    def get_template_name(self) -> str:
        if not self.embed:
            return self.template_name
        if not self.embed_template_name:
            raise Http404
        return self.embed_template_name

    def dispatch_update(self, request, *args, **kwargs):
        if not self.template_name:
            raise ImproperlyConfigured(
                f'{type(self).__name__} must set template_name.'
            )
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.entity = self.get_entity(request, **kwargs)
        if self.entity.kind != self.kind or self.entity.current_version is None:
            raise Http404
        self.schema_class = schema_class_for(self.entity)
        if self.schema_class is None:
            raise Http404
        if not user_can_update(request.user, self.entity, min_level=EDITOR_LEVEL):
            raise PermissionDenied
        self.label = get_kind_label(self.entity.family, self.entity.kind)
        self.get_template_name()  # 404 now when embed is asked of a view that has none
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        return self.render_edit(request, self.current_metadata())

    def post(self, request, *args, **kwargs):
        if request.POST.get('fingerprint') != form_fingerprint(self.entity):
            messages.error(
                request,
                f'This {self.label.lower()} changed since you opened it. Reload and try again.',
                extra_tags='danger',
            )
            return redirect(request.path + '?embed=1' if self.embed else request.path)

        action = request.POST.get('action')
        if action == 'review':
            return self.handle_review(request)
        if action == 'edit':
            return self.handle_edit(request)
        if action == 'apply':
            return self.handle_apply(request)
        return HttpResponseBadRequest('Unknown action.')

    # -- actions -----------------------------------------------------------

    def handle_review(self, request):
        # Rows are matched to stored rows by position, so read against the dict
        # the form was rendered from (the current metadata unless it was re-rendered).
        base = parse_json_object(request.POST.get('base_json')) or self.current_metadata()
        proposed = read_entity_form_submission(
            base, self.schema_class, request.POST, kind=self.kind,
        )
        complete = self.read_checkbox(request)
        errors = validate_metadata(self.entity, proposed)
        if errors:
            return self.render_edit(request, proposed, errors=errors, complete=complete)
        plan = plan_update(
            self.entity, proposed, complete=complete, stage=self.current_stage,
        )
        if not plan.change_summary:
            messages.info(request, NO_CHANGES_MESSAGE)
            return self.render_edit(request, proposed, complete=complete)
        return self.render_review(request, proposed, plan, complete)

    def handle_edit(self, request):
        proposed = self.parse_proposed(request)
        complete = self.read_proposed_stage(request)
        if proposed is None or complete is self.BAD_STAGE:
            return self.render_edit(
                request, self.current_metadata(), errors=[BAD_PROPOSAL_MESSAGE]
            )
        return self.render_edit(request, proposed, complete=complete)

    def handle_apply(self, request):
        proposed = self.parse_proposed(request)
        complete = self.read_proposed_stage(request)
        if proposed is None or complete is self.BAD_STAGE:
            return self.render_edit(
                request, self.current_metadata(), errors=[BAD_PROPOSAL_MESSAGE]
            )
        # The tick belongs to the plan the user reviewed: when the plan has a warning or a conflict
        # and its rows are not the ones that were shown, show it again and write nothing.
        if not validate_metadata(self.entity, proposed):
            fresh = plan_update(self.entity, proposed, complete=complete, stage=self.current_stage)
            if (fresh.needs_confirm or not fresh.can_apply) \
                    and request.POST.get('plan_hash') != plan_hash(fresh):
                return self.render_review(
                    request, proposed, fresh, complete, errors=[PLAN_CHANGED_MESSAGE],
                )
        result = apply_update(
            self.entity, proposed, request.user, complete=complete,
            confirm_warnings=request.POST.get('confirm_warnings') == 'on',
        )
        if result.ok:
            if self.embed:
                return render(request, self.done_template_name, {
                    'entity_pk': self.entity.pk,
                    'metadata': self.current_metadata(),
                })
            name = proposed.get('name') or self.entity.name
            messages.success(request, f'{self.label} "{name}" updated.')
            return redirect(self.get_success_url(self.entity))
        if result.reason == 'conflict':
            return self.render_review(request, proposed, result.plan, complete)
        if result.reason == 'unconfirmed':
            return self.render_review(
                request, proposed, result.plan, complete,
                errors=[UNCONFIRMED_MESSAGE], confirm_missing=True,
            )
        if result.reason == 'invalid':
            return self.render_edit(request, proposed, errors=result.errors, complete=complete)
        raise Http404

    # -- helpers -----------------------------------------------------------

    def current_metadata(self) -> dict:
        return self.entity.current_version.metadata

    @staticmethod
    def parse_proposed(request) -> dict | None:
        return parse_json_object(request.POST.get('proposed_json'))

    # Stage control (ADR 0037 §3): a "Mark as Complete" checkbox on the edit page and a hidden
    # `proposed_stage` on the review page. Only a kind with a stored mark has them; for any
    # other kind (a task) every stage input is ignored.
    BAD_STAGE = object()

    @cached_property
    def current_stage(self):
        """The entity's stage before any change, derived once per request."""
        return entity_stage(self.entity)

    @property
    def has_stage_control(self) -> bool:
        return has_stored_mark(self.entity)

    def read_checkbox(self, request) -> bool | None:
        """The wanted mark from the edit form: True checked, False unchecked, None without a control."""
        if not self.has_stage_control:
            return None
        return request.POST.get('mark_complete') == 'on'

    def read_proposed_stage(self, request):
        """The wanted mark from the review form; None when absent, ``BAD_STAGE`` when unreadable."""
        if not self.has_stage_control:
            return None
        value = request.POST.get('proposed_stage')
        if value is None or value == '':
            return None
        if value == STAGE_COMPLETE:
            return True
        if value == STAGE_OPEN:
            return False
        return self.BAD_STAGE

    def base_context(self, mode, errors=None):
        return {
            'entity': self.entity,
            'sidebar_entity': self.get_sidebar_entity(self.entity),
            'kind': self.kind,
            'embed': self.embed,
            'label': self.label,
            'mode': mode,
            'errors': errors or [],
            'cancel_url': self.get_cancel_url(self.entity),
            'breadcrumbs': self.get_breadcrumbs(self.entity),
            'fingerprint': form_fingerprint(self.entity),
        }

    def stage_context(self, complete: bool | None) -> dict:
        """Template context of the stage control; `complete` is the wanted mark, None for the stored one."""
        if not self.has_stage_control:
            return {'stage_control': False}
        stored = self.entity.completed_at is not None
        wanted = stored if complete is None else complete
        return {
            'stage_control': True,
            'mark_complete': wanted,
            'proposed_stage': STAGE_COMPLETE if wanted else STAGE_OPEN,
            'stage_label': STAGE_LABELS[self.current_stage],
            'complete_editable': complete_editable_labels(self.entity.kind),
        }

    def is_complete_task(self) -> bool:
        """A task is Complete when its stored status is SUCCESS (ADR 0037 §2); only a task has this note."""
        return self.kind == 'task' and self.current_metadata().get('status') == 'SUCCESS'

    def render_edit(self, request, metadata, errors=None, complete=None):
        context = self.base_context('edit', errors)
        context['fields'] = build_entity_form_fields(metadata, self.schema_class, kind=self.kind)
        context['base_json'] = json.dumps(metadata)
        context['complete_task_note'] = self.is_complete_task()
        context.update(self.stage_context(complete))
        return render(request, self.get_template_name(), context)

    def render_review(self, request, proposed, plan, complete=None, errors=None, confirm_missing=False):
        context = self.base_context('review', errors)
        plan_dict = plan.to_dict()
        # sorted() is stable: rows keep the engine's order within a severity.
        plan_dict['impacts'] = sorted(
            plan_dict['impacts'], key=lambda row: SEVERITY_ORDER.get(row['impact'], len(SEVERITY_ORDER)),
        )
        context.update(
            confirm_missing=confirm_missing,
            flagged_count=sum(1 for row in plan_dict['impacts'] if row['impact'] in FLAGGED_SEVERITIES),
            plan=plan_dict,
            # The Stage row is a mark, not a field: the apply modal counts the others.
            field_change_count=sum(
                1 for row in plan_dict['change_summary'] if row['field'] != STAGE_ROW_FIELD
            ),
            can_apply=plan.can_apply,
            needs_confirm=plan.needs_confirm,
            plan_hash=plan_hash(plan),
            proposed_json=json.dumps(proposed),
        )
        context.update(self.stage_context(complete))
        return render(request, self.get_template_name(), context)
