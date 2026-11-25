# Database: PostgreSQL

[← Deployment overview](./README.md)

PostgreSQL is the only stateful component you run. It holds all PIPES data: users and access
groups, projects and runs, catalogs and their metadata, config records, comments, and the docs
CMS pages. Uploaded files are the exception; they live in [object storage](./storage.md).

| | |
|---|---|
| **Required** | Yes |
| **Supported database** | PostgreSQL 16 |
| **Your options** | A managed service (Amazon RDS, Azure Database for PostgreSQL, Google Cloud SQL), a cluster run by your DBA team, or a self-run server or container |

---

## Requirements

- **PostgreSQL 16.** This is the version PIPES is developed and tested on.
- **UTF-8** database encoding.
- **No extensions** are needed.
- **One dedicated database owned by one dedicated user.** Since PostgreSQL 15, only the owner
  can create tables in the `public` schema by default, and migrations need to.
- Network access from the app hosts only.

A managed service is strongly recommended. It gives you automated backups, point-in-time
recovery, patching, and failover without extra work.

---

## Create the database

Run as a PostgreSQL superuser, or ask your DBA:

```sql
CREATE ROLE pipes WITH LOGIN PASSWORD '<strong-password>';
CREATE DATABASE pipes OWNER pipes ENCODING 'UTF8';
```

From an app host, confirm you can connect:

```bash
psql "host=db.internal port=5432 dbname=pipes user=pipes" -c 'select 1'
```

You don't create any tables by hand. The app's `migrate` command creates and updates the schema
([operations.md](./operations.md)).

---

## Configuration

| Variable | Example |
|----------|---------|
| `POSTGRES_HOST` | `db.internal` |
| `POSTGRES_PORT` | `5432` |
| `POSTGRES_DB` | `pipes` |
| `POSTGRES_USER` | `pipes` |
| `POSTGRES_PASSWORD` | *(secret, see [secrets.md](./secrets.md))* |

---

## Network and security

- Allow port `5432` only from the app hosts (security group, firewall, or `pg_hba.conf`). Never
  expose it to the internet.
- Use `scram-sha-256` password authentication.
- Encrypt connections between the app and the database where your network policy requires it.
  Managed services usually enforce or offer TLS.

### Running PostgreSQL yourself in a container

This is acceptable for a pilot. If you do it:

- Use the `postgres:16` image and set `POSTGRES_PASSWORD`. Never use
  `POSTGRES_HOST_AUTH_METHOD: trust`, which the repository's development Compose files use.
- Put `/var/lib/postgresql/data` on a persistent volume.
- Don't publish port `5432` on the host. Attach only the app's network.
- Set up scheduled `pg_dump` backups to storage outside that host (see below).

---

## Backups

| What | How |
|------|-----|
| Daily backups | Managed-service automated backups with point-in-time recovery, or a scheduled `pg_dump -Fc` copied off the host |
| Before every upgrade | A manual snapshot or `pg_dump`. This is your rollback path ([operations.md](./operations.md)). |
| Restore test | Restore into a scratch database at least once, and after major PostgreSQL changes |

```bash
# Back up
pg_dump "host=db.internal dbname=pipes user=pipes" -Fc -f pipes-$(date +%F).dump

# Restore (into an empty or scratch database)
pg_restore --clean --if-exists -d "host=db.internal dbname=pipes user=pipes" pipes-<date>.dump
```

Back up [object storage](./storage.md) as well. The database references uploaded files by key,
so restore the two from roughly the same point in time.

---

## Sizing

See [overview § 4](./README.md#sizing-host-resource). Start at 2 vCPU / 4 GB RAM / 20 GB SSD for a small
team, and watch storage growth and connection counts.
