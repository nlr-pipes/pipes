"""Mark as Complete / reopen from the update form (ADR 0037 §3)."""

import json
import re
from html import escape as html_escape

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from pipes.domain.helpers.entity_form import build_entity_form_fields
from pipes.domain.helpers.entity_update import form_fingerprint, plan_hash, plan_update
from pipes.domain.helpers.stage import entity_stage, reopen, set_complete
from pipes.domain.models import Entity, EntityVersion
from pipes.domain.tests.form_helpers import post_from_fields
from pipes.family.contrib.default.policies.field_rules import complete_editable_labels
from pipes.family.contrib.default.schemas.model import ModelSchema
from pipes.family.contrib.default.schemas.project import ProjectSchema
from pipes.family.contrib.default.schemas.task import TaskSchema
from pipes.project.tests.test_project_dataset_update_view import make_dataset
from pipes.project.tests.test_project_model_run_update_view import make_model_run
from pipes.project.tests.test_project_model_update_view import make_model, make_run, valid_model_meta
from pipes.project.tests.test_project_task_update_view import make_task, valid_task_meta
from pipes.project.tests.test_project_update_view import (
    bind,
    make_entity,
    message_texts,
    stored_metadata,
    valid_project_meta,
)

User = get_user_model()

NO_CHANGES = 'No changes to apply.'
CHANGE = [{'field': 'description', 'from': 'x', 'to': 'New words'}]


