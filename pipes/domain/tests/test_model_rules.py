import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from pipes.domain.helpers import entity_update
from pipes.domain.helpers.entity_update import POST_APPLY_HOOKS, apply_update
from pipes.domain.helpers.model_rules import sync_model_team_link
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.tests.test_entity_update import (
    make_entity,
    make_project,
    make_run,
    stored_metadata,
    valid_project_meta,
)

User = get_user_model()


def valid_model_meta(**over):
    meta = {
        'name': 'Reeds',
        'type': 'Capacity Expansion',
        'description': 'A model',
        'modeling_team': 'Alpha',
        'scheduled_start': '2026-03-01',
        'scheduled_end': '2026-10-01',
    }
    meta.update(over)
    return meta


def make_team_in(project, name):
    team = make_entity(kind='team', meta={'name': name, 'description': 'd', 'members': []})
    EntityRelationship.objects.create(source=project, target=team, label='_contains')
    return team


def make_model_in(run, meta=None, family='default'):
    model = make_entity(
        family=family, kind='model', meta=valid_model_meta() if meta is None else meta
    )
    EntityRelationship.objects.create(source=run, target=model, label='requires')
    return model


def affiliated_teams(model):
    return set(
        EntityRelationship.objects.filter(target=model, label='affiliated')
        .values_list('source_id', flat=True)
    )


