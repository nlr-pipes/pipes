# ADR 0018: API Key Design

**Status:** Accepted  
**Date:** 2026-08-06  
**Updated:** 2026-08-06

---

## Context

PIPES resources are RBAC-protected. External consumers — human scripts, automation pipelines, and service accounts (`srv-*`) — need a stable, stateless credential to authenticate API calls without a browser session.

All existing DRF API views declared `TokenAuthentication` as a placeholder, but the backing `rest_framework.authtoken` model was never installed. `SessionAuthentication` is the only working authenticator, serving the web UI (React pipeline viewers, HTMX config actions). There is no mechanism for non-browser consumers to authenticate.

---

## Decision

Introduce a custom `APIKeyModel` in `pipes/accounts` with SHA-256 hashed storage and a `psk-` prefix format. Add an `APIKeyAuthentication` DRF class. Provide a web UI at `/account/apikey/` for users to self-service generate and revoke their key. Replace the `TokenAuthentication` placeholder on all existing API views.

---

## Key Format

`psk-<40 URL-safe random chars>` — generated via `"psk-" + secrets.token_urlsafe(30)`.

The `psk-` prefix makes keys instantly identifiable in logs and config files. The raw key is never stored server-side — only a SHA-256 hex digest and the first 12 characters as a display prefix.

---

## Data Model

`APIKeyModel` in `pipes/accounts/models.py`:

| Field | Type | Notes |
|---|---|---|
| `user` | `OneToOneField(User, on_delete=CASCADE)` | One key per user, cascade delete |
| `prefix` | `CharField(max_length=12)` | First 12 chars of raw key — shown in UI |
| `key_hash` | `CharField(max_length=64, unique=True)` | SHA-256 hex of raw key |
| `created_at` | `DateTimeField(auto_now_add=True)` | |
| `last_used_at` | `DateTimeField(null=True, blank=True)` | Updated on each successful auth |

OneToOneField enforces one key per user at the DB level. Generating a new key revokes the existing one automatically.

---

## Authentication Class

`APIKeyAuthentication` in `pipes/accounts/auth.py`:

- Reads `Authorization: Token <key>` header
- Hashes the incoming value with SHA-256, queries `APIKeyModel` by `key_hash`
- Updates `last_used_at` on success (best-effort, outside transaction)
- Returns `(api_key.user, api_key)` on success; `None` if header absent; raises `AuthenticationFailed` on invalid key

All 9 existing API views updated to use `[APIKeyAuthentication, SessionAuthentication]`. `SessionAuthentication` is retained for the React/HTMX web UI. The dead `TokenAuthentication` import is removed from all views.

---

## Web UI

`ApiKeyView` at `/account/apikey/` (`account_apikey` URL name):

- **GET:** Shows key status — prefix + dates if a key exists, or empty state with "Generate API Key" button
- **POST `action=generate`:** Revokes any existing key, generates a new one, displays the raw key once with a copy button and warning ("This key will not be shown again")
- **POST `action=revoke`:** Deletes the key record, redirects to empty state

Page linked from user navigation. `APIKeyModel` registered in Django Admin (read-only display, delete action) for superuser visibility.

---

## Service Accounts

Service accounts are regular Django users with a `srv-` username prefix (e.g., `srv-ifac`, `srv-hero`). They can be provisioned in Django's user system or in the Cognito user pool.

An admin logs into PIPES as the `srv-*` user, generates the API key via the web UI, and stores the raw key in the container secret system (env var, AWS Secrets Manager, Kubernetes secret). The service sends `Authorization: Token psk-...` on all API requests. No special code path — service accounts use the same `ApiKeyView` as human users.

---

## RBAC Integration

`APIKeyAuthentication` resolves to the associated `User`. All RBAC checks (`user_has_role_on_object`, role-level context flags) operate on `User` unchanged. A service account's permissions are determined by its `GroupMembership` and `UserResourceBinding` records.

---

## Usage

```bash
curl -H "Authorization: Token psk-AbCd1234..." https://pipes.example.com/api/...
```

```python
requests.get(url, headers={"Authorization": "Token psk-AbCd1234..."})
```

---

## Out of Scope

- CLI design (future ADR)
- Credential-exchange endpoint (`/api/auth/token/`)
- Key expiration or scoping
- Multiple keys per user
