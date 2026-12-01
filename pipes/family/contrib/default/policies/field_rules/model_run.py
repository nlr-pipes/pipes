"""Model run field types (ADR 0038 §2) and exceptions."""
from pipes.family.contrib.default.policies.field_rules import FieldType

K = FieldType.KEY
N = FieldType.NON_STRUCTURAL

TYPES = {
    'name': K,
    'description': N,
    'version': K,
    'assumptions': K,
    'notes': N,
    'source_code': K,
    'config': K,
    'env_deps': K,
}

RULES = {}
