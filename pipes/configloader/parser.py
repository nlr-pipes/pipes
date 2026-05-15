import json
import tomllib

try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False


def parse_config_content(content: str, fmt: str) -> tuple[dict, list[str]]:
    """Parse raw content string into dict. Returns (data, errors)."""
    fmt = fmt.upper()
    errors = []

    if fmt == 'TOML':
        stripped = content.lstrip()
        if stripped.startswith(('{', '[')):
            return {}, ['Content appears to be JSON. Please select JSON as the format.']
        try:
            return tomllib.loads(content), []
        except tomllib.TOMLDecodeError as e:
            return {}, [f'Invalid TOML: {e}']

    if fmt == 'JSON':
        try:
            return json.loads(content), []
        except json.JSONDecodeError as e:
            return {}, [f'Invalid JSON: {e}']

    if fmt == 'YAML':
        if not HAS_YAML:
            return {}, ['YAML support requires PyYAML installed.']
        # JSON is valid YAML, but flag the mismatch so the user selects the right format
        stripped = content.lstrip()
        if stripped.startswith(('{', '[')):
            return {}, ['Content appears to be JSON. Please select JSON as the format.']
        try:
            return yaml.safe_load(content), []
        except yaml.YAMLError as e:
            return {}, [f'Invalid YAML: {e}']

    return {}, [f"Unsupported format '{fmt}'. Use TOML, JSON, or YAML."]
