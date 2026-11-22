import hashlib
import json


def metadata_fingerprint(metadata):
    """Stable SHA-256 hex digest of a metadata dict ('' for None)."""
    if metadata is None:
        return ''
    payload = json.dumps(metadata, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode()).hexdigest()
