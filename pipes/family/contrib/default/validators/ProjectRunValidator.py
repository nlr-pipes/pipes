from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.project_run import ProjectRunSchemaV1

__all__ = ['ProjectRunValidator']


class ProjectRunValidator(BaseValidator):
    SCHEMA_CLASS = ProjectRunSchemaV1

    def _validate_dates_ordered(self):
        if self.instance.scheduled_start >= self.instance.scheduled_end:
            self._add_error(
                'scheduled_start',
                'Scheduled start date must be before scheduled end date.',
            )
