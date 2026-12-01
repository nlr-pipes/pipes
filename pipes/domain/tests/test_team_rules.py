from django.test import TestCase

from pipes.domain.helpers.team_rules import (
    normalise_team_metadata,
    team_has_members,
    team_name_errors,
)
from pipes.domain.models import Entity, EntityRelationship, EntityVersion


def make_project(name='P'):
    project = Entity.objects.create(family='default', kind='project', name=name)
    EntityVersion.objects.create(
        entity=project, version=1, metadata={'name': name}, is_current=True
    )
    return project


def make_team(project, name, meta_name=None):
    team = Entity.objects.create(family='default', kind='team', name=name)
    EntityVersion.objects.create(
        entity=team,
        version=1,
        metadata={'name': name if meta_name is None else meta_name},
        is_current=True,
    )
    EntityRelationship.objects.create(source=project, target=team, label='_contains')
    return team


def duplicate_error(name):
    return f"A team named '{name}' already exists in this project."


class NormaliseTeamMetadataTest(TestCase):
    def test_name_is_trimmed_on_a_copy(self):
        original = {'name': '  Alpha  ', 'description': ' keep '}
        result = normalise_team_metadata(original)
        self.assertEqual(result, {'name': 'Alpha', 'description': ' keep '})
        self.assertEqual(original['name'], '  Alpha  ')

    def test_non_string_name_is_left_alone(self):
        self.assertEqual(normalise_team_metadata({'name': 5}), {'name': 5})
        self.assertEqual(normalise_team_metadata({}), {})


class TeamNameErrorsTest(TestCase):
    def setUp(self):
        self.project = make_project()
        self.alpha = make_team(self.project, 'Alpha')
        self.beta = make_team(self.project, 'Beta')

    def test_blank_name_is_one_error(self):
        for name in ('', '   ', None):
            errors = team_name_errors([self.project], None, {'name': name})
            self.assertEqual(len(errors), 1, name)
        self.assertEqual(len(team_name_errors([self.project], None, {})), 1)

    def test_unique_name_passes(self):
        self.assertEqual(team_name_errors([self.project], None, {'name': 'Gamma'}), [])

    def test_duplicate_on_create_is_case_insensitive_and_trimmed(self):
        for name in ('Alpha', 'alpha', '  ALPHA  '):
            self.assertEqual(
                team_name_errors([self.project], None, {'name': name}),
                [duplicate_error(name.strip())],
                name,
            )

    def test_rename_to_another_teams_name_errors(self):
        self.assertEqual(
            team_name_errors([self.project], self.alpha, {'name': 'beta'}),
            [duplicate_error('beta')],
        )

    def test_rename_changing_only_case_of_own_name_passes(self):
        self.assertEqual(team_name_errors([self.project], self.alpha, {'name': 'ALPHA'}), [])

    def test_unchanged_name_passes_even_with_an_existing_duplicate(self):
        make_team(self.project, 'alpha')  # a case-variant duplicate already exists
        self.assertEqual(team_name_errors([self.project], self.alpha, {'name': 'Alpha'}), [])
        self.assertEqual(team_name_errors([self.project], self.alpha, {'name': ' alpha '}), [])

    def test_team_in_a_different_project_does_not_collide(self):
        other = make_project('Other')
        make_team(other, 'Gamma')
        self.assertEqual(team_name_errors([self.project], None, {'name': 'Gamma'}), [])

    def test_falls_back_to_entity_name_without_current_metadata_name(self):
        legacy = Entity.objects.create(family='default', kind='team', name='Legacy')
        EntityVersion.objects.create(entity=legacy, version=1, metadata={}, is_current=True)
        EntityRelationship.objects.create(source=self.project, target=legacy, label='_contains')
        self.assertEqual(
            team_name_errors([self.project], None, {'name': 'legacy'}),
            [duplicate_error('legacy')],
        )


class TeamHasMembersTest(TestCase):
    def test_has_members(self):
        self.assertFalse(team_has_members({'members': []}))
        self.assertFalse(team_has_members({}))
        self.assertFalse(team_has_members({'members': None}))
        self.assertTrue(team_has_members({'members': [{'email': 'a@x.com'}]}))
