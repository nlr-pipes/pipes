# API Key Design

**Date:** 2026-08-06  
**ADR:** 0018-api-key-design.md  
**Status:** Approved

---

## Problem

PIPES resources (Catalog, Config, etc.) are RBAC-protected. External consumers — human scripts, automation pipelines, and service accounts (`srv-*`) — need a stable, stateless credential to authenticate API calls without a browser session.

Currently, all 9 DRF API views declare `TokenAuthentication` as a placeholder, but the backing model (`rest_framework.authtoken`) is not installed. `SessionAuthentication` is the only working authenticator, serving the web UI (React viewers, HTMX). There is no mechanism for non-browser consumers to authenticate.

---

## Scope (this ADR)

- `APIKey` model and key generation logic
- `APIKeyAuthentication` DRF class
- `TokenView` web UI (generate / revoke / one-time reveal)
- Update all existing API views

**Out of scope:** CLI design (future ADR), credential-exchange endpoint, key expiration, key scoping.

---

## Key Format

`psk-<40 URL-safe random chars>` generated via `"psk-" + secrets.token_urlsafe(30)`.

Example: `psk-AbCd1234EfGhIjKlMnOpQrStUvWxYz0123456789AB`

- `psk-` prefix makes keys instantly identifiable in logs and config files
- Raw key is **never stored** — only SHA-256 hash and first 12 chars (display prefix)
- Raw key shown exactly once at generation time (GitHub-style one-time reveal)

---

## Data Model

`APIKey` in `pipes/accounts/models.py`:

| Field | Type | Notes |
|---|---|---|
| `user` | `OneToOneField(User, on_delete=CASCADE)` | One key per user, cascade delete |
| `prefix` | `CharField(max_length=12)` | First 12 chars of raw key — shown in UI |
| `key_hash` | `CharField(max_length=64, unique=True)` | SHA-256 hex of raw key |
| `created_at` | `DateTimeField(auto_now_add=True)` | |
| `last_used_at` | `DateTimeField(null=True, blank=True)` | Updated on each successful auth |

OneToOneField enforces one key per user at the DB level. Generating a new key revokes the existing one.

---

## Authentication Class

`APIKeyAuthentication` in `pipes/accounts/authentication.py`:

- Reads `Authorization: Token <key>` header
- Hashes the incoming value with SHA-256, queries `APIKey.objects.select_related('user').get(key_hash=hash)`
- Updates `last_used_at` (best-effort, outside transaction)
- Returns `(api_key.user, api_key)` on success
- Returns `None` (fall-through) if header is absent
- Raises `AuthenticationFailed` on invalid key

---

## API View Updates

All 9 existing API views updated:

```python
# Before
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
authentication_classes = [TokenAuthentication, SessionAuthentication]

# After
from pipes.accounts.authentication import APIKeyAuthentication
authentication_classes = [APIKeyAuthentication, SessionAuthentication]
```

`SessionAuthentication` is retained — the React frontend uses `credentials: 'same-origin'` (session cookie) for all existing API calls from the web UI.

Views updated:
- `pipes/config/apis/ConfigValidateAPI.py`
- `pipes/config/apis/ConfigSubmitAPI.py`
- `pipes/myspace/apis/PipelineLoadAPI.py`
- `pipes/myspace/apis/PipelineSaveAPI.py`
- `pipes/myspace/apis/PipelineMetadataAPI.py`
- `pipes/myspace/apis/ProjectRunLoadAPI.py`
- `pipes/myspace/apis/ProjectRunSaveAPI.py`
- `pipes/myspace/apis/ImpactAnalyzeAPI.py`
- `pipes/myspace/apis/ImpactApplyAPI.py`

---

## Web UI — Token Management Page

`TokenView` at `/account/token/` (existing skeleton, fleshed out).

**GET — No key state:**
- Message: "You have no API key"
- "Generate Key" button

**GET — Key exists state:**
- Display: prefix (`psk-AbCd1234...`), created date, last used date (or "Never")
- "Revoke" button

**POST `action=generate`:**
- If a key exists, delete it first
- Generate raw key via `"psk-" + secrets.token_urlsafe(30)`
- Store `key_hash = sha256(raw_key)`, `prefix = raw_key[:12]`
- Re-render page with one-time reveal: raw key in a read-only input with a copy button, warning: *"Copy this key now — it will not be shown again."*

**POST `action=revoke`:**
- Deletes the `APIKey` record
- Redirects to GET (empty state)

Page linked from user nav (alongside profile/logout).

---

## Service Accounts (`srv-*`)

Service accounts are regular Django users with a `srv-` username prefix (e.g., `srv-ifac`, `srv-hero`). They can be created in Django's user system or in the Cognito user pool.

Provisioning flow:
1. Admin creates the `srv-*` user with a dedicated email and password
2. Admin logs into PIPES as that user via the web UI
3. Navigates to `/account/token/`, generates the `psk-...` key, copies it once
4. Stores the key in the container secret system (env var, AWS Secrets Manager, Kubernetes secret, etc.)
5. The running service sends `Authorization: Token psk-...` on all API requests

No special code path needed — service accounts use the same `TokenView` as human users. The `srv-` prefix is a naming convention only.

---

## RBAC Integration

`APIKeyAuthentication` returns the associated `User` object. All existing RBAC checks (`user_has_role_on_object`, `is_contributor`, `is_admin`, etc.) operate on `User` and continue to work unchanged. A service account's permissions are determined entirely by its `GroupMembership` and `UserResourceBinding` records — same as any human user.

---

## Django Admin

`APIKey` registered in Django Admin (read-only fields: user, prefix, created_at, last_used_at; delete action available). Superusers can inspect and revoke any user's key. Key generation is only via the web UI.

---

## Usage

External scripts authenticate by passing the key in the `Authorization` header:

```bash
curl -H "Authorization: Token psk-AbCd1234..." https://pipes.example.com/api/...
```

```python
import requests
resp = requests.get(
    "https://pipes.example.com/api/...",
    headers={"Authorization": "Token psk-AbCd1234..."}
)
```
