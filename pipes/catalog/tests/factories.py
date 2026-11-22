"""Shared test factories for catalog tests (ADR 0029)."""
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.domain.models import Entity, EntityVersion

ROLE_LEVELS = {'Viewer': 1, 'Contributor': 2, 'Editor': 3, 'Curator': 4, 'Admin': 5}


def make_roles():
    return {
        name: AccessRole.objects.get_or_create(name=name, defaults={'level': level})[0]
        for name, level in ROLE_LEVELS.items()
    }


def make_user(username, superuser=False):
    if superuser:
        return User.objects.create_superuser(
            username=username, email=f'{username}@example.com', password='pass')
    return User.objects.create_user(
        username=username, email=f'{username}@example.com', password='pass')


def default_metadata(name, kind='catalog_model'):
    author = {'first_name': 'A', 'last_name': 'Author', 'email': 'a@example.com',
              'organization': 'NLR'}
    if kind == 'catalog_dataset':
        return {'name': name, 'description': 'desc', 'version': '1.0.0', 'authors': [author]}
    return {'name': name, 'type': 'Capacity Expansion', 'description': 'desc',
            'requirements': {}, 'other': {}, 'authors': [author]}


def make_master(name, kind='catalog_model', family='default', owner=None, metadata=None):
    entity = Entity.objects.create(family=family, kind=kind, name=name, created_by=owner)
    EntityVersion.objects.create(
        entity=entity, version=1, is_current=True,
        metadata=metadata if metadata is not None else default_metadata(name, kind),
    )
    if owner is not None:
        UserResourceBinding.objects.update_or_create(
            user=owner, content_type=ContentType.objects.get_for_model(Entity),
            object_id=entity.pk, defaults={'role': make_roles()['Admin']},
        )
    return entity


def make_catalog(name, is_public=False, admin=None):
    catalog = Catalog.objects.create(name=name, is_public=is_public, created_by=admin)
    if admin is not None:
        UserResourceBinding.objects.update_or_create(
            user=admin, content_type=ContentType.objects.get_for_model(Catalog),
            object_id=catalog.pk, defaults={'role': make_roles()['Admin']},
        )
    return catalog


def make_group(catalog, name, order=0):
    return CatalogGroup.objects.create(catalog=catalog, name=name, order=order)


def bind(user, resource, role_name):
    role = make_roles()[role_name]
    group = AccessGroup.objects.create(name=f'{user.username}-{role_name}-{resource.pk}')
    membership = GroupMembership.objects.create(user=user, group=group, role=role)
    GroupResourceBinding.objects.create(
        group=group, content_type=ContentType.objects.get_for_model(type(resource)),
        object_id=resource.pk,
    )
    return membership


def make_catalog_item(catalog, entity, status='curation_required', live=None, pending=None,
                      group=None, approved_public=False, archived=False):
    version = entity.current_version
    if live is None and pending is None:
        master = version.metadata if version else None
        if status == CatalogItem.Status.VERSION_CURATED:
            live = master
        else:
            pending = master
    return CatalogItem.objects.create(
        entity=entity, entity_version=version, catalog=catalog, group=group,
        live_metadata=live, pending_metadata=pending,
        live_fingerprint=metadata_fingerprint(live),
        pending_fingerprint=metadata_fingerprint(pending),
        status=status, approved_public=approved_public, archived=archived,
    )