class StageFormBase(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(meta=valid_project_meta())
        self.run = make_run(self.project)
        self.meta = valid_model_meta()
        self.model = make_model(self.run, self.meta)
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_model_update', args=[self.project.pk, self.model.pk])
        self.client.force_login(self.editor)

    def fresh(self, entity=None):
        return Entity.objects.get(pk=(entity or self.model).pk)

    def review_data(self, mark=None, meta=None, **overrides):
        meta = self.meta if meta is None else meta
        data = post_from_fields(build_entity_form_fields(meta, ModelSchema))
        data['fingerprint'] = form_fingerprint(self.fresh())
        data['action'] = 'review'
        if mark:
            data['mark_complete'] = 'on'
        data.update(overrides)
        return data

    def review(self, mark=None, **overrides):
        return self.client.post(self.url, self.review_data(mark, **overrides))

    def reviewed_hash(self, proposed, stage=None):
        """The hash the review page would carry for this proposal and stage."""
        complete = None if stage is None else stage == 'complete'
        return plan_hash(plan_update(self.fresh(), proposed, complete=complete))

    def apply(self, proposed, stage=None, fingerprint=None, reviewed=False):
        """Post an apply; `reviewed` carries the plan hash a review of this proposal would have shown."""
        data = {
            'action': 'apply',
            'fingerprint': fingerprint or form_fingerprint(self.fresh()),
            'proposed_json': json.dumps(proposed),
        }
        if stage is not None:
            data['proposed_stage'] = stage
        if reviewed:
            data['plan_hash'] = self.reviewed_hash(proposed, stage)
        return self.client.post(self.url, data)

    def mark(self):
        set_complete(self.model, self.editor)
        return self.fresh()


class StageCheckboxTest(StageFormBase):
    def test_edit_page_shows_an_unchecked_mark_as_complete_box(self):
        response = self.client.get(self.url)
        body = response.content.decode()
        self.assertIn('name="mark_complete"', body)
        self.assertIn('Mark as Complete', body)
        self.assertNotRegex(body, r'name="mark_complete"[^>]*checked')
        self.assertTrue(response.context['stage_control'])
        self.assertFalse(response.context['mark_complete'])

    def test_checkbox_is_checked_when_the_entity_is_marked(self):
        self.mark()
        response = self.client.get(self.url)
        self.assertTrue(response.context['mark_complete'])
        self.assertRegex(response.content.decode(), r'name="mark_complete"[^>]*checked')

    def test_help_text_names_what_complete_blocks(self):
        body = self.client.get(self.url).content.decode()
        self.assertIn('While Complete, only', body)
        self.assertIn('description', body)
        self.assertIn('display name', body)

    def test_project_help_text_lists_exactly_what_can_change_while_complete(self):
        response = self.client.get(reverse('project_update', args=[self.project.pk]))
        self.assertEqual(
            response.context['complete_editable'],
            [
                'description',
                'milestones (only the name and description of a milestone)',
                'name',
                'owner',
                'title',
            ],
        )
        self.assertContains(
            response,
            'While Complete, only description, milestones (only the name and description of a '
            'milestone), name, owner, title can change',
        )

    def test_project_run_help_text_says_topology_is_only_partly_editable(self):
        response = self.client.get(
            reverse('project_run_update', args=[self.project.pk, self.run.pk])
        )
        self.assertEqual(
            response.context['complete_editable'],
            ['description', 'name', 'topology (only the description and notes of a handoff)'],
        )
        self.assertContains(
            response,
            'While Complete, only description, name, topology (only the description and notes '
            'of a handoff) can change',
        )

    def test_model_run_help_text_lists_description_and_notes(self):
        model_run = make_model_run(self.model)
        response = self.client.get(
            reverse('project_model_run_update', args=[self.project.pk, model_run.pk])
        )
        self.assertEqual(response.context['complete_editable'], ['description', 'notes'])
        self.assertContains(response, 'While Complete, only description, notes can change')

    def test_dataset_help_text_lists_the_non_structural_fields_and_name(self):
        dataset = make_dataset(make_model_run(self.model))
        response = self.client.get(
            reverse('project_dataset_update', args=[self.project.pk, dataset.pk])
        )
        expected = [
            'comments', 'description', 'display name', 'location', 'name', 'other',
            'previous version', 'registration author', 'relevant links', 'resource url',
        ]
        self.assertEqual(response.context['complete_editable'], expected)
        self.assertContains(
            response, 'While Complete, only ' + ', '.join(expected) + ' can change',
        )

    def test_task_has_no_stage_help_text_but_its_labels_are_defined(self):
        # A task's stage follows its status, so its form has no Stage fieldset (and no help text);
        # the labels the engine would show are the Non-structural fields plus status.
        task = make_task(make_dataset(make_model_run(self.model)))
        response = self.client.get(
            reverse('project_task_update', args=[self.project.pk, task.pk])
        )
        self.assertNotContains(response, 'While Complete, only')
        self.assertNotIn('complete_editable', response.context)
        self.assertEqual(
            complete_editable_labels('task'),
            ['description', 'label', 'logs', 'name', 'notes', 'status'],
        )

    def test_current_stage_is_shown(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['stage_label'], 'Planning')
        make_model_run(self.model)
        self.assertEqual(self.client.get(self.url).context['stage_label'], 'In Progress')

    def test_project_form_has_the_checkbox(self):
        response = self.client.get(reverse('project_update', args=[self.project.pk]))
        self.assertContains(response, 'name="mark_complete"')

    def test_task_form_has_no_checkbox(self):
        mr = make_model_run(self.model)
        task = make_task(make_dataset(mr))
        response = self.client.get(
            reverse('project_task_update', args=[self.project.pk, task.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'mark_complete')
        self.assertFalse(response.context['stage_control'])


class MarkCompleteReviewTest(StageFormBase):
    def test_stage_only_change_reviews_as_a_change(self):
        response = self.review(mark=True)
        self.assertEqual(response.context['mode'], 'review')
        self.assertNotIn(NO_CHANGES, message_texts(response))
        self.assertEqual(
            response.context['plan']['change_summary'],
            [{'field': 'Stage', 'from': 'Planning', 'to': 'Complete'}],
        )
        self.assertContains(response, 'name="proposed_stage" value="complete"', count=2)
        self.assertTrue(response.context['can_apply'])

    def test_review_does_not_mark(self):
        self.review(mark=True)
        self.assertIsNone(self.fresh().completed_at)

    def test_unchecked_on_an_unmarked_entity_is_no_change(self):
        response = self.review(mark=False)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn(NO_CHANGES, message_texts(response))

    def test_in_progress_descendants_are_listed_as_warnings(self):
        mr = make_model_run(self.model)
        response = self.review(mark=True)
        warnings = [i for i in response.context['plan']['impacts'] if i['impact'] == 'warning']
        self.assertIn(mr.pk, {w['entity_id'] for w in warnings})
        self.assertTrue(response.context['can_apply'])
        self.assertContains(response, 'still In Progress')

    def test_field_change_and_mark_review_together(self):
        response = self.review(mark=True, description='New words')
        fields = [c['field'] for c in response.context['plan']['change_summary']]
        self.assertEqual(fields, ['Stage', 'description'])
        self.assertTrue(response.context['can_apply'])

    def test_validation_errors_keep_the_checkbox_state(self):
        response = self.review(mark=True, name='')
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['mark_complete'])
        self.assertTrue(response.context['errors'])

    def test_reopen_reviews_as_a_change(self):
        self.mark()
        response = self.review(mark=False)
        self.assertEqual(response.context['mode'], 'review')
        self.assertEqual(
            response.context['plan']['change_summary'],
            [{'field': 'Stage', 'from': 'Complete', 'to': 'Planning'}],
        )
        self.assertContains(response, 'name="proposed_stage" value="open"', count=2)
        self.assertTrue(response.context['can_apply'])

    def test_apply_modal_for_a_stage_only_mark_names_the_mark_not_a_field(self):
        response = self.review(mark=True)
        self.assertEqual(response.context['field_change_count'], 0)
        name = self.meta['name']
        self.assertContains(response, f'Mark <strong>{name}</strong> as Complete?')
        self.assertNotContains(response, 'changed field')

    def test_apply_modal_for_a_stage_only_reopen_names_the_reopen(self):
        self.mark()
        response = self.review(mark=False)
        self.assertEqual(response.context['field_change_count'], 0)
        self.assertContains(response, f'Reopen <strong>{self.meta["name"]}</strong>?')
        self.assertNotContains(response, 'changed field')

    def test_apply_modal_for_a_mark_with_a_field_change_counts_only_the_fields(self):
        response = self.review(mark=True, description='New words')
        self.assertEqual(response.context['field_change_count'], 1)
        self.assertContains(response, 'Save 1 changed field to')
        self.assertContains(response, 'will be marked Complete.')
        self.assertNotContains(response, 'Save 2 changed fields')

    def test_apply_modal_for_a_field_change_only_keeps_its_wording(self):
        response = self.review(description='New words')
        self.assertEqual(response.context['field_change_count'], 1)
        self.assertContains(response, 'Save 1 changed field to')
        self.assertNotContains(response, 'will be marked Complete')

    def test_review_derives_the_stage_once(self):
        from unittest import mock

        from pipes.domain.helpers import stage as stage_module

        real = stage_module.stages_for
        own = []

        def spy(entities):
            entities = list(entities)
            if len(entities) == 1 and entities[0].pk == self.model.pk:
                own.append(1)
            return real(entities)

        with mock.patch.object(stage_module, 'stages_for', side_effect=spy):
            response = self.review(mark=True)
        self.assertEqual(response.context['mode'], 'review')
        self.assertEqual(len(own), 1)

    def test_complete_entity_left_checked_with_no_change_is_no_change(self):
        self.mark()
        response = self.review(mark=True)
        self.assertIn(NO_CHANGES, message_texts(response))

    def test_complete_entity_description_edit_stays_allowed(self):
        self.mark()
        response = self.review(mark=True, description='Edited while complete')
        self.assertEqual(response.context['mode'], 'review')
        self.assertTrue(response.context['can_apply'])

    def test_reopen_together_with_a_locked_field_change_is_a_conflict(self):
        self.mark()
        response = self.review(mark=False, scheduled_end='2026-11-01')
        self.assertEqual(response.context['mode'], 'review')
        self.assertFalse(response.context['can_apply'])
        conflicts = [i for i in response.context['plan']['impacts'] if i['impact'] == 'conflict']
        self.assertEqual([c['field'] for c in conflicts], ['scheduled_end'])

    def test_back_to_edit_restores_the_chosen_stage(self):
        review = self.review(mark=True)
        response = self.client.post(self.url, {
            'action': 'edit',
            'fingerprint': form_fingerprint(self.fresh()),
            'proposed_json': review.context['proposed_json'],
            'proposed_stage': 'complete',
        })
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['mark_complete'])

    def test_back_to_edit_restores_a_reopen(self):
        self.mark()
        response = self.client.post(self.url, {
            'action': 'edit',
            'fingerprint': form_fingerprint(self.fresh()),
            'proposed_json': json.dumps(self.meta),
            'proposed_stage': 'open',
        })
        self.assertFalse(response.context['mark_complete'])


class MarkCompleteApplyTest(StageFormBase):
    def test_apply_marks_the_entity_complete(self):
        response = self.apply(self.meta, stage='complete')
        self.assertEqual(response.status_code, 302)
        model = self.fresh()
        self.assertIsNotNone(model.completed_at)
        self.assertEqual(model.completed_by, self.editor)
        self.assertEqual(entity_stage(model), 'complete')

    def test_apply_marks_and_saves_field_changes_together(self):
        proposed = dict(self.meta, description='Changed and done')
        self.apply(proposed, stage='complete')
        self.assertEqual(stored_metadata(self.model)['description'], 'Changed and done')
        self.assertIsNotNone(self.fresh().completed_at)

    def test_apply_reopens(self):
        self.mark()
        response = self.apply(self.meta, stage='open')
        self.assertEqual(response.status_code, 302)
        model = self.fresh()
        self.assertIsNone(model.completed_at)
        self.assertIsNone(model.completed_by)

    def test_reopen_plus_field_change_is_refused(self):
        self.mark()
        proposed = dict(self.meta, scheduled_end='2026-11-01')
        response = self.apply(proposed, stage='open')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'review')
        self.assertFalse(response.context['can_apply'])
        self.assertEqual(stored_metadata(self.model), self.meta)
        self.assertIsNotNone(self.fresh().completed_at)

    def test_reopen_then_edit_takes_two_applies(self):
        self.mark()
        self.apply(self.meta, stage='open')
        proposed = dict(self.meta, scheduled_end='2026-11-01')
        response = self.apply(proposed, stage='open')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(stored_metadata(self.model)['scheduled_end'], '2026-11-01')

    def test_a_missing_proposed_stage_leaves_the_mark_alone(self):
        self.mark()
        self.apply(dict(self.meta, description='x'))
        self.assertIsNotNone(self.fresh().completed_at)

    def test_an_unknown_proposed_stage_is_a_bad_proposal(self):
        response = self.apply(self.meta, stage='finished')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        self.assertIsNone(self.fresh().completed_at)

    def test_conflict_re_render_keeps_the_reopen_choice(self):
        self.mark()
        response = self.apply(dict(self.meta, scheduled_end='2026-11-01'), stage='open')
        self.assertEqual(response.context['mode'], 'review')
        self.assertEqual(response.context['proposed_stage'], 'open')
        self.assertFalse(response.context['mark_complete'])
        self.assertContains(response, 'name="proposed_stage" value="open"', count=2)

    def test_conflict_re_render_keeps_the_mark_choice(self):
        # The model changed to Complete in another request after the review was rendered.
        stale_meta = dict(self.meta, scheduled_end='2026-11-01')
        self.mark()
        response = self.apply(stale_meta, stage='complete')
        self.assertEqual(response.context['mode'], 'review')
        self.assertFalse(response.context['can_apply'])
        self.assertEqual(response.context['proposed_stage'], 'complete')
        self.assertContains(response, 'name="proposed_stage" value="complete"', count=2)

    def test_invalid_apply_re_renders_the_edit_page_with_the_checkbox_state(self):
        response = self.apply(dict(self.meta, name=''), stage='complete')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        self.assertTrue(response.context['mark_complete'])
        self.assertRegex(response.content.decode(), r'name="mark_complete"[^>]*checked')
        self.assertIsNone(self.fresh().completed_at)

    def test_success_message(self):
        response = self.apply(self.meta, stage='complete')
        self.assertEqual(response.status_code, 302)
        self.assertIn('updated', ' '.join(message_texts(response)))


