"""Rules for team metadata shared by every surface that creates or updates a team."""
from pipes.domain.models import Entity
from pipes.domain.utils import downstream

__all__ = ['normalise_team_metadata', 'team_name_errors', 'team_has_members']


def normalise_team_metadata(metadata: dict) -> dict:
    """A copy of ``metadata`` with a string ``name`` stripped of surrounding whitespace."""
    result = dict(metadata)
    if isinstance(result.get('name'), str):
        result['name'] = result['name'].strip()
    return result


def _key(name) -> str:
    return name.strip().lower() if isinstance(name, str) else ''


def _current_name(entity: Entity) -> str:
    version = entity.current_version
    meta_name = version.metadata.get('name') if version else None
    return meta_name if isinstance(meta_name, str) and meta_name.strip() else entity.name


def team_name_errors(projects: list[Entity], entity: Entity | None, proposed: dict) -> list[str]:
    """Errors for a team name: required, and unique (case-insensitive) within each project.

    A rename that leaves the trimmed, lower-cased name unchanged is always accepted, so a
    team that already shares a name with another stays editable.
    """
    raw = proposed.get('name')
    wanted = _key(raw)
    if not wanted:
        return ["Field 'name': a team name is required."]
    if entity is not None and wanted == _key(_current_name(entity)):
        return []
    for project in projects:
        teams = downstream(project).filter(kind='team')
        if entity is not None:
            teams = teams.exclude(pk=entity.pk)
        for team in teams:
            if _key(_current_name(team)) == wanted:
                return [f"A team named '{raw.strip()}' already exists in this project."]
    return []


def team_has_members(metadata: dict) -> bool:
    members = metadata.get('members')
    return isinstance(members, list) and len(members) > 0
