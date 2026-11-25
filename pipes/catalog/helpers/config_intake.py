from dataclasses import dataclass

from pipes.config.models import ConfigRecord
from pipes.config.parser import parse_config_content

_DEFAULT_KEYS = {'catalog_model': 'catalog_models', 'catalog_dataset': 'catalog_datasets'}
_IFAC_KEYS = {'catalog_model': 'tools', 'catalog_dataset': 'datasets'}


@dataclass
class ExtractionResult:
    names: list[str]
    parse_failed: bool


def extract_model_names(record: ConfigRecord, kind: str) -> ExtractionResult:
    """Best-effort extraction of model/dataset display names from a ConfigRecord's
    raw, unvalidated content. `names` is always non-empty, falling back to
    [record.name] on any parse failure or when no valid entries are found.
    `parse_failed` is True only when the content itself failed to parse —
    not for a legitimately empty/missing-key draft."""
    try:
        data, errors = parse_config_content(record.data or '', record.format)
    except Exception:
        return ExtractionResult([record.name], parse_failed=True)
    if errors:
        return ExtractionResult([record.name], parse_failed=True)
    if not isinstance(data, dict):
        return ExtractionResult([record.name], parse_failed=False)

    keys = (_DEFAULT_KEYS[kind], _IFAC_KEYS[kind])
    entries = next((data[key] for key in keys if isinstance(data.get(key), list)), [])

    names = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get('display_name') or entry.get('name')
        if isinstance(name, str) and name:
            names.append(name)

    if not names:
        return ExtractionResult([record.name], parse_failed=False)
    return ExtractionResult(names, parse_failed=False)
