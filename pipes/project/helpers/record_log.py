"""Data for the project overview's Record Log card (partials/project-record-log.html)."""
from django.urls import reverse

from pipes.access.utils import user_has_role_on_object


def _actor(actor_user):
    if actor_user is None:
        return None
    return actor_user.get_full_name() or actor_user.email


def _config_url(cfg, user):
    """Link to the config record, only for a user who may open it.

    A user holds access when they are a superuser or have any role (Viewer or
    above) on the ConfigRecord, the minimum the config page itself requires.
    """
    if user is None:
        return None
    if not (getattr(user, 'is_superuser', False) or user_has_role_on_object(user, cfg, min_level=1)):
        return None
    url = reverse('myproject_config_record_update', kwargs={'pk': cfg.pk})
    if cfg.context_kind:
        url += f'?kind={cfg.context_kind}'
    return url


def build_project_record_log(entity, source_configs, user) -> dict:
    """Build the Record Log card data for a project entity.

    Returns a dict with up to three keys, each present only when it applies:
      - 'ingested': one {name, name_url, format, status, actor, timestamp} per
        source ConfigRecord, in the order given.
      - 'created': {actor, timestamp} from the entity.
      - 'updated': {actor, timestamp} from the current version.
    """
    log = {}

    ingested = [
        {
            'name': cfg.name,
            'name_url': _config_url(cfg, user),
            'format': cfg.format,
            'status': cfg.status,
            'actor': _actor(cfg.created_by),
            'timestamp': cfg.created_at,
        }
        for cfg in source_configs
    ]
    if ingested:
        log['ingested'] = ingested

    if entity.created_at:
        log['created'] = {'actor': _actor(entity.created_by), 'timestamp': entity.created_at}

    version = entity.current_version
    if version is not None and version.updated_at:
        log['updated'] = {'actor': _actor(version.updated_by), 'timestamp': version.updated_at}

    return log
