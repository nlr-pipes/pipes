"""Project run field types (ADR 0038 §2) and exceptions."""
from pipes.family.contrib.default.policies.field_rules import FieldType

S = FieldType.STRUCTURAL
K = FieldType.KEY
N = FieldType.NON_STRUCTURAL

TYPES = {
    'name': K,
    'description': N,
    'assumptions': K,
    'requirements': S,
    'scenarios': S,
    'scheduled_start': S,
    'scheduled_end': S,
    'topology': S,
}

RULES = {}