class ConfirmStepTest(StageFormBase):
    """The review page asks for "I have reviewed these impacts" only for a plan with a warning."""

    CHECKBOX = 'name="confirm_warnings"'

    def review_with_warning(self):
        make_model_run(self.model)  # an In Progress descendant: marking Complete warns about it
        return self.review(mark=True)

    def test_a_plan_with_a_warning_shows_the_checkbox_and_disables_apply(self):
        response = self.review_with_warning()
        self.assertTrue(response.context['needs_confirm'])
        self.assertTrue(response.context['plan']['needs_confirm'])
        body = response.content.decode()
        self.assertContains(response, self.CHECKBOX, count=1)
        self.assertContains(response, 'I have reviewed these impacts')
        # Both the review-page Apply and the modal Apply wait for the tick.
        self.assertEqual(len(re.findall(r'<button[^>]*data-requires-confirm', body)), 2)
        self.assertRegex(body, r'data-bs-target="#applyUpdateModal"[^>]*data-requires-confirm[^>]*disabled')
        self.assertRegex(
            body, r'name="action" value="apply"[^>]*data-requires-confirm[^>]*disabled',
        )
        self.assertNotRegex(body, r'name="confirm_warnings"[^>]*checked')

    def test_the_checkbox_belongs_to_the_apply_form(self):
        body = self.review_with_warning().content.decode()
        self.assertRegex(body, r'name="confirm_warnings" form="applyUpdateForm"')
        self.assertIn('id="applyUpdateForm"', body)

    def test_a_stage_only_plan_has_no_checkbox_and_apply_is_enabled(self):
        response = self.review(mark=True)
        self.assertFalse(response.context['needs_confirm'])
        self.assertNotContains(response, self.CHECKBOX)
        self.assertNotRegex(response.content.decode(), r'<button[^>]*data-requires-confirm')
        self.assertNotRegex(
            response.content.decode(), r'name="action" value="apply"[^>]*disabled',
        )

    def test_a_field_only_plan_has_no_checkbox(self):
        response = self.review(description='New words')
        self.assertFalse(response.context['needs_confirm'])
        self.assertNotContains(response, self.CHECKBOX)

    def test_an_info_only_plan_has_no_checkbox_and_applies_without_confirmation(self):
        from unittest import mock

        from pipes.domain.impact import ImpactPlan, ImpactRow
        from pipes.domain.helpers import entity_update

        info = ImpactRow(
            entity_id=self.model.pk, entity_name='M', kind='model', direction='downstream',
            field=None, current_value=None, impact='info', message='for your information',
        )
        plan = ImpactPlan(entity=self.model, change_summary=CHANGE, impacts=[info])
        with mock.patch.object(entity_update, 'ImpactAnalyzer') as analyzer:
            analyzer.return_value.analyze.return_value = plan
            review = self.review(description='New words')
            self.assertFalse(review.context['needs_confirm'])
            self.assertNotContains(review, self.CHECKBOX)
            self.assertContains(review, 'background-color:#626D72')
            applied = self.apply(dict(self.meta, description='New words'))
        self.assertEqual(applied.status_code, 302)
        self.assertEqual(stored_metadata(self.model)['description'], 'New words')

    def test_severities_have_distinct_colours(self):
        from unittest import mock

        from pipes.domain.impact import ImpactPlan, ImpactRow
        from pipes.domain.helpers import entity_update

        rows = [
            ImpactRow(
                entity_id=1, entity_name=level, kind='model', direction='downstream',
                field=None, current_value=None, impact=level, message=level,
            )
            for level in ('info', 'warning', 'conflict')
        ]
        plan = ImpactPlan(entity=self.model, change_summary=CHANGE, impacts=rows, can_apply=False)
        with mock.patch.object(entity_update, 'ImpactAnalyzer') as analyzer:
            analyzer.return_value.analyze.return_value = plan
            response = self.review(description='New words')
        for colour in ('#626D72', '#F5A623', '#DC3545'):
            self.assertContains(response, f'background-color:{colour}')

    def test_the_unconfirmed_re_render_asks_for_the_tick_in_plain_words(self):
        make_model_run(self.model)
        response = self.apply(dict(self.meta, description='Changed'), stage='complete', reviewed=True)
        self.assertContains(response, 'Tick “I have reviewed these impacts” to apply.')
        self.assertNotContains(response, 'could not be accepted')
        self.assertEqual(stored_metadata(self.model), self.meta)

    def test_the_unconfirmed_re_render_keeps_the_hidden_inputs_for_the_next_apply(self):
        make_model_run(self.model)
        proposed = dict(self.meta, description='Changed')
        response = self.apply(proposed, stage='complete')
        body = response.content.decode()
        self.assertEqual(len(re.findall(r'name="proposed_json"', body)), 2)
        self.assertEqual(
            len(re.findall(r'name="fingerprint" value="%s"' % form_fingerprint(self.fresh()), body)), 2,
        )
        self.assertIn(html_escape(json.dumps(proposed)), body)

    def test_a_real_error_keeps_the_could_not_be_accepted_heading(self):
        response = self.apply(dict(self.meta, name=''))
        self.assertContains(response, 'The changes could not be accepted:')

    def test_the_script_syncs_on_pageshow_too(self):
        body = self.review_with_warning().content.decode()
        self.assertIn("addEventListener('pageshow', sync)", body)

    def test_apply_without_the_tick_writes_nothing_and_re_renders_the_review(self):
        make_model_run(self.model)
        response = self.apply(dict(self.meta, description='Changed'), stage='complete', reviewed=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'review')
        self.assertTrue(response.context['needs_confirm'])
        self.assertEqual(response.context['errors'], ['Tick “I have reviewed these impacts” to apply.'])
        self.assertContains(response, 'I have reviewed these impacts')
        self.assertEqual(response.context['proposed_stage'], 'complete')
        self.assertEqual(stored_metadata(self.model), self.meta)
        self.assertIsNone(self.fresh().completed_at)

    def test_apply_with_the_tick_applies(self):
        make_model_run(self.model)
        data = {
            'action': 'apply',
            'fingerprint': form_fingerprint(self.fresh()),
            'proposed_json': json.dumps(dict(self.meta, description='Changed')),
            'proposed_stage': 'complete',
            'plan_hash': self.reviewed_hash(dict(self.meta, description='Changed'), 'complete'),
            'confirm_warnings': 'on',
        }
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(stored_metadata(self.model)['description'], 'Changed')
        self.assertIsNotNone(self.fresh().completed_at)

    def test_a_wrong_checkbox_value_does_not_confirm(self):
        make_model_run(self.model)
        data = {
            'action': 'apply',
            'fingerprint': form_fingerprint(self.fresh()),
            'proposed_json': json.dumps(self.meta),
            'proposed_stage': 'complete',
            'confirm_warnings': 'no',
        }
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.fresh().completed_at)

    def test_a_posted_tick_on_a_plan_without_warnings_is_harmless(self):
        data = {
            'action': 'apply',
            'fingerprint': form_fingerprint(self.fresh()),
            'proposed_json': json.dumps(dict(self.meta, description='Changed')),
            'confirm_warnings': 'on',
        }
        self.assertEqual(self.client.post(self.url, data).status_code, 302)

    def test_a_conflict_hides_nothing_and_the_tick_does_not_override_it(self):
        self.mark()
        make_model_run(self.model)
        data = {
            'action': 'apply',
            'fingerprint': form_fingerprint(self.fresh()),
            'proposed_json': json.dumps(dict(self.meta, scheduled_end='2026-11-01')),
            'proposed_stage': 'open',
            'confirm_warnings': 'on',
        }
        response = self.client.post(self.url, data)
        self.assertEqual(response.context['mode'], 'review')
        self.assertFalse(response.context['can_apply'])
        self.assertEqual(stored_metadata(self.model), self.meta)

    def test_the_embed_review_carries_the_checkbox_and_refuses_an_unticked_apply(self):
        make_model_run(self.model)
        embed = self.client.post(self.url, dict(self.review_data(mark=True), embed='1'))
        self.assertContains(embed, self.CHECKBOX, count=1)
        self.assertEqual(embed.context['mode'], 'review')
        data = {
            'action': 'apply',
            'embed': '1',
            'fingerprint': form_fingerprint(self.fresh()),
            'proposed_json': json.dumps(self.meta),
            'proposed_stage': 'complete',
            'plan_hash': embed.context['plan_hash'],
        }
        refused = self.client.post(self.url, data)
        self.assertEqual(refused.context['mode'], 'review')
        self.assertTrue(refused.context['embed'])
        self.assertIsNone(self.fresh().completed_at)
        accepted = self.client.post(self.url, dict(data, confirm_warnings='on'))
        self.assertEqual(accepted.status_code, 200)
        self.assertContains(accepted, 'applied')
        self.assertIsNotNone(self.fresh().completed_at)


