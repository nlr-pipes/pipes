"""Rules that keep a model's relationships consistent with its metadata."""
from pipes.domain.models import Entity, EntityRelationship
from pipes.domain.utils import downstream, upstream

__all__ = ['sync_model_team_link']


def _trimmed_team(metadata) -> str:
    value = metadata.get('modeling_team') if isinstance(metadata, dict) else None
    return value.strip() if isinstance(value, str) else ''


def _current_name(entity: Entity) -> str:
    version = entity.current_version
    meta_name = version.metadata.get('name') if version else None
    return meta_name if isinstance(meta_name, str) and meta_name.strip() else entity.name


def sync_model_team_link(entity: Entity, old_metadata: dict, new_metadata: dict, user) -> None:
    """Point the model's ``affiliated`` edge at the team its ``modeling_team`` names.

    Acts only when the trimmed ``modeling_team`` changed. The old edge is dropped; a new
    one is made when a team (matched by exact, case-sensitive name, as intake does) exists
    in a project that owns the model. A name that matches no team leaves the model unlinked.
    """
    wanted = _trimmed_team(new_metadata)
    if wanted == _trimmed_team(old_metadata):
        return

    EntityRelationship.objects.filter(target=entity, label='affiliated').delete()
    if not wanted:
        return

    creator = user if getattr(user, 'is_authenticated', False) else None
    for project in upstream(entity).filter(kind='project').order_by('pk'):
        for team in downstream(project).filter(kind='team').order_by('pk'):
            if _current_name(team).strip() == wanted:
                EntityRelationship.objects.create(
                    source=team, target=entity, label='affiliated', created_by=creator
                )
                return
