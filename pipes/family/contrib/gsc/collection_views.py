"""GSC-specific `build_row` callbacks for `walk_collection_view`
(`pipes/family/helpers/schema_collections.py`).

The walker itself is family-agnostic; this module is where GSC's own
field names and nesting shape (GeneralDataDescription, Input/Output,
ExampleDatasetSchema overrides) are allowed to live.
"""
from urllib.parse import urlparse

from pipes.family.contrib.gsc.schemas.catalog_tool import GeneralDataDescription


def _is_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in ('http', 'https') and bool(parsed.netloc)


# Fields already surfaced individually below — either as their own named row
# key (used by the view's search) or folded into location_type/location_display.
# Everything else on the example dict flows through generically via
# `extra_fields`, so a field added to the schema later shows up automatically
# without editing this extractor again.
_ALREADY_SHOWN_EXAMPLE_FIELDS = frozenset({
    'name', 'display_name', 'description', 'version', 'data_format', 'resource_url',
    'model_years', 'weather_years', 'units', 'scenarios', 'location',
    'category', 'provider', 'private', 'NDA',
})


def extract_catalog_data_example_row(example: dict, ancestors: list) -> dict | None:
    """Build one display row for a single entry under a
    `GeneralDataDescription.examples` list, OR for a standalone
    `catalog_dataset`'s own metadata walked as a collection-view root
    (`CatalogDatasetSchema`'s class-level marker, `schema_collections.py`).

    `ancestors` is the chain of frames (root -> ... -> immediate parent)
    `walk_collection_view` passed down on the way to the matched `examples`
    field; it does not include a frame for `examples` itself. It is always
    `[]` for a standalone dataset, since that call has no enclosing field.

    A missing GeneralDataDescription ancestor means "this is a standalone
    dataset, not a nested example" — never a malformed shape to skip, since
    `ancestors == []` is exactly what a root call always passes.
    """
    gdd = next(
        (f['value'] for f in reversed(ancestors) if f['schema_class'] is GeneralDataDescription),
        None,
    )
    if isinstance(gdd, dict):
        # Direction is purely positional: whichever root-level field (`inputs`
        # or `outputs`) the ancestor chain passed through on the way down —
        # never a value read off the example or the general_data_description.
        # Left as None (row still shown, matches no direction facet) if neither
        # field is in the chain.
        direction_frame = next((f for f in ancestors if f['field_name'] in ('inputs', 'outputs')), None)
        if direction_frame is None:
            direction = None
        else:
            direction = 'input' if direction_frame['field_name'] == 'inputs' else 'output'
    else:
        # Standalone dataset: no enclosing general_data_description to read a
        # name from or to fall back to for category/provider/private/NDA —
        # `_override` below reads straight off `example` for every one of them.
        gdd = {}
        direction = 'dataset'

    location = example.get('location')
    if isinstance(location, dict):
        location_type = 'Location Object'
        system_type = location.get('system_type')
        storage_path = location.get('storage_path', '')
        location_display = f'{system_type} — {storage_path}' if system_type else storage_path
    elif isinstance(location, str) and location:
        location_type = 'Link' if _is_url(location) else 'String'
        location_display = location
    else:
        location_type = 'Not specified'
        location_display = ''

    def _override(field):
        # "Use the example's own value if it is set, else fall back to the
        # enclosing general_data_description's value." An explicit False/0/''
        # on the example is a set value and must win over a truthy gdd value,
        # so this checks `is not None`, never truthiness.
        value = example.get(field)
        return value if value is not None else gdd.get(field)

    return {
        'name': example.get('name'),
        'display_name': example.get('display_name'),
        'description': example.get('description'),
        'version': example.get('version'),
        'data_format': example.get('data_format'),
        'resource_url': example.get('resource_url'),
        'model_years': example.get('model_years', []),
        'weather_years': example.get('weather_years', []),
        'units': example.get('units', []),
        'scenarios': example.get('scenarios', []),
        'location_type': location_type,
        'location_display': location_display,
        'category': _override('category'),
        'provider': _override('provider'),
        'private': _override('private'),
        'NDA': _override('NDA'),
        'data_description_name': gdd.get('name'),
        'direction': direction,
        'extra_fields': {
            k: v for k, v in example.items()
            if k not in _ALREADY_SHOWN_EXAMPLE_FIELDS and v not in (None, '', [], {})
        },
    }