class PlanHashTest(StageFormBase):
    """The confirm tick belongs to the plan that was reviewed: a changed plan is shown again (ADR 0038 §6)."""

    CHANGED = 'The impacts changed since you reviewed them. Review them again.'

    def reviewed(self):
        """The review of marking Complete over one In Progress model run, as the user saw it."""
        make_model_run(self.model)
        return self.review(mark=True)

    def apply_with(self, review, **extra):
        data = {
            'action': 'apply',
            'fingerprint': form_fingerprint(self.fresh()),
            'proposed_json': review.context['proposed_json'],
            'proposed_stage': review.context['proposed_stage'],
        }
        data.update(extra)
        return self.client.post(self.url, data)

    def test_the_review_carries_the_hash_in_both_forms(self):
        review = self.reviewed()
        self.assertTrue(review.context['plan_hash'])
        self.assertContains(review, 'name="plan_hash" value="%s"' % review.context['plan_hash'], count=2)

    def test_the_embed_review_carries_the_hash_too(self):
        make_model_run(self.model)
        embed = self.client.post(self.url, dict(self.review_data(mark=True), embed='1'))
        self.assertContains(embed, 'name="plan_hash" value="%s"' % embed.context['plan_hash'], count=2)

    def test_a_matching_hash_with_the_tick_applies(self):
        review = self.reviewed()
        response = self.apply_with(review, confirm_warnings='on', plan_hash=review.context['plan_hash'])
        self.assertEqual(response.status_code, 302)
        self.assertIsNotNone(self.fresh().completed_at)

    def test_a_matching_hash_without_the_tick_is_still_unconfirmed_and_keeps_the_hash(self):
        review = self.reviewed()
        response = self.apply_with(review, plan_hash=review.context['plan_hash'])
        self.assertEqual(response.context['mode'], 'review')
        self.assertTrue(response.context['confirm_missing'])
        self.assertContains(response, 'name="plan_hash" value="%s"' % review.context['plan_hash'], count=2)
        self.assertIsNone(self.fresh().completed_at)

    def test_a_plan_that_changed_since_the_review_is_shown_again_and_nothing_is_written(self):
        review = self.reviewed()
        make_model_run(self.model)  # started after the review
        response = self.apply_with(review, confirm_warnings='on', plan_hash=review.context['plan_hash'])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'review')
        self.assertContains(response, self.CHANGED)
        self.assertNotEqual(response.context['plan_hash'], review.context['plan_hash'])
        self.assertContains(response, 'name="plan_hash" value="%s"' % response.context['plan_hash'], count=2)
        self.assertIsNone(self.fresh().completed_at)
        self.assertEqual(stored_metadata(self.model), self.meta)

    def test_the_changed_review_can_then_be_confirmed(self):
        review = self.reviewed()
        make_model_run(self.model)
        again = self.apply_with(review, confirm_warnings='on', plan_hash=review.context['plan_hash'])
        done = self.apply_with(again, confirm_warnings='on', plan_hash=again.context['plan_hash'])
        self.assertEqual(done.status_code, 302)
        self.assertIsNotNone(self.fresh().completed_at)

    def test_a_missing_hash_with_warnings_is_shown_again(self):
        review = self.reviewed()
        response = self.apply_with(review, confirm_warnings='on')
        self.assertEqual(response.context['mode'], 'review')
        self.assertContains(response, self.CHANGED)
        self.assertIsNone(self.fresh().completed_at)

    def test_an_info_only_plan_applies_without_the_hash(self):
        response = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': form_fingerprint(self.fresh()),
            'proposed_json': json.dumps(dict(self.meta, description='Changed')),
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(stored_metadata(self.model)['description'], 'Changed')

    def test_the_embed_apply_refuses_a_changed_plan_and_stays_in_embed(self):
        make_model_run(self.model)
        review = self.client.post(self.url, dict(self.review_data(mark=True), embed='1'))
        make_model_run(self.model)
        response = self.apply_with(
            review, embed='1', confirm_warnings='on', plan_hash=review.context['plan_hash'],
        )
        self.assertTrue(response.context['embed'])
        self.assertContains(response, self.CHANGED)
        self.assertIsNone(self.fresh().completed_at)


