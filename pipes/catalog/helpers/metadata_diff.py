"""Field-level differences between two metadata dicts, for the item page's
Changes tab (curated version vs pending version)."""

from pipes.family.helpers.schema_introspection import extract_base_model_classes
from pipes.home.templatetags.pipes_tags import pretty_key

PATH_SEPARATOR = ' › '


def metadata_changes(before, after, schema_class=None):
    """Every leaf where `before` and `after` differ.

    Dicts are walked key by key and same-length lists of dicts item by item,
    so a change deep inside a nested section is reported at its own path
    ("Requirements › Environment › Packages") rather than as the whole
    section. Anything else (a scalar, a list of scalars, a list that grew or
    shrank) is one change holding both whole values. A field missing on one
    side is reported with None on that side.

    Order: at each level, the fields `schema_class` (the Pydantic schema the
    metadata validates against) declares, in declaration order, then any
    other keys alphabetically. Stored key order is never used: jsonb does not
    keep it.

    Returns [{'label', 'before', 'after'}]."""
    changes = []
    _walk(before or {}, after or {}, (), schema_class, changes)
    return changes


def _ordered_keys(before, after, schema_class):
    keys = set(before) | set(after)
    declared = [k for k in getattr(schema_class, 'model_fields', {}) if k in keys]
    return declared + sorted(keys.difference(declared), key=str)


def _child_schema(schema_class, key):
    """The nested schema class for field `key`, when it names exactly one."""
    field = getattr(schema_class, 'model_fields', {}).get(key)
    if field is None:
        return None
    classes = extract_base_model_classes(field.annotation)
    return next(iter(classes)) if len(classes) == 1 else None


def _walk(before, after, path, schema_class, changes):
    if isinstance(before, dict) and isinstance(after, dict):
        for key in _ordered_keys(before, after, schema_class):
            if before.get(key) != after.get(key):
                _walk(before.get(key), after.get(key), (*path, pretty_key(key)),
                      _child_schema(schema_class, key), changes)
        return
    if (isinstance(before, list) and isinstance(after, list) and before
            and len(before) == len(after)
            and all(isinstance(entry, dict) for entry in (*before, *after))):
        for index, (old, new) in enumerate(zip(before, after), start=1):
            if old != new:
                _walk(old, new, (*path, f'#{index}'), schema_class, changes)
        return
    changes.append({'label': PATH_SEPARATOR.join(path), 'before': before, 'after': after})
