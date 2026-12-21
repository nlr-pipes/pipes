"""Email address parsing and de-duplication shared by every notification (ADR 0043)."""
import re
from collections.abc import Iterable

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

_SPLIT = re.compile(r'[;,]')
_UNSAFE = re.compile(r'[\s\x00-\x1f\x7f]')


def valid_emails(value: object) -> list[str]:
    """Plain addresses found in a free-text metadata value, lower-cased.

    The value is split on ';' and ','. A part is kept only when it is a bare
    address: display names, `mailto:` links, whitespace and control characters
    (header injection) are rejected.
    """
    if not isinstance(value, str):
        return []
    found = []
    for part in _SPLIT.split(value):
        part = part.strip()
        if not part or _UNSAFE.search(part):
            continue
        try:
            validate_email(part)
        except ValidationError:
            continue
        found.append(part.lower())
    return found


def unique_addresses(*address_lists: Iterable[str], exclude: Iterable[str] = ()) -> list[str]:
    """Addresses in first-seen order, case-insensitively unique, blanks and `exclude` dropped."""
    seen = {a.strip().lower() for a in exclude if a}
    result = []
    for addresses in address_lists:
        for address in addresses:
            key = (address or '').strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            result.append(address.strip())
    return result
