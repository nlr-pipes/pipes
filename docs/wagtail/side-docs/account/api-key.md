# SideDoc — API Key

- **Page type:** SideDoc
- **Title:** API Key
- **Slug:** `help-api-key`
- **Attach to URL names:** `account_apikey`

---

An **API key** lets scripts, the `pipes` CLI, or service accounts call the PIPES REST API as you. It has exactly the same access as your account.

## Managing your key

- **Generate API Key** creates a key. **Copy it right away**, because it is shown only once.
- **Regenerate Key** replaces it. The old key stops working immediately.
- **Revoke Key** disables it.
- **Last Used** shows when the key was last used.

## Using it

Send the key in the `Authorization` header:

```bash
curl -H "Authorization: Token psk-..." https://<your-pipes-host>/api/catalogs/
```

> [!WARNING]
> Treat the key like a password. Never commit it to a repository or share it. If it leaks, click **Regenerate Key**.

The interactive API reference is at [/api/docs/](/api/docs/). More in [API Keys, REST API & CLI](doc:api-and-cli).
