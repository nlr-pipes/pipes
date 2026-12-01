from pipes.domain.impact import ImpactRow
from pipes.domain.models import EntityRelationship
from pipes.family.common.policies import BaseUpdatePolicy


class TeamUpdatePolicy(BaseUpdatePolicy):
    """Renaming a team warns each directly affiliated model that names it. The team's stored name and
    its direct targets are read once per policy instance (the analyzer calls the check once per
    descendant), so the number of queries does not grow with the number of models."""

    def _old_name(self, entity) -> str:
        cache = self.__dict__.setdefault('_old_names', {})
        if entity.pk not in cache:
            current = entity.current_version
            cache[entity.pk] = ((current.metadata if current else {}).get('name')) or entity.name
        return cache[entity.pk]

    def _direct_targets(self, entity) -> set:
        cache = self.__dict__.setdefault('_targets', {})
        if entity.pk not in cache:
            cache[entity.pk] = set(
                EntityRelationship.objects.filter(source=entity).values_list('target_id', flat=True)
            )
        return cache[entity.pk]

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        """Warn about each model that names this team as its modeling team when the team is renamed."""
        if child.kind != 'model':
            return []
        old_name = self._old_name(entity)
        new_name = proposed.get('name')
        new_name = new_name.strip() if isinstance(new_name, str) else new_name
        if new_name == old_name:
            return []
        if child_metadata.get('modeling_team') != old_name:
            return []
        if child.pk not in self._direct_targets(entity):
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
