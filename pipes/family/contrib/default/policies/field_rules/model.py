"""Model field types (ADR 0038 §2) and exceptions."""
from pipes.family.contrib.default.policies.field_rules import FieldType

S = FieldType.STRUCTURAL
K = FieldType.KEY
N = FieldType.NON_STRUCTURAL

TYPES = {
    'name': K,
    'display_name': N,
    'type': N,
    'description': N,
    'modeling_team': K,
    'assumptions': K,
    'requirements': S,
    'scheduled_start': S,
    'scheduled_end': S,
    'expected_scenarios': S,
    'scenario_mappings': S,
    'other': N,
}

RULES = {}