class PlanHashMixedRowsTest(StageFormBase):
    """A plan whose rows for one entity have a field and none (date rule + stage rule) still reviews and applies."""

    def setUp(self):
        super().setUp()
        self.project_url = reverse('project_update', args=[self.project.pk])
        make_model_run(self.model)  # the model, its run and the project are In Progress
        self.project_meta = stored_metadata(self.project)

    def review_project(self, **overrides):
        from pipes.project.tests.test_project_update_view import ProjectSchema

        data = post_from_fields(build_entity_form_fields(self.project_meta, ProjectSchema))
        data['fingerprint'] = form_fingerprint(Entity.objects.get(pk=self.project.pk))
        data['action'] = 'review'
        data['mark_complete'] = 'on'
        data['scheduled_end'] = '2026-06-01'  # before the run and the model end
        data.update(overrides)
        return self.client.post(self.project_url, data)

    def apply_project(self, review, **extra):
        data = {
            'action': 'apply',
            'fingerprint': form_fingerprint(Entity.objects.get(pk=self.project.pk)),
            'proposed_json': review.context['proposed_json'],
            'proposed_stage': review.context['proposed_stage'],
        }
        data.update(extra)
        return self.client.post(self.project_url, data)

    def test_the_review_shows_both_kinds_of_row_for_the_same_entity(self):
        review = self.review_project()
        self.assertEqual(review.status_code, 200)
        impacts = review.context['plan']['impacts']
        by_entity = {}
        for row in impacts:
            by_entity.setdefault(row['entity_id'], set()).add(row['field'])
        self.assertTrue(any({None, 'scheduled_end'} <= fields for fields in by_entity.values()), by_entity)
        self.assertTrue(review.context['plan_hash'])

    def test_the_posted_hash_applies_after_the_tick_and_a_changed_plan_is_shown_again(self):
        review = self.review_project()
        again = self.apply_project(review, confirm_warnings='on', plan_hash=review.context['plan_hash'])
        self.assertEqual(again.status_code, 302)
        self.assertIsNotNone(Entity.objects.get(pk=self.project.pk).completed_at)

    def test_a_changed_plan_re_renders_instead_of_failing(self):
        review = self.review_project()
        make_model_run(self.model)
        response = self.apply_project(review, confirm_warnings='on', plan_hash=review.context['plan_hash'])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The impacts changed since you reviewed them.')
        self.assertIsNone(Entity.objects.get(pk=self.project.pk).completed_at)


