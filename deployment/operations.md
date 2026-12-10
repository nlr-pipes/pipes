# Operations After Go-live

[← Deployment overview](./README.md)

How to keep a PIPES deployment running once users are on it: upgrades, rollback, backups,
monitoring, and troubleshooting. The first deployment itself is covered in
[overview § 5](./README.md#5-first-deployment).

The commands here are the same on every host. The host guides show how to run them:
`docker compose exec app ...` on a [container host](./host/container.md), `pipes-manage ...` on a
[Linux server](./host/server.md).

---

## Start-up commands

Every start of PIPES needs these management commands. The container entrypoint runs them
automatically; on a Linux server you run them yourself during install and upgrade.

| Command | Purpose | Safe to repeat |
|---------|---------|----------------|
| `migrate` | Creates or updates the database schema, including data migrations | Yes. It does nothing when there are no new migrations. |
| `sync_roles` | Creates or updates the RBAC roles (Viewer, Contributor, Editor, Curator, Admin) | Yes |
| `sync_families` | Loads metadata families from `pipes/family/registry.json` | Yes |
| `load_docs` | Creates any missing user docs pages under `/docs/`, their help-panel bindings, and Documentation menu items from the Markdown in `docs/wagtail/`. Never overwrites an existing page, so edits made in Wagtail are kept | Yes |
| `collectstatic --noinput --clear` | Copies static files into `/static` for the proxy | Yes |

**Changed docs pages.** Start-up only *adds* missing docs pages. When a release changes the Markdown of a
page that already exists, run `load_docs --update --dry-run` to see which pages differ, then
`load_docs --update` to replace them. Each replaced page gets a new published revision, so earlier
versions stay in Wagtail's page history. Edits made in Wagtail to those pages are overwritten, so copy
any you want to keep into `docs/wagtail/` first. See [docs/wagtail/README.md](../docs/wagtail/README.md).

**Never run `migrate` from two places at once.** Two containers or servers starting together on a
release with new migrations would run them concurrently. Run migrations from one place per
upgrade. The host guides show how.

---

## Upgrades

1. **Read the release notes** for the new tag. They call out migrations that transform data.
2. **Snapshot the database** ([database.md](./database.md#backups)). Some migrations reshape
   existing data, and this snapshot is your rollback path.
3. **Deploy the new release.** See [host/container.md](./host/container.md#upgrades) or
   [host/server.md](./host/server.md#upgrades).
4. **Watch the start-up commands** finish in the logs.
5. **Check** `/health/` and sign in.

### Rollback

| The release included migrations? | Rollback |
|-------------------------------|----------|
| No | Redeploy the previous tag |
| Yes | Restore the pre-upgrade database snapshot, then redeploy the previous tag. Older code doesn't reliably run against a newer schema. |

---

## Backups

| What | Frequency | Guide |
|------|-----------|-------|
| PostgreSQL | Daily, and before every upgrade | [database.md](./database.md#backups) |
| Object storage | Versioning on, plus replication or backup | [storage.md](./storage.md#backups) |
| Configuration & secrets | Whenever they change, in your secret store | [secrets.md](./secrets.md) |

Test a full restore (database plus storage) into a scratch environment at least once.

---

## Monitoring and logs

- **Health:** point uptime monitors and load-balancer checks at `/health/`
  ([network.md](./network.md#health-checks)).
- **Logs:** the app logs to stdout/stderr. Collect them with your container platform's log
  driver or, on a Linux server, with `journald` (`journalctl -u pipes`). nginx keeps its own
  access and error logs.
- **Watch:** CPU and memory on the app hosts; database connections, storage, and slow queries;
  SES bounces and complaints; error rates in the proxy logs.

---

## Troubleshooting

| Symptom | Where to look |
|---------|---------------|
| Unstyled pages, redirect loops, `400`, `403 CSRF`, assistant not answering | [network.md § Troubleshooting](./network.md#troubleshooting) |
| `/health/` returns `503` | The app can't reach PostgreSQL. The response body says why. See [database.md](./database.md). |
| Uploads fail | Bucket name, region, or credentials. See [storage.md](./storage.md). |
| New users never get the activation email | SES sandbox, unverified sender, or IAM permissions. See [email.md](./email.md). |
| Cognito sign-in fails | App client has a secret, or `USER_PASSWORD_AUTH` is off. See [authentication.md](./authentication.md). |
| Assistant doesn't answer; logs show `Unknown PIPES_ASSISTANT_BACKEND` | Bad `PIPES_ASSISTANT_BACKEND` value. See [ai-assistant.md](./ai-assistant.md). |
| App won't start with `KeyError: 'AWS_COGNITO_...'` | `PIPES_AUTH_BACKEND=COGNITO` without all three Cognito variables. See [authentication.md](./authentication.md). |
