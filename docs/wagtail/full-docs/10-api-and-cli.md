# FullDoc — API Keys, REST API & CLI

- **Page type:** FullDoc
- **Title:** API Keys, REST API & CLI
- **Slug:** `api-and-cli`
- **Docs menu name:** API & CLI

---

PIPES has a REST API for scripts and integrations, and a command-line tool, `pipes`. Both act as you, with exactly your access.

## Getting an API key

1. Click your name in the top navigation, then **API Key** in the left sidebar.
2. Click **Generate API Key**.
3. **Copy the key immediately.** It starts with `psk-` and is shown only once.

**Regenerate Key** issues a new key and stops the old one. **Revoke Key** disables it. **Last Used** helps you spot keys that are no longer needed.

> [!WARNING]
> An API key has the same access as your account. Store it in a secrets manager or environment variable, and never commit it to a repository.

## Calling the API

Send the key in the `Authorization` header:

```bash
curl -H "Authorization: Token psk-..." https://<your-pipes-host>/api/catalogs/
```

`Bearer psk-...` is also accepted.

### Catalog endpoints (read-only)

| Endpoint | Returns |
|---|---|
| `GET /api/catalogs/` | Catalogs you can see (`?family=` to filter) |
| `GET /api/catalogs/<id>/` | One catalog, with its item count and groups |
| `GET /api/catalogs/<id>/items/` | That catalog's items (`?status=`, `?q=`, `?full=true`) |
| `GET /api/catalog/items/` | Items across catalogs (`?kind=`, `?status=`, `?family=`, `?q=`, `?full=true`) |
| `GET /api/catalog/items/<id>/` | One item, in full |

- `?q=` searches all metadata fields, case-insensitively.
- `?status=` accepts `curation_required`, `in_curation`, or `version_curated`.
- Item `metadata` is always the curated (released) version.
- Without a key, the API returns only public, approved-for-public items.

### Interactive reference

The full, interactive API reference is at [/api/docs/](/api/docs/). Click **Authorize** there, enter your key, and try requests from the browser.

## The `pipes` command-line tool

Install the CLI (the `nlr-pipes` package), then:

```bash
pipes login                                # prompts for username and password
pipes login -u myusername --url https://pipes.example.com
pipes status                               # check you're logged in
pipes get --all                            # list projects
pipes get 123                              # one project by ID
pipes get --all --json                     # JSON output
pipes logout
```

Run `pipes --help` for every option.
