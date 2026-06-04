from django.db.models import QuerySet
from django.test import TestCase

from pipes.domain.models import Entity, EntityRelationship
from pipes.domain import utils as queries


def make_entity(family='default', kind='project', name='E'):
    return Entity.objects.create(family=family, kind=kind, name=name)


def make_rel(source, target, label=''):
    return EntityRelationship.objects.create(source=source, target=target, label=label)


class DownstreamQueryTest(TestCase):
    def setUp(self):
        # project → phase → model
        self.project = make_entity(kind='project', name='Project')
        self.phase = make_entity(kind='phase', name='Phase')
        self.model = make_entity(kind='model', name='Model')
        make_rel(self.project, self.phase)
        make_rel(self.phase, self.model)

    def test_downstream_direct_child(self):
        result = queries.downstream(self.project)
        self.assertIn(self.phase, result)

    def test_downstream_transitive(self):
        result = queries.downstream(self.project)
        self.assertIn(self.model, result)

    def test_downstream_does_not_include_self(self):
        result = queries.downstream(self.project)
        self.assertNotIn(self.project, result)

    def test_downstream_leaf_is_empty(self):
        result = queries.downstream(self.model)
        self.assertEqual(result.count(), 0)

    def test_downstream_returns_queryset(self):
        result = queries.downstream(self.project)
        self.assertIsInstance(result, QuerySet)

    def test_downstream_diamond_no_duplicates(self):
        # A→B, A→C, B→D, C→D — D is reachable via two paths, should appear once
        a = make_entity(name='DiamondA')
        b = make_entity(name='DiamondB')
        c = make_entity(name='DiamondC')
        d = make_entity(name='DiamondD')
        make_rel(a, b)
        make_rel(a, c)
        make_rel(b, d)
        make_rel(c, d)
        result = queries.downstream(a)
        self.assertEqual(result.filter(pk=d.pk).count(), 1)  # D appears once, not twice
        self.assertEqual(result.count(), 3)  # B, C, D


class UpstreamQueryTest(TestCase):
    def setUp(self):
        self.project = make_entity(kind='project', name='Project')
        self.phase = make_entity(kind='phase', name='Phase')
        self.model = make_entity(kind='model', name='Model')
        make_rel(self.project, self.phase)
        make_rel(self.phase, self.model)

    def test_upstream_direct_parent(self):
        result = queries.upstream(self.model)
        self.assertIn(self.phase, result)

    def test_upstream_transitive(self):
        result = queries.upstream(self.model)
        self.assertIn(self.project, result)

    def test_upstream_does_not_include_self(self):
        result = queries.upstream(self.model)
        self.assertNotIn(self.model, result)

    def test_upstream_root_is_empty(self):
        result = queries.upstream(self.project)
        self.assertEqual(result.count(), 0)


class ReachabilityCheckTest(TestCase):
    def setUp(self):
        self.a = make_entity(name='A')
        self.b = make_entity(name='B')
        self.c = make_entity(name='C')
        make_rel(self.a, self.b)
        make_rel(self.b, self.c)

    def test_no_cycle_returns_false(self):
        # Adding d→a would not create a cycle
        d = make_entity(name='D')
        self.assertFalse(queries.reachability_check(d, self.a))

    def test_direct_cycle_returns_true(self):
        # Adding c→a would create a cycle (a→b→c→a)
        self.assertTrue(queries.reachability_check(self.a, self.c))

    def test_unrelated_entities_return_false(self):
        x = make_entity(name='X')
        y = make_entity(name='Y')
        self.assertFalse(queries.reachability_check(x, y))

    def test_self_reference_returns_false(self):
        # reachability_check checks if target can reach source via existing paths
        # no existing path from a to a (self-loops are blocked by CheckConstraint)
        self.assertFalse(queries.reachability_check(self.a, self.a))


from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity
from pipes.domain import utils as queries


def make_user(username):
    return User.objects.create_user(
        username=username, password='pass', email=f'{username}@example.com'
    )


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class AncestorsWithBindingsTest(TestCase):
    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = make_user('bob')
        self.project = make_entity(kind='project', name='Project')
        self.phase = make_entity(kind='phase', name='Phase')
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
        result = queries.ancestors_with_bindings(self.model, self.user)
        self.assertIn(self.project, result)

    def test_group_binding_on_ancestor_found(self):
        group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=group, role=self.viewer_role)
        GroupResourceBinding.objects.create(
            content_type=self.entity_ct,
            object_id=self.project.pk,
            group=group,
        )
        result = queries.ancestors_with_bindings(self.model, self.user)
        self.assertIn(self.project, result)

    def test_no_bindings_returns_empty(self):
        result = queries.ancestors_with_bindings(self.model, self.user)
        self.assertEqual(result.count(), 0)

    def test_binding_on_unrelated_entity_not_returned(self):
        other = make_entity(kind='project', name='Other Project')
        UserResourceBinding.objects.create(
            content_type=self.entity_ct,
            object_id=other.pk,
            user=self.user,
            role=self.viewer_role,
        )
        result = queries.ancestors_with_bindings(self.model, self.user)
        self.assertNotIn(other, result)

    def test_binding_on_self_is_returned(self):
        UserResourceBinding.objects.create(
            content_type=self.entity_ct,
            object_id=self.model.pk,
            user=self.user,
            role=self.viewer_role,
        )
        result = queries.ancestors_with_bindings(self.model, self.user)
        self.assertIn(self.model, result)
