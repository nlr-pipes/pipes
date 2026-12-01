from pipes.family.common.date_range import range_impacts
from pipes.family.common.policies import BaseUpdatePolicy


class ProjectRunUpdatePolicy(BaseUpdatePolicy):

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        """While In Progress, warn when a changed run range falls outside the parent's dates.

        `proposed` is the merged metadata of the run being changed; `parent` is an ancestor.
        """
        if not self.in_progress:
            return []
        parent_meta = parent.current_version.metadata if parent.current_version else {}
        return range_impacts(
            entity, proposed, parent, parent_meta, 'upstream', current=entity_metadata,
        )

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        """While In Progress, warn about children whose dates fall outside a changed run range."""
        if not self.in_progress:
            return []
        return range_impacts(
            entity, proposed, child, child_metadata, 'downstream',
            current=self.current_metadata(entity),
        )
