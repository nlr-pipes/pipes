"""Dataset field types (ADR 0038 §2) and exceptions."""
from pipes.family.contrib.default.policies.field_rules import FieldType

S = FieldType.STRUCTURAL
K = FieldType.KEY
N = FieldType.NON_STRUCTURAL

TYPES = {
    'name': K,
    'display_name': N,
    'description': N,
    'version': K,
    'hash_value': S,
    'previous_version': N,
    'data_format': K,
    'schema_info': K,
    'location': N,
    'registration_author': N,
    'weather_years': K,
    'model_years': K,
    'units': K,
    'temporal_info': K,
    'spatial_info': K,
    'scenarios': K,
    'sensitivities': K,
    'source_code': K,
    'relevant_links': N,
    'comments': N,
    'resource_url': N,
    'other': N,
}

RULES = {}
