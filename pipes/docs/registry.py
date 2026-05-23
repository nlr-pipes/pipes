
from pipes.registry.families.default.schemas import ProjectSchemaV1


SCHEMA_REGISTRY = {
    'project': {
        'pydantic_model': ProjectSchemaV1,
        'display_name': 'Project',
        'description': 'Schema for project data structure.',
    },
}
