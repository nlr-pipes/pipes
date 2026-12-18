"""Who counts as the contacts of a catalog item (ADR 0043)."""
from pipes.notification.helpers.shared.addresses import unique_addresses, valid_emails


def item_contacts(metadata: dict | None) -> list[str]:
    """Contact addresses of an item, from the first tier that has a valid one.

    Tiers: `owner.email`, then `teams[].contact`, then `authors[].email`.
    Tiers are never combined.
    """
    if not isinstance(metadata, dict):
        return []
    owner = metadata.get('owner')
    tiers = [
        lambda: valid_emails(owner.get('email')) if isinstance(owner, dict) else [],
        lambda: _from_list(metadata.get('teams'), 'contact'),
        lambda: _from_list(metadata.get('authors'), 'email'),
    ]
    for tier in tiers:
        addresses = unique_addresses(tier())
        if addresses:
            return addresses
    return []


def _from_list(entries, key):
    if not isinstance(entries, list):
        return []
    found = []
    for entry in entries:
        if isinstance(entry, dict):
            found.extend(valid_emails(entry.get(key)))
    return found