class StaleStageTest(StageFormBase):
    def test_another_user_marking_makes_the_page_stale(self):
        data = self.review_data(mark=True)
        set_complete(self.fresh(), self.editor)
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        self.assertIn(
            'This model changed since you opened it. Reload and try again.',
            message_texts(response),
        )

    def test_stale_apply_after_another_user_marked(self):
        stale = form_fingerprint(self.fresh())
        set_complete(self.fresh(), self.editor)
        response = self.apply(self.meta, stage='complete', fingerprint=stale)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.url)

    def test_another_user_reopening_makes_the_page_stale(self):
        self.mark()
        stale = form_fingerprint(self.fresh())
        reopen(self.fresh())
        response = self.apply(self.meta, stage='open', fingerprint=stale)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.url)

    def test_the_page_carries_the_mark_aware_fingerprint(self):
        self.mark()
        response = self.client.get(self.url)
        self.assertEqual(response.context['fingerprint'], form_fingerprint(self.fresh()))


class StagePermissionTest(StageFormBase):
    def test_viewer_and_contributor_cannot_mark(self):
        for name, level in (('Viewer', 1), ('Contributor', 2)):
            user = User.objects.create_user(username=name.lower(), password='pass')
            bind(user, self.project, name, level)
            self.client.force_login(user)
            self.assertEqual(self.client.post(self.url, self.review_data(mark=True)).status_code, 403)
            self.assertEqual(self.apply(self.meta, stage='complete').status_code, 403)
        self.assertIsNone(self.fresh().completed_at)


class SparseStoredValuesTest(StageFormBase):
    """A description-only edit of a Complete model never trips the lock on a key the form
    could re-serialise differently (empty lists and dicts, None, absent optional keys)."""

    OPTIONAL = (
        'display_name', 'assumptions', 'requirements', 'expected_scenarios',
        'scenario_mappings', 'other',
    )

    def check(self, stored):
        EntityVersion.objects.filter(entity=self.model).update(metadata=stored)
        set_complete(self.fresh(), self.editor)
        data = self.review_data(mark=True, meta=stored, description='Edited while complete')
        review = self.client.post(self.url, data)
        self.assertEqual(review.context['mode'], 'review')
        self.assertTrue(review.context['can_apply'], review.context['plan']['impacts'])
        self.assertEqual(
            [c['field'] for c in review.context['plan']['change_summary']], ['description'],
        )
        done = self.apply(json.loads(review.context['proposed_json']), stage='complete')
        self.assertEqual(done.status_code, 302)
        self.assertEqual(stored_metadata(self.model)['description'], 'Edited while complete')

    def test_absent_optional_keys(self):
        self.check({k: v for k, v in self.meta.items() if k not in self.OPTIONAL})

    def test_empty_optional_values(self):
        self.check(dict(
            self.meta, display_name=None, assumptions=[], requirements={},
            expected_scenarios=[], scenario_mappings=[], other={},
        ))

    def test_mixed_none_empty_and_absent(self):
        stored = {k: v for k, v in self.meta.items() if k not in ('other', 'requirements')}
        stored.update(display_name=None, assumptions=[])
        self.check(stored)


