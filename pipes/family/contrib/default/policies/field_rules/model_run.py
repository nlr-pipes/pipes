"""Model run field types (ADR 0038 §2) and exceptions (ADR 0038 §4, model run rows).

A model run is In Progress from creation until it is marked Complete and is never Planning (ADR 0037
§2). Named exceptions: `version`, `config` and `env_deps` conflict at every stage, because they describe
how the run was made and a different value is a different run. `source_code`, `assumptions` and `name`
follow their Key type (In Progress `warning`, Complete `conflict`); `description` and `notes` are
Non-structural and are the only fields that change while the run is Complete.
"""
from pipes.family.contrib.default.policies.field_rules import FieldType, impact_row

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


def fixed_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`version`, `config` and `env_deps`: a `conflict` at every stage.

    The way forward is a new model run, so the message says the run cannot be edited and names the clone.
    """
    message = (
        f'{field} cannot be edited on a model run: it describes how the run was made. '
        f'To change it, clone the model run, or create a new model run, with the new {field}.'
    )
    return [impact_row(entity, field, current.get(field), 'conflict', message)]


RULES = {
    'version': fixed_rule,
    'config': fixed_rule,
    'env_deps': fixed_rule,
}
