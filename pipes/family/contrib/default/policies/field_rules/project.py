"""Project field types (ADR 0038 §2) and exceptions."""
from pipes.family.contrib.default.policies.field_rules import FieldType

S = FieldType.STRUCTURAL
K = FieldType.KEY
N = FieldType.NON_STRUCTURAL

TYPES = {
    'name': K,
    'title': N,
    'description': N,
    'owner': K,
    'assumptions': K,
    'requirements': S,
    'scenarios': S,
    'sensitivities': K,
    'milestones': K,
    'scheduled_start': S,
    'scheduled_end': S,
}

RULES = {}