class OtherProjectEditorTest(StageFormBase):
    """An Editor bound to a different project cannot mark or reopen this project's entity."""

    def setUp(self):
        super().setUp()
        self.other_project = make_entity(meta=valid_project_meta(name='Other'))
        self.stranger = User.objects.create_user(username='stranger', password='pass')
        bind(self.stranger, self.other_project, 'Editor', 3)
        self.client.force_login(self.stranger)

    def test_edit_page_review_and_apply_are_refused(self):
        self.assertIn(self.client.get(self.url).status_code, (403, 404))
        self.assertIn(
            self.client.post(self.url, self.review_data(mark=True)).status_code, (403, 404),
        )
        self.assertIn(self.apply(self.meta, stage='complete').status_code, (403, 404))
        self.assertIsNone(self.fresh().completed_at)

    def test_reopen_is_refused(self):
        self.mark()
        self.assertIn(self.apply(self.meta, stage='open').status_code, (403, 404))
        self.assertIsNotNone(self.fresh().completed_at)


class TaskStageTest(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(meta=valid_project_meta())
        run = make_run(self.project)
        model = make_model(run)
        self.task = make_task(make_dataset(make_model_run(model)))
        self.meta = valid_task_meta()
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_task_update', args=[self.project.pk, self.task.pk])
        self.client.force_login(self.editor)

    def fresh(self):
        return Entity.objects.get(pk=self.task.pk)

    def review_data(self, meta=None, **overrides):
        meta = self.meta if meta is None else meta
        data = post_from_fields(build_entity_form_fields(meta, TaskSchema))
        data.update(fingerprint=form_fingerprint(self.fresh()), action='review')
        data.update(overrides)
        return data

    def test_posted_mark_complete_is_ignored_on_review(self):
        response = self.client.post(self.url, self.review_data(mark_complete='on'))
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn(NO_CHANGES, message_texts(response))

    def test_posted_stage_is_ignored_on_apply(self):
        response = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': form_fingerprint(self.fresh()),
            'proposed_json': json.dumps(dict(self.meta, notes='n2')),
            'proposed_stage': 'complete',
        })
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(self.fresh().completed_at)
        self.assertEqual(entity_stage(self.fresh()), 'planning')
        self.assertEqual(stored_metadata(self.task)['notes'], 'n2')

    def test_review_page_has_no_stage_input(self):
        response = self.client.post(
            self.url, self.review_data(notes='changed', mark_complete='on'),
        )
        self.assertEqual(response.context['mode'], 'review')
        self.assertNotContains(response, 'proposed_stage')

    def test_a_success_task_is_locked_but_status_can_reopen_it(self):
        meta = dict(self.meta, status='SUCCESS')
        EntityVersion.objects.filter(entity=self.task).update(metadata=meta)
        editable = self.client.post(self.url, self.review_data(meta, notes='changed'))
        self.assertTrue(editable.context['can_apply'])  # notes stays editable when Complete
        also_editable = self.client.post(
            self.url, self.review_data(meta, status='PENDING', description='other'),
        )
        self.assertTrue(also_editable.context['can_apply'])  # description is editable too
        refused = self.client.post(
            self.url, self.review_data(meta, status='PENDING', scheduled_end='2030-01-01'),
        )
        self.assertFalse(refused.context['can_apply'])
        reopen_only = self.client.post(self.url, self.review_data(meta, status='PENDING'))
        self.assertTrue(reopen_only.context['can_apply'])
        # Leaving SUCCESS is a warning the user confirms.
        self.assertTrue(reopen_only.context['needs_confirm'])


class EmbedStageTest(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(meta=valid_project_meta())
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_update', args=[self.project.pk])
        self.client.force_login(self.editor)
        self.meta = valid_project_meta()

    def fresh(self):
        return Entity.objects.get(pk=self.project.pk)

    def test_embed_edit_page_has_the_checkbox(self):
        response = self.client.get(self.url + '?embed=1')
        self.assertContains(response, 'name="mark_complete"')

    def test_embed_review_and_apply_carry_the_stage(self):
        data = post_from_fields(build_entity_form_fields(self.meta, ProjectSchema))
        data.update(
            fingerprint=form_fingerprint(self.fresh()), action='review', embed='1',
            mark_complete='on',
        )
        review = self.client.post(self.url, data)
        self.assertEqual(review.context['mode'], 'review')
        self.assertContains(review, 'name="proposed_stage" value="complete"', count=2)
        done = self.client.post(self.url, {
            'action': 'apply', 'embed': '1',
            'fingerprint': form_fingerprint(self.fresh()),
            'proposed_json': review.context['proposed_json'],
            'proposed_stage': review.context['proposed_stage'],
        })
        self.assertEqual(done.status_code, 200)
        self.assertTemplateUsed(done, 'entity-update-done.html')
        self.assertIsNotNone(self.fresh().completed_at)

    def test_embed_error_re_render_carries_the_stage_fields(self):
        data = post_from_fields(build_entity_form_fields(self.meta, ProjectSchema))
        data.update(
            fingerprint=form_fingerprint(self.fresh()), action='review', embed='1',
            mark_complete='on', name='',
        )
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['embed'])
        self.assertTemplateUsed(response, 'entity-update-embed.html')
        self.assertTrue(response.context['errors'])
        self.assertTrue(response.context['mark_complete'])
        self.assertRegex(response.content.decode(), r'name="mark_complete"[^>]*checked')
        self.assertEqual(response['X-Frame-Options'], 'SAMEORIGIN')

    def test_embed_conflict_re_render_carries_the_proposed_stage(self):
        set_complete(self.fresh(), self.editor)
        response = self.client.post(self.url, {
            'action': 'apply', 'embed': '1',
            'fingerprint': form_fingerprint(self.fresh()),
            'proposed_json': json.dumps(dict(self.meta, scenarios=[{'name': 'Locked change', 'description': ''}])),
            'proposed_stage': 'open',
        })
        self.assertEqual(response.context['mode'], 'review')
        self.assertTemplateUsed(response, 'entity-update-embed.html')
        self.assertContains(response, 'name="proposed_stage" value="open"', count=2)


