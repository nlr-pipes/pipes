# Host: Containers

[← Deployment overview](../README.md)

Run PIPES as an OCI container image on any container platform. This is the recommended host. The
image pins the exact Python runtime and dependencies the PIPES team tests against, and an upgrade
is just a new image tag.

| | |
|---|---|
| **Default integration** | The production container image built from `production/Dockerfile` |
| **Your options** | Docker Compose on one server, Kubernetes (EKS, AKS, GKE, OpenShift, on-premises), AWS ECS/Fargate, Azure Container Apps, or another OCI platform |

**Before you start:** have the [database](../database.md), [storage](../storage.md),
[email](../email.md), and [authentication](../authentication.md) ready, and the environment file
or secrets prepared ([secrets.md](../secrets.md)).

---

## 1. Build the image

You need Docker with BuildKit, the default builder in current Docker releases. The Dockerfile
uses `COPY --exclude`, which the legacy builder doesn't support.

```bash
git clone https://github.com/nlr-pipes/pipes.git
cd pipes
git checkout <release-tag>

docker build -f production/Dockerfile -t registry.example.org/pipes:<release-tag> .
docker push registry.example.org/pipes:<release-tag>
```

Always tag images with the release tag, never only with `latest`. Rollbacks and audits depend on
knowing exactly which release is running.

### What's in the image

`production/Dockerfile`:

- A multi-stage build. A `uv` builder stage installs `requirements/production.txt` into
  `/.venv`, and the runtime stage is `python:3.14-slim` plus `libpq5` and `postgresql-client`.
- The application code at `/app`. `.dockerignore` keeps `.env`, `.git`, and development files
  out, so the image contains no secrets.
