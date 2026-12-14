"""Plain-text formatting shared by the assistant tools."""
from html import escape

# Longest text one tool call returns; keeps a very large record from filling the model's context.
MAX_OUTPUT_CHARS = 12000


def cap(text):
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    return text[:MAX_OUTPUT_CHARS].rstrip() + '\n… (output shortened; ask about a narrower item for the rest)'


def link(url, name):
    """An HTML link the model reproduces verbatim; the name is escaped."""
    return f'<a href="{url}">{escape(str(name))}</a>'


def fmt_metadata(meta, indent=''):
    if not meta:
        return ''
    lines = []
    skip_empty = (None, '', [], {})
    for k, v in meta.items():
        if str(k).startswith('_') or v in skip_empty:
            continue
        if isinstance(v, dict):
            nested = fmt_metadata(v, indent + '  ')
            if nested:
                lines.append(f'{indent}{k}:')
                lines.append(nested)
        elif isinstance(v, list):
            if all(isinstance(i, (str, int, float)) for i in v):
                lines.append(f'{indent}{k}: {", ".join(str(i) for i in v)}')
            else:
                lines.append(f'{indent}{k}:')
                for item in v:
                    if isinstance(item, dict):
                        nested = fmt_metadata(item, indent + '    ')
                        if nested:
                            lines.append(f'{indent}  -')
                            lines.append(nested)
                    else:
                        lines.append(f'{indent}  - {item}')
        else:
            lines.append(f'{indent}{k}: {v}')
    return '\n'.join(lines)


