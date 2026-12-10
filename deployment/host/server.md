# Host: Linux Server (Virtual Machine or Physical Server)

[← Deployment overview](../README.md)

Install PIPES directly on a Linux host, without containers: a Python virtualenv, a `systemd`
service, and nginx on the same host. Use this when containers aren't available or allowed. If
they are, [containers](./container.md) are simpler to upgrade.

| | |
|---|---|
| **Your options** | Any 64-bit Linux VM or physical server: Ubuntu 24.04 LTS, Debian 12/13, or RHEL/Rocky/Alma 9 |

**Before you start:** have the [database](../database.md), [storage](../storage.md),
[email](../email.md), and [authentication](../authentication.md) ready, and the configuration
values prepared ([secrets.md](../secrets.md)). Sizing is in [overview § 4](../README.md#sizing-host-resource).

**Layout used in this guide:**

| Path | Contents |
|------|----------|
| `/opt/pipes/app` | PIPES source checkout (a release tag) |
| `/opt/pipes/.venv` | Python virtualenv |
| `/etc/pipes/pipes.env` | Environment variables and secrets (mode `640`) |
| `/static` | Collected static files, served by nginx. The path is fixed by `STATIC_ROOT` in `pipes/settings/production.py`. |
| `/etc/systemd/system/pipes.service` | App service |
| `/etc/nginx/conf.d/pipes.conf` | Reverse proxy |

---

## 1. Install system packages

```bash
# Ubuntu / Debian
sudo apt-get update && sudo apt-get install -y git curl nginx postgresql-client

# RHEL / Rocky / Alma
sudo dnf install -y git curl nginx postgresql
```

`postgresql-client` provides `psql` and `pg_dump`. The Python database driver bundles its own
`libpq`, so no PostgreSQL development headers are needed.

Create a service account:

```bash
sudo useradd --system --create-home --home-dir /opt/pipes --shell /usr/sbin/nologin pipes
```

---

## 2. Install PIPES

PIPES is tested on **Python 3.14**, the version in the production image. It supports 3.12 or
later. Most distributions don't ship 3.14 yet, so install it with
[`uv`](https://docs.astral.sh/uv/), the same tool the production image uses:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin sh

sudo -u pipes git clone https://github.com/nlr-pipes/pipes.git /opt/pipes/app
sudo -u pipes git -C /opt/pipes/app checkout <release-tag>

sudo -u pipes uv venv --python 3.14 /opt/pipes/.venv
sudo -u pipes uv pip install --python /opt/pipes/.venv/bin/python \
    -r /opt/pipes/app/requirements/production.txt

sudo mkdir -p /static && sudo chown pipes:pipes /static
```

The frontend bundles are prebuilt in `static/bundles/`, so Node.js isn't needed. Rebuild them only
if you change `reactflow/src/` (see [container.md § Frontend bundles](./container.md#frontend-bundles)).

---

## 3. Configure the environment

```bash
sudo mkdir -p /etc/pipes
sudo install -m 640 -o root -g pipes /dev/null /etc/pipes/pipes.env
sudoedit /etc/pipes/pipes.env
```

Fill it in from the [example env file](../secrets.md#example-env-file), and **uncomment
`DJANGO_SETTINGS_MODULE=pipes.settings.production`**. The container entrypoint sets this
automatically, but on a server `pipes/asgi.py` otherwise falls back to the development settings
(`DEBUG=True`).

Management commands need the same environment as the service. Create a wrapper:

```bash
sudo tee /usr/local/bin/pipes-manage >/dev/null <<'EOF'
#!/bin/bash
set -euo pipefail
set -a; . /etc/pipes/pipes.env; set +a
cd /opt/pipes/app
exec /opt/pipes/.venv/bin/python manage.py "$@"
EOF
sudo chmod 755 /usr/local/bin/pipes-manage
```

---

## 4. Initialize

Run the [start-up commands](../operations.md#start-up-commands), create the first administrator,
and check the deployment settings:

```bash
sudo -u pipes pipes-manage migrate
sudo -u pipes pipes-manage sync_roles
sudo -u pipes pipes-manage sync_families
sudo -u pipes pipes-manage load_docs
sudo -u pipes pipes-manage collectstatic --noinput --clear
sudo -u pipes pipes-manage createsuperuser      # first install only
sudo -u pipes pipes-manage check --deploy       # review any warnings
```

---

## 5. Run the app with systemd

```ini
# /etc/systemd/system/pipes.service
[Unit]
Description=PIPES web application (uvicorn)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=pipes
Group=pipes
WorkingDirectory=/opt/pipes/app
EnvironmentFile=/etc/pipes/pipes.env
ExecStart=/opt/pipes/.venv/bin/uvicorn pipes.asgi:application \
    --host 127.0.0.1 --port 8000 --workers 2 --proxy-headers
Restart=on-failure
RestartSec=5

# Hardening
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now pipes
journalctl -u pipes -f
```

Start with `--workers 2` (about one per vCPU). The AI assistant works with several workers,
because each WebSocket conversation stays in the worker that accepted it.

---

## 6. Configure nginx

Copy the [nginx configuration](../network.md#nginx-configuration) to
`/etc/nginx/conf.d/pipes.conf`, set the upstream to `server 127.0.0.1:8000;`, and point
`ssl_certificate`/`ssl_certificate_key` at your certificate files. On Ubuntu/Debian, remove the
default site (`sudo rm /etc/nginx/sites-enabled/default`). Then:

```bash
sudo nginx -t && sudo systemctl enable --now nginx && sudo systemctl reload nginx
```

**RHEL family with SELinux enforcing:** let nginx connect to the app and read `/static`:

```bash
sudo setsebool -P httpd_can_network_connect 1
sudo semanage fcontext -a -t httpd_sys_content_t "/static(/.*)?"
sudo restorecon -Rv /static
```

**Firewall:** open only `443` and `80`. Port `8000` is bound to `127.0.0.1`.

Verify with `curl -fsS https://pipes.example.org/health/`, then complete the
[first-time setup](../README.md#step-5-run-first-time-setup).

---

## Upgrades

Follow [operations.md § Upgrades](../operations.md#upgrades) (release notes, then a database
snapshot), then:

```bash
sudo -u pipes git -C /opt/pipes/app fetch --tags
sudo -u pipes git -C /opt/pipes/app checkout <new-release-tag>
sudo -u pipes uv pip install --python /opt/pipes/.venv/bin/python \
    -r /opt/pipes/app/requirements/production.txt

sudo -u pipes pipes-manage migrate
sudo -u pipes pipes-manage sync_roles
sudo -u pipes pipes-manage sync_families
sudo -u pipes pipes-manage load_docs
sudo -u pipes pipes-manage collectstatic --noinput --clear
sudo systemctl restart pipes

curl -fsS https://pipes.example.org/health/
```

To roll back, check out the previous tag, reinstall its requirements, and restart. Restore the
database first if the release had migrations ([operations.md § Rollback](../operations.md#rollback)).

---

## Scaling out

- Run two or more identical servers behind a load balancer. Each runs its own nginx and
  `collectstatic`.
- Run `migrate`, `sync_roles`, `sync_families`, and `load_docs` on **one** server per upgrade, then restart the
  others.
- No shared filesystem is needed. Uploads go to [object storage](../storage.md), and sessions are
  stored in the database.

## Routine commands

| Task | Command |
|------|---------|
| Status / restart | `systemctl status pipes` / `sudo systemctl restart pipes` |
| App logs | `journalctl -u pipes --since today` |
| Proxy logs | `/var/log/nginx/access.log`, `/var/log/nginx/error.log` |
| Django shell | `sudo -u pipes pipes-manage shell` |
| OS / Python updates | Patch the host regularly. Rebuild the virtualenv after a Python upgrade. |