class SeverityDisplayTest(StageFormBase):
    """The review step's impact table: order, badges, legend, confirm checkbox and modal wording (ADR 0038 §6)."""

    CHECKBOX = 'name="confirm_warnings"'

    def row(self, level, name=None):
        from pipes.domain.impact import ImpactRow

        return ImpactRow(
            entity_id=self.model.pk, entity_name=name or f'{level} entity', kind='model',
            direction='downstream', field='f', current_value='v', impact=level,
            message=f'{level} message',
        )

    def review_plan(self, levels, can_apply=None):
        from unittest import mock

        from pipes.domain.helpers import entity_update
        from pipes.domain.impact import ImpactPlan

        impacts = [self.row(level, f'{level} {i}') for i, level in enumerate(levels)]
        plan = ImpactPlan(
            entity=self.model, change_summary=CHANGE, impacts=impacts,
            can_apply=('conflict' not in levels) if can_apply is None else can_apply,
        )
        with mock.patch.object(entity_update, 'ImpactAnalyzer') as analyzer:
            analyzer.return_value.analyze.return_value = plan
            return self.review(description='New words')

    def names_in_order(self, response):
        body = response.content.decode()
        return re.findall(r'<td class="fw-medium">((?:conflict|warning|info) \d+)</td>', body)

    def test_rows_are_ordered_conflict_warning_info_and_stable_within_a_severity(self):
        response = self.review_plan(['info', 'warning', 'info', 'conflict', 'warning', 'conflict'])
        self.assertEqual(
            self.names_in_order(response),
            ['conflict 3', 'conflict 5', 'warning 1', 'warning 4', 'info 0', 'info 2'],
        )
        severities = [row['impact'] for row in response.context['plan']['impacts']]
        self.assertEqual(severities, ['conflict', 'conflict', 'warning', 'warning', 'info', 'info'])

    def test_each_severity_is_a_coloured_badge_with_its_word(self):
        response = self.review_plan(['info', 'warning', 'conflict'])
        body = response.content.decode()
        for level, colour in (('info', '#626D72'), ('warning', '#F5A623'), ('conflict', '#DC3545')):
            self.assertRegex(
                body, r'<span class="badge"[^>]*background-color:%s;[^>]*>%s</span>' % (colour, level),
            )

    def test_the_colours_have_one_home(self):
        from pipes.project.templatetags.impact_tags import SEVERITY_COLOURS

        self.assertEqual(
            SEVERITY_COLOURS, {'info': '#626D72', 'warning': '#F5A623', 'conflict': '#DC3545'},
        )
        template = (
            __import__('pathlib').Path(__file__).resolve().parents[1]
            / 'templates/partials/entity-update-body.html'
        ).read_text()
        for colour in SEVERITY_COLOURS.values():
            self.assertNotIn(colour, template)

    def test_the_legend_explains_the_three_words(self):
        response = self.review_plan(['info'])
        self.assertContains(
            response, 'info: no step needed · warning: confirm to apply · conflict: cannot apply',
        )

    def test_a_warning_and_a_conflict_show_no_checkbox_and_explain_how_to_proceed(self):
        response = self.review_plan(['warning', 'conflict'])
        self.assertTrue(response.context['needs_confirm'])
        self.assertFalse(response.context['can_apply'])
        body = response.content.decode()
        self.assertNotIn(self.CHECKBOX, body)
        self.assertNotRegex(body, r'<script>\s*\(function \(\) \{\s*var box')
        self.assertContains(response, 'These changes have conflicts and cannot be applied.')
        self.assertRegex(
            body, r'name="action" value="apply"[^>]*disabled',
        )
        self.assertNotRegex(body, r'<button[^>]*data-requires-confirm')

    def test_a_conflict_alone_also_says_to_resolve_it(self):
        response = self.review_plan(['conflict'])
        self.assertContains(response, 'These changes have conflicts and cannot be applied.')
        self.assertNotContains(response, self.CHECKBOX)

    def test_a_warning_alone_shows_the_checkbox(self):
        response = self.review_plan(['warning', 'info'])
        self.assertContains(response, self.CHECKBOX, count=1)
        self.assertNotContains(response, 'These changes have conflicts and cannot be applied.')

    def test_the_modal_counts_only_warnings_and_conflicts_as_flagged(self):
        flagged = self.review_plan(['info', 'info', 'warning'])
        self.assertContains(flagged, '1 impact is flagged above as a warning or conflict.')
        two = self.review_plan(['conflict', 'warning', 'info'])
        self.assertContains(two, '2 impacts are flagged above as a warning or conflict.')

    def test_the_modal_says_nothing_is_flagged_when_only_info_rows_exist(self):
        response = self.review_plan(['info', 'info'])
        self.assertContains(response, 'None of the impacts above is a warning or conflict.')
        self.assertNotContains(response, 'flagged above')

    def test_the_modal_is_silent_without_impacts(self):
        response = self.review_plan([])
        self.assertNotContains(response, 'flagged above')
        self.assertNotContains(response, 'None of the impacts above')
