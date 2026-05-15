
from pipes.common.validator import BaseValidator

from .schemas import ProjectSchema


class ProjectValidator(BaseValidator):

    SCHEMA_CLASS = ProjectSchema

    def _check_scheduled_date_range(self):
        if self.object.scheduled_start > self.object.scheduled_end:
            self._add_error(
                'scheduled_start',
                'Scheduled start date must be before scheduled end date.'
            )
            return False
        return True
