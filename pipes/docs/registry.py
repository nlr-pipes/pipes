
from pipes.project.schemas import ProjectSchema
from pipes.phase.schemas import PhaseSchema


SCHEMA_REGISTRY = {
    'project': {
        'pydantic_model': ProjectSchema,
        'display_name': 'Project',
        'description': 'Schema for project data structure.',
    },
    'phase': {
        'pydantic_model': PhaseSchema,
        'display_name': 'Phase',
        'description': 'Schema for phase data structure.',
    },
}
