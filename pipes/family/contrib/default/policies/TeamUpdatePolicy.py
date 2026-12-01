from pipes.domain.impact import ImpactRow
from pipes.domain.models import EntityRelationship
from pipes.family.common.policies import BaseUpdatePolicy


class TeamUpdatePolicy(BaseUpdatePolicy):

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        """Warn about each model that names this team as its modeling team when the team is renamed."""
        if child.kind != 'model':
            return []
        current = entity.current_version.metadata if entity.current_version else {}
        old_name = current.get('name') or entity.name
        new_name = proposed.get('name')
        new_name = new_name.strip() if isinstance(new_name, str) else new_name
        if new_name == old_name:
            return []
        if child_metadata.get('modeling_team') != old_name:
            return []
        if not EntityRelationship.objects.filter(source=entity, target=child).exists():
            return []
        return [ImpactRow(
            entity_id=child.pk,
            entity_name=child.name,
            kind='model',
            direction='downstream',
            field='modeling_team',
            current_value=old_name,
            impact='warning',
            message=(
                f"Model '{child.name}' names this team as its modeling team "
                f"('{old_name}'); renaming the team leaves that model unmatched."
            ),
        )]
