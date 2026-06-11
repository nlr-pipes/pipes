from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.db.models import QuerySet
from django.test import TestCase

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity, EntityRelationship
from pipes.domain.utils import ancestors_with_bindings, downstream, reachability_check, upstream


def make_entity(family='default', kind='project', name='E'):
    return Entity.objects.create(family=family, kind=kind, name=name)


def make_rel(source, target, label=''):
    return EntityRelationship.objects.create(source=source, target=target, label=label)


def make_user(username):
    return User.objects.create_user(
        username=username, password='pass', email=f'{username}@example.com'
    )


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class DownstreamQueryTest(TestCase):
    def setUp(self):
        self.project = make_entity(kind='project', name='Project')
        self.phase = make_entity(kind='project_run', name='Phase')
        self.model = make_entity(kind='model', name='Model')
        make_rel(self.project, self.phase)
        make_rel(self.phase, self.model)

    def test_downstream_direct_child(self):
        result = downstream(self.project)
        self.assertIn(self.phase, result)

    def test_downstream_transitive(self):
        result = downstream(self.project)
        self.assertIn(self.model, result)

    def test_downstream_does_not_include_self(self):
        result = downstream(self.project)
        self.assertNotIn(self.project, result)

    def test_downstream_leaf_is_empty(self):
        result = downstream(self.model)
        self.assertEqual(result.count(), 0)

    def test_downstream_returns_queryset(self):
        result = downstream(self.project)
        self.assertIsInstance(result, QuerySet)

    def test_downstream_diamond_no_duplicates(self):
        a = make_entity(name='DiamondA')
        b = make_entity(name='DiamondB')
        c = make_entity(name='DiamondC')
        d = make_entity(name='DiamondD')
        make_rel(a, b)
        make_rel(a, c)
        make_rel(b, d)
        make_rel(c, d)
        result = downstream(a)
        self.assertEqual(result.filter(pk=d.pk).count(), 1)
        self.assertEqual(result.count(), 3)


class UpstreamQueryTest(TestCase):
    def setUp(self):
        self.project = make_entity(kind='project', name='Project')
        self.phase = make_entity(kind='project_run', name='Phase')
        self.model = make_entity(kind='model', name='Model')
        make_rel(self.project, self.phase)
        make_rel(self.phase, self.model)

    def test_upstream_direct_parent(self):
        result = upstream(self.model)
        self.assertIn(self.phase, result)

    def test_upstream_transitive(self):
        result = upstream(self.model)
        self.assertIn(self.project, result)

    def test_upstream_does_not_include_self(self):
        result = upstream(self.model)
        self.assertNotIn(self.model, result)

    def test_upstream_root_is_empty(self):
        result = upstream(self.project)
        self.assertEqual(result.count(), 0)


class ReachabilityCheckTest(TestCase):
    def setUp(self):
        self.a = make_entity(name='A')
        self.b = make_entity(name='B')
        self.c = make_entity(name='C')
        make_rel(self.a, self.b)
        make_rel(self.b, self.c)

    def test_no_cycle_returns_false(self):
        d = make_entity(name='D')
        self.assertFalse(reachability_check(d, self.a))

    def test_direct_cycle_returns_true(self):
        self.assertTrue(reachability_check(self.a, self.c))

    def test_unrelated_entities_return_false(self):
        x = make_entity(name='X')
        y = make_entity(name='Y')
        self.assertFalse(reachability_check(x, y))

    def test_self_reference_returns_false(self):
        self.assertFalse(reachability_check(self.a, self.a))


class AncestorsWithBindingsTest(TestCase):
    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = make_user('bob')
        self.project = make_entity(kind='project', name='Project')
        self.phase = make_entity(kind='project_run', name='Phase')
        self.model = make_entity(kind='model', name='Model')
        make_rel(self.project, self.phase)
        make_rel(self.phase, self.model)
        self.entity_ct = ContentType.objects.get_for_model(Entity)

    def test_user_binding_on_ancestor_found(self):
        UserResourceBinding.objects.create(
            content_type=self.entity_ct,
            object_id=self.project.pk,
            user=self.user,
            role=self.viewer_role,
        )
        result = ancestors_with_bindings(self.model, self.user)
        self.assertIn(self.project, result)

    def test_group_binding_on_ancestor_found(self):
        group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=group, role=self.viewer_role)
        GroupResourceBinding.objects.create(
            content_type=self.entity_ct,
            object_id=self.project.pk,
            group=group,
        )
        result = ancestors_with_bindings(self.model, self.user)
        self.assertIn(self.project, result)

    def test_no_bindings_returns_empty(self):
        result = ancestors_with_bindings(self.model, self.user)
        self.assertEqual(result.count(), 0)

    def test_binding_on_unrelated_entity_not_returned(self):
        other = make_entity(kind='project', name='Other Project')
        UserResourceBinding.objects.create(
            content_type=self.entity_ct,
            object_id=other.pk,
            user=self.user,
            role=self.viewer_role,
        )
        result = ancestors_with_bindings(self.model, self.user)
        self.assertNotIn(other, result)

    def test_binding_on_self_is_returned(self):
        UserResourceBinding.objects.create(
            content_type=self.entity_ct,
            object_id=self.model.pk,
            user=self.user,
            role=self.viewer_role,
        )
        result = ancestors_with_bindings(self.model, self.user)
        self.assertIn(self.model, result)
