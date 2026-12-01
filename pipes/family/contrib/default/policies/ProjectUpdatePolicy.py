from pipes.family.common.date_range import range_impacts
from pipes.family.common.policies import BaseUpdatePolicy


class ProjectUpdatePolicy(BaseUpdatePolicy):

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        """While In Progress, warn about children whose dates fall outside a changed project range."""
        if not self.in_progress:
            return []
        return range_impacts(
            entity, proposed, child, child_metadata, 'downstream',
            current=self.current_metadata(entity),
        )