- A declared volume, `/static`, for collected static files.
- Port `8000` exposed. The default command, `production/entrypoint.sh`:
  1. sets `DJANGO_SETTINGS_MODULE=pipes.settings.production`
  2. runs `migrate`, `sync_roles`, `sync_families`, `load_docs`, and `collectstatic --noinput --clear`
     ([operations.md](../operations.md#start-up-commands))
  3. starts `uvicorn pipes.asgi:application --host 0.0.0.0 --port 8000`

### Frontend bundles

The diagram editor and pipeline viewer bundles are prebuilt and committed in `static/bundles/`,
so the image build doesn't need Node.js. If you change anything under `reactflow/src/`, rebuild
them before building the image:

```bash
cd reactflow && npm ci && npm run build && cp dist/* ../static/bundles/ && cd ..
```

### Not for production

Don't use the repository's `docker-compose.yaml` or `docker-compose.prod.yaml` in production.
Both are for development and local sandbox testing. They use the development `Dockerfile`, a
password-less PostgreSQL, and an internal nginx image.

---

## 2. Single server: Docker Compose

This layout suits a pilot or a small team: one Linux server running Docker, with the app and
nginx as containers and PostgreSQL on a managed service.

```
/opt/pipes/
├── compose.yaml
├── pipes.env            # from secrets.md, mode 600
├── nginx/pipes.conf     # from network.md, with upstream "app:8000"
└── certs/               # fullchain.pem, privkey.pem
```

```yaml
# compose.yaml
services:
  app:
    image: registry.example.org/pipes:<release-tag>
    restart: unless-stopped
    env_file: pipes.env
    expose:
      - "8000"
    volumes:
      - static:/static
    healthcheck:
      # /health/ is answered before the ALLOWED_HOSTS check and the HTTPS redirect, but the
      # real host name and HTTPS marker are sent anyway (see network.md, Health checks).
      test:
        - CMD
        - python
        - -c
        - "import os,urllib.request as u; u.urlopen(u.Request('http://localhost:8000/health/', headers={'Host': os.environ['DJANGO_ALLOWED_HOSTS'].split(',')[0], 'X-Forwarded-Proto': 'https'}))"
      interval: 15s
      timeout: 5s
      retries: 5
      start_period: 120s   # migrations and collectstatic run before uvicorn starts

  proxy:
    image: nginx:stable-alpine
    restart: unless-stopped
    depends_on:
      app:
        condition: service_healthy
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./nginx/pipes.conf:/etc/nginx/conf.d/default.conf:ro
      - ./certs:/etc/nginx/certs:ro
      - static:/static:ro

volumes:
  static:
```

The `static` volume is shared: the app writes collected static files into it at start-up, and
nginx serves them. The full `nginx/pipes.conf` is in [network.md](../network.md#nginx-configuration).

Start PIPES:

```bash
cd /opt/pipes
docker compose pull
docker compose up -d
docker compose logs -f app        # wait for "Starting uvicorn server..."
curl -fsS https://pipes.example.org/health/
```

Then complete the [first-time setup](../README.md#step-5-run-first-time-setup). Run management commands
inside the app container:

```bash
docker compose exec app python manage.py createsuperuser --settings pipes.settings.production
```

---

## 3. Orchestrated platforms

The same image runs on Kubernetes, ECS, and other orchestrators. Plan for these points.

### Static files: use an nginx sidecar

Something in front of the app must serve `/static/` ([network.md](../network.md#reverse-proxy-rules)).
Run nginx next to the app in the same Kubernetes Pod or ECS task, and share `/static` between the
two containers:

- **Kubernetes:** an `emptyDir` volume mounted at `/static` in both containers. The Service and
  Ingress target nginx's port.
- **ECS:** a task volume mounted at `/static` in both containers. The ALB target group points at
  nginx.

In the sidecar's nginx config, use `server 127.0.0.1:8000;` as the upstream. Platforms that
can't share a volume between containers can't serve static files with this image. Talk to the
PIPES team before choosing one.

### Migrations and rollouts

The entrypoint runs `migrate` on every container start, so plan rollouts so that migrations never
run twice at once ([operations.md](../operations.md#start-up-commands)):

- **One replica + Recreate.** Kubernetes `strategy.type: Recreate`; ECS minimum healthy percent
  `0`, maximum `100`. This is the simplest option and causes a short outage during upgrades.
- **Several replicas.** Scale to one, deploy the new release, wait until it's healthy, then scale
  back up. Restarts on the same release are safe, because `migrate` does nothing without new
  migrations.

### Health checks

Point readiness, liveness, and load-balancer target checks at `/health/`, with about 120 s of
start-up allowance. `/health/` is answered before the host check and the HTTPS redirect, so
any `Host` and plain HTTP work there (no other path does). The details and a Kubernetes probe
example are in [network.md](../network.md#health-checks).

### Platform notes

| Platform | Notes |
|----------|-------|
| **Kubernetes** | A Deployment (app + nginx sidecar, shared `emptyDir`), a Service, and an Ingress with TLS. Secrets come from a `Secret` via `envFrom`. On EKS, use IRSA for S3/SES instead of keys. Resource requests: see [overview § 4](../README.md#sizing-host-resource). |
| **AWS ECS / Fargate** | One task definition with the app and nginx sharing a task volume, behind an ALB with an ACM certificate. A task role with the [storage](../storage.md#access-policy) and [email](../email.md#set-up-ses) permissions, so no access keys are needed. RDS for the database. Secrets from Secrets Manager. Raise the ALB idle timeout for the assistant's WebSocket. |
| **Azure Container Apps / AKS** | Container Apps supports multiple containers with shared storage. Use Azure Database for PostgreSQL. S3 and SES are still required ([overview](../README.md#current-aws-dependencies)). |
| **OpenShift** | Images run as an arbitrary non-root UID. Mount `/static` as a writable volume. |

---

## Upgrades

Follow [operations.md § Upgrades](../operations.md#upgrades) (release notes, then a database
snapshot), then:

```bash
# Build and push the new tag (§ 1), update the image tag, and redeploy
docker compose pull && docker compose up -d      # single-server example
docker compose logs -f app                       # watch migrate / sync / collectstatic
curl -fsS https://pipes.example.org/health/
```

On an orchestrator, update the image tag in the Deployment or task definition, using the rollout
strategy above. To roll back, see [operations.md § Rollback](../operations.md#rollback).