class ModelTeamLinkTestBase(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.user = User.objects.create_user(username='ed', password='pass')
        self.project = make_project()
        self.run = make_run()
        EntityRelationship.objects.create(source=self.project, target=self.run, label='runs')
        self.alpha = make_team_in(self.project, 'Alpha')
        self.beta = make_team_in(self.project, 'Beta')
        self.model = make_model_in(self.run)
        EntityRelationship.objects.create(
            source=self.alpha, target=self.model, label='affiliated', created_by=self.user
        )

    def edit(self, **over):
        return apply_update(self.model, valid_model_meta(**over), self.user)


class HookRegistrationTest(TestCase):
    def test_model_registers_the_team_link_hook(self):
        self.assertIs(POST_APPLY_HOOKS['model'], sync_model_team_link)


class SyncModelTeamLinkTest(ModelTeamLinkTestBase):
    def test_changing_the_team_moves_the_affiliated_edge(self):
        result = self.edit(modeling_team='Beta')
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(affiliated_teams(self.model), {self.beta.pk})
        edge = EntityRelationship.objects.get(target=self.model, label='affiliated')
        self.assertEqual(edge.source, self.beta)
        self.assertEqual(edge.created_by, self.user)

    def test_naming_no_team_removes_the_edge_and_keeps_the_text(self):
        result = self.edit(modeling_team='Nobody')
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(affiliated_teams(self.model), set())
        self.assertEqual(stored_metadata(self.model)['modeling_team'], 'Nobody')

    def test_unchanged_name_leaves_the_edge_alone(self):
        edge = EntityRelationship.objects.get(target=self.model, label='affiliated')
        result = self.edit(description='Edited')
        self.assertTrue(result.ok, result.errors)
        self.assertTrue(EntityRelationship.objects.filter(pk=edge.pk).exists())
        self.assertEqual(affiliated_teams(self.model), {self.alpha.pk})

    def test_unchanged_name_does_not_create_a_missing_link(self):
        EntityRelationship.objects.filter(target=self.model, label='affiliated').delete()
        result = self.edit(description='Edited')
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(affiliated_teams(self.model), set())

    def test_whitespace_only_change_is_a_no_op(self):
        edge = EntityRelationship.objects.get(target=self.model, label='affiliated')
        result = self.edit(modeling_team='  Alpha  ')
        self.assertTrue(result.ok, result.errors)
        self.assertTrue(EntityRelationship.objects.filter(pk=edge.pk).exists())
        self.assertEqual(affiliated_teams(self.model), {self.alpha.pk})

    def test_surrounding_whitespace_on_a_changed_name_still_matches(self):
        result = self.edit(modeling_team='  Beta ')
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(affiliated_teams(self.model), {self.beta.pk})

    def test_a_case_different_name_does_not_link(self):
        result = self.edit(modeling_team='beta')
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(affiliated_teams(self.model), set())

    def test_team_matched_by_its_metadata_name_not_a_stale_entity_name(self):
        Entity.objects.filter(pk=self.beta.pk).update(name='Stale')
        result = self.edit(modeling_team='Beta')
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(affiliated_teams(self.model), {self.beta.pk})

    def test_team_of_another_project_is_not_linked(self):
        other = make_entity(meta=valid_project_meta(name='Other'))
        gamma = make_team_in(other, 'Gamma')
        result = self.edit(modeling_team='Gamma')
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(affiliated_teams(self.model), set())
        self.assertNotIn(gamma.pk, affiliated_teams(self.model))

    def test_model_required_by_two_projects_links_a_team_from_either(self):
        other = make_entity(meta=valid_project_meta(name='Other'))
        other_run = make_run()
        EntityRelationship.objects.create(source=other, target=other_run, label='runs')
        EntityRelationship.objects.create(source=other_run, target=self.model, label='requires')
        gamma = make_team_in(other, 'Gamma')
        result = self.edit(modeling_team='Gamma')
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(affiliated_teams(self.model), {gamma.pk})

    def test_only_the_affiliated_edge_into_this_model_changes(self):
        sibling = make_model_in(self.run, valid_model_meta(name='Other model'))
        EntityRelationship.objects.create(source=self.alpha, target=sibling, label='affiliated')
        contains = EntityRelationship.objects.get(source=self.project, target=self.alpha)
        result = self.edit(modeling_team='Beta')
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(affiliated_teams(sibling), {self.alpha.pk})
        self.assertTrue(EntityRelationship.objects.filter(pk=contains.pk).exists())
        self.assertTrue(
            EntityRelationship.objects.filter(source=self.run, target=self.model, label='requires')
            .exists()
        )

    def test_anonymous_user_creates_the_edge_without_a_creator(self):
        result = apply_update(
            self.model, valid_model_meta(modeling_team='Beta'), AnonymousUser()
        )
        self.assertTrue(result.ok, result.errors)
        edge = EntityRelationship.objects.get(target=self.model, label='affiliated')
        self.assertEqual(edge.source, self.beta)
        self.assertIsNone(edge.created_by)

    def test_no_user_creates_the_edge_without_a_creator(self):
        result = apply_update(self.model, valid_model_meta(modeling_team='Beta'))
        self.assertTrue(result.ok, result.errors)
        self.assertIsNone(
            EntityRelationship.objects.get(target=self.model, label='affiliated').created_by
        )

    def test_hook_directly_with_equal_names_does_nothing(self):
        edge = EntityRelationship.objects.get(target=self.model, label='affiliated')
        sync_model_team_link(
            self.model, valid_model_meta(), valid_model_meta(modeling_team=' Alpha'), self.user
        )
        self.assertTrue(EntityRelationship.objects.filter(pk=edge.pk).exists())

    def test_non_string_team_values_are_treated_as_blank(self):
        sync_model_team_link(
            self.model, {'modeling_team': None}, {'modeling_team': 'Beta'}, self.user
        )
        self.assertEqual(affiliated_teams(self.model), {self.beta.pk})


class ModelHookRollbackTest(ModelTeamLinkTestBase):
    def test_a_refused_apply_runs_no_hook(self):
        hook = mock.Mock()
        with mock.patch.dict(POST_APPLY_HOOKS, {'model': hook}):
            invalid = apply_update(self.model, {'name': ''}, self.user)
        self.assertEqual(invalid.reason, 'invalid')
        hook.assert_not_called()
        self.assertEqual(affiliated_teams(self.model), {self.alpha.pk})

    def test_a_failing_hook_rolls_back_metadata_name_and_relationships(self):
        original = stored_metadata(self.model)

        def fail_after_writing(entity, old, new, user):
            sync_model_team_link(entity, old, new, user)
            raise RuntimeError('boom')

        with mock.patch.dict(POST_APPLY_HOOKS, {'model': fail_after_writing}):
            with self.assertRaises(RuntimeError):
                apply_update(
                    self.model, valid_model_meta(name='Renamed', modeling_team='Beta'), self.user
                )
        self.assertEqual(stored_metadata(self.model), original)
        self.assertEqual(Entity.objects.get(pk=self.model.pk).name, 'Reeds')
        self.assertEqual(affiliated_teams(self.model), {self.alpha.pk})
        self.assertIsNone(EntityVersion.objects.get(entity=self.model).updated_by)


class ModelTeamLinkThroughImpactApplyAPITest(ModelTeamLinkTestBase):
    """The pipeline drawer applies through ImpactApplyAPI, which runs the same post-apply hook."""

    def test_changing_modeling_team_moves_the_affiliated_edge(self):
        from pipes.project.tests.test_project_update_view import bind

        bind(self.user, self.project, 'Editor', 3)
        self.client.force_login(self.user)
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[self.model.pk]),
            data=json.dumps({'metadata': valid_model_meta(modeling_team='Beta')}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(stored_metadata(self.model)['modeling_team'], 'Beta')
        self.assertEqual(affiliated_teams(self.model), {self.beta.pk})
        edge = EntityRelationship.objects.get(target=self.model, label='affiliated')
        self.assertEqual(edge.created_by, self.user)
