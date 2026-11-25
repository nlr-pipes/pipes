# Deploying PIPES

This guide is for organizations that want to run PIPES on their own infrastructure or hosting
platform. It explains how PIPES is built, what infrastructure a deployment needs, and who provides
each piece. Each piece then has its own guide.

---

## 1. Source Code

PIPES is developed in a single repository: [github.com/nlr-pipes/pipes](https://github.com/nlr-pipes/pipes).

In 2026, the PIPES team refactored PIPES from four separately built and deployed repositories
into one unified codebase built on Django, PostgreSQL, and Wagtail. The API, web interface, CLI,
and documentation now share one data model, one permission system, and one release. The
refactor was done to make PIPES easier to host on any infrastructure, and cheaper to operate
and maintain for every organization that runs it.

| Component | Former repository | Now in `nlr-pipes/pipes` |
|-----------|-------------------|--------------------------|
| **API** | [pipes-api](https://github.com/nlr-pipes/pipes-api) | REST API served under `/api/` (`pipes/<app>/apis/`) |
| **Web** | [pipes-web](https://github.com/nlr-pipes/pipes-web) | Web interface: Django views and templates (`pipes/<app>/views/`), plus the diagram editor and pipeline viewers (`reactflow/`) |
| **CLI** | [nrel-pipes](https://github.com/nlr-pipes/nrel-pipes) | Command-line tool (`cli/`, published as the `nlr-pipes` package) |
| **Docs** | [pipes-core](https://github.com/nlr-pipes/pipes-core) | Documentation site served under `/docs/` (`pipes/docs/`) |

### Benefits of one codebase

**Easier to host**

- **One application to deploy.** A single process serves the web interface, the API, and the
  documentation, from one container image or one server install. There are no separate API,
  web, and docs services to host and connect.
- **Less infrastructure.** One app, one PostgreSQL database, and one reverse proxy replace a
  stack of separate deployments, which means fewer servers, certificates, and network rules.
- **The same code everywhere.** Every PIPES instance runs the same release, with no forks or
  per-organization branches. Each environment differs only in its configuration settings.
- **Integrations you configure, not code.** Settings, not code changes, choose the sign-in
  method (built-in accounts or AWS Cognito) and the AI assistant backend.

**Less effort to operate and maintain**

- **One version number.** API, web, CLI, and docs ship together, so there's no compatibility
  matrix to track between components.
- **One upgrade procedure.** Every release applies the same way on every host: deploy the new
  version, and its database migrations run automatically.
- **One place for security updates.** Dependencies are declared and patched once for the whole
  application instead of in four repositories.
- **One data model and one permission system.** Access rules are defined once, so the web
  interface, API, CLI, and AI assistant always enforce the same permissions.
- **Simpler support.** Because everyone runs the same code, the PIPES team can reproduce and fix
  an issue a self-hosting organization reports, and ship the fix to all deployments in one
  release.

---

## 2. Architecture Diagram

```mermaid
flowchart LR
    U["Users<br/>browser · CLI · REST API clients"] -->|HTTPS| RP

    subgraph HOST["Host: container platform or Linux server"]
        RP["Reverse proxy / load balancer<br/>TLS · serves /static/ · proxies /ws/"]
        APP["PIPES app<br/>Django + Wagtail on uvicorn (ASGI) · port 8000"]
        RP -->|HTTP + WebSocket| APP
    end

    SEC[["Secrets &amp; configuration<br/>environment variables"]] -.->|injected at start| APP

    APP --> DB[("Database")]
    APP -->|uploaded files| ST[("Object storage")]
    APP -->|outgoing email| EM["Email"]
    APP -.->|optional| IDP["IdP<br/>(identity provider, optional)"]
    APP -.->|optional| AI["AI Assistant<br/>(optional)"]
```

Users reach PIPES over HTTPS through a reverse proxy. The proxy passes requests to the PIPES app,
a single Python process that serves the website, the API, and the documentation. The app keeps
its data in a database and uploaded files in object storage, and sends email through an email
service. An external identity provider (IdP) for sign-in and the AI Assistant are optional.

For a deployment, this means:

- On your host, you run two things: the PIPES app and a reverse proxy in front of it.
- The app connects to three services: a database, object storage, and an email service.
- Only the database and object storage hold data, so those are what you back up.
- All settings, such as the database address and passwords, are passed to the app as
  environment variables.

---

## 3. Infrastructure Requirements

PIPES needs the infrastructure below. Where PIPES has a built-in integration, the
**Your options** column names it as the **default**. Each guide explains the requirements,
setup, and configuration for that piece.

| Infrastructure | Required | Your options | Guide |
|----------------|----------|--------------|-------|
| **Host** | Yes | **Default:** the production container image, on any container platform (Docker Compose, Kubernetes, ECS, Azure, OpenShift). Or install directly on a Linux VM or physical server. | [host/container.md](./host/container.md) · [host/server.md](./host/server.md) |
| **Database** | Yes | PostgreSQL 16, managed (RDS, Azure, Cloud SQL), run by your DBA team, or self-run | [database.md](./database.md) |
| **Object storage** | Yes | **Default:** Amazon S3, usable from any host. S3-compatible stores are untested. | [storage.md](./storage.md) |
| **Authentication** | Yes (pick one) | **Default:** built-in accounts (no extra service). Optional identity provider: AWS Cognito. | [authentication.md](./authentication.md) |
| **Email** | Yes | **Default:** Amazon SES, usable from any host. SMTP isn't supported yet. | [email.md](./email.md) |
| **AI assistant** | No | **Default:** off. Integrations: LiteLLM or any OpenAI-compatible gateway, or Azure OpenAI. | [ai-assistant.md](./ai-assistant.md) |
| **Network** | Yes | Any reverse proxy or load balancer that supports TLS and WebSockets (nginx, Apache, Traefik, HAProxy, Caddy, or a cloud load balancer; an nginx example is provided), plus your DNS name and certificate | [network.md](./network.md) |
| **Secrets & configuration** | Yes | **Default:** environment variables, injected from any secret store: Vault, Kubernetes Secrets, AWS or Azure secret managers, or a root-only env file | [secrets.md](./secrets.md) |

### Who provides what

The PIPES team delivers the software. Your organization provides the infrastructure it runs on
and operates it.

**The PIPES team provides:**

- Source code and tagged releases
- The production `Dockerfile` and container entrypoint
- Database migrations and setup commands
- Deployment guides and release notes

**Your organization provides:**

- A host: a container platform or a Linux server
- A PostgreSQL database
- Object storage and an email service
- An identity provider and an LLM endpoint, if you use them
- A DNS name, a TLS certificate, and a reverse proxy
- A place to store secrets
- Day-to-day operation: upgrades, backups, and monitoring ([§ 6](#6-after-go-live))

### Current AWS dependencies

Object storage and email currently work only with Amazon S3 and Amazon SES. Your PIPES host
doesn't need to run on AWS, but you need an AWS account for these two services. Everything else,
including the host, database, network, and sign-in, works without AWS.

If your organization can't use AWS, contact the PIPES team. Removing these two dependencies is a
small change:

- **Email:** add SMTP support, so PIPES can send through your organization's mail server
  ([email.md](./email.md)).
- **Object storage:** make the storage endpoint configurable, so PIPES can use an S3-compatible
  store such as MinIO ([storage.md](./storage.md)).

### Expanding infrastructure support

The PIPES team will keep expanding the infrastructure PIPES supports, so that more
organizations can run it on the platforms and services they already use. Planned work starts
with the two changes above, and further integrations (for example other identity providers and
storage services) will be added based on what self-hosting organizations need. If your
organization needs an option that isn't listed here, tell the PIPES team. Those requests shape
what gets supported next.

---

## 4. Planning the Host

The host is the only place your copy of PIPES runs. Everything else (database, storage, email,
sign-in) is a service the app connects to. Planning the host comes down to two decisions: how to
run the application, and how much capacity to give it.

### Choosing host option

PIPES comes in two forms that run the same code with the same production settings
(`pipes.settings.production`). Only the packaging differs.

**Containers (recommended).** The production image pins the Python version and every dependency
to what the PIPES team tests. You upgrade by deploying a new image tag, and most platforms take
care of restarts, scaling, and log collection. Any OCI-compatible platform works: Docker Compose
on a single server for a pilot, or Kubernetes, AWS ECS, Azure Container Apps, or OpenShift if
your organization already runs one.

**Linux server.** Install PIPES directly on a virtual machine or physical server when containers
aren't available, or when your policy requires software on a managed host. You install Python
and the dependencies yourself, and run the app as a `systemd` service. You upgrade with a Git
checkout and a reinstall, and keeping the Python runtime patched is your job.

Either way, a **reverse proxy** sits in front of the app. It terminates TLS, serves the static
files (CSS, JavaScript, images), and forwards everything else, including WebSocket connections,
to the app. Common choices:

- **nginx** or **Apache HTTP Server** (with `mod_proxy` and `mod_proxy_wstunnel`). Both can do
  all three jobs on their own. These guides include a ready-made nginx configuration.
- **Traefik**, **HAProxy**, or **Caddy**. Traefik and HAProxy route traffic but don't serve files,
  so pair them with a small web server for `/static/`. Caddy can serve files itself.
- **Your platform's load balancer** (AWS ALB, Azure Application Gateway, a Kubernetes Ingress),
  for TLS and routing, with a small web server next to the app for `/static/`.

| | [Containers](./host/container.md) | [Linux server](./host/server.md) |
|---|---|---|
| What you deploy | An image built from `production/Dockerfile` | A Git checkout in a Python virtualenv |
| What keeps it running | Your container platform | `systemd` |
| Reverse proxy | A proxy container or sidecar, or the platform's load balancer | A proxy installed on the same server, or a load balancer in front |
| How you upgrade | Deploy a new image tag | `git checkout <tag>`, reinstall, restart |
| How you add capacity | Add replicas | Add servers behind a load balancer |

### Sizing host resource

PIPES is a lightweight web application. Most of its work is database queries and page
rendering, so a modest host goes a long way. Start with the sizes below, watch CPU, memory, and
database connections for the first few weeks, and adjust. **These are starting points, not
benchmarked limits.**

| | Small team (up to ~50 users) | Larger group (~50–300 users) |
|---|---|---|
| PIPES app | 1 instance: 2 vCPU, 4 GB RAM | 2 or more instances: 2 vCPU, 4 GB RAM each |
| Database | 2 vCPU, 4 GB RAM, 20 GB SSD | 2–4 vCPU, 8 GB RAM, 50 GB SSD, automated backups, optional standby |
| Reverse proxy | Runs alongside the app | The platform's load balancer, or a 1 vCPU / 1 GB proxy |
| Object storage | Grows with uploaded documents and images | Same |

If budget is tight, give the database priority, because it holds all PIPES data. The AI
assistant sends its heavy work to an external LLM, so turning it on adds network latency, not
local CPU.

---

## 5. First Deployment

A first deployment takes six steps. The backing services come first, because the app connects to
them as soon as it starts, and it runs database migrations on its first start.

### Step 1: Plan the host

Choose containers or a Linux server, and size it ([§ 4](#4-planning-the-host)). Reserve the DNS
name users will reach PIPES at (for example `pipes.example.org`). Several later settings depend
on it.

### Step 2: Provision the backing services

Set these up in any order, and note each connection detail and credential as you go:

- **[Database](./database.md):** an empty PostgreSQL 16 database owned by a dedicated user.
- **[Object storage](./storage.md):** a private S3 bucket and an IAM role or keys that can read
  and write it.
- **[Authentication](./authentication.md):** decide between built-in accounts and Cognito, and
  create the Cognito user pool if you choose it.
- **[Email](./email.md):** a verified SES sender identity, with SES out of sandbox mode.
- **[AI assistant](./ai-assistant.md)** *(optional)*: an LLM endpoint and API key, or leave it
  off.

### Step 3: Prepare the network and configuration

Get a TLS certificate for the DNS name, and choose the reverse proxy that sits in front of the
app ([§ 4](#choosing-host-option), [network.md](./network.md)). Then write the
configuration: one set of environment variables holding everything from steps 1–2, stored in
your secret store ([secrets.md](./secrets.md)).

### Step 4: Start PIPES

Follow your host guide: [host/container.md](./host/container.md) or
[host/server.md](./host/server.md). On its first start, PIPES creates its database schema, loads
the access roles and metadata families, and collects its static files
([operations.md](./operations.md#start-up-commands)). Put the reverse proxy in front, then open
`https://<your-host>/health/`. It should return `{"status": "ok"}`.

### Step 5: Run first-time setup

A new install has no users and no documentation pages:

1. **Create the first administrator** from the host (container: `docker compose exec app ...`;
   Linux server: `sudo -u pipes pipes-manage ...`):

   ```bash
   python manage.py createsuperuser --settings pipes.settings.production
   ```

2. **Sign in** with that account. User administration is at `/djangoadmin/`.
3. **Build the documentation site** at `/wagtailadmin/`: create a home page and the pages your
   users need under `/docs/`.
4. **Set up access**: create access groups in the PIPES UI and invite your first users by email.

### Step 6: Check before go-live

Work through this list before opening PIPES to users:

- [ ] `DJANGO_ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` name the real host ([secrets.md](./secrets.md))
- [ ] `DJANGO_SECRET_KEY` is unique and stored as a secret ([secrets.md](./secrets.md))
- [ ] The database is reachable only from the app hosts, is password-protected, and is backed up ([database.md](./database.md))
- [ ] A test upload succeeds ([storage.md](./storage.md))
- [ ] A test registration or invitation email arrives ([email.md](./email.md))
- [ ] `PIPES_TEAM_EMAIL` is set to your own team's address ([email.md](./email.md))
- [ ] The site is HTTPS only (TLS 1.2+), and the HSTS settings have been reviewed for your domain ([network.md](./network.md#https-and-security-headers))
- [ ] `/health/` returns `{"status": "ok"}` through the load balancer ([network.md](./network.md#health-checks))
- [ ] `/djangoadmin/` and `/wagtailadmin/` are restricted to trusted networks, if your policy requires it ([network.md](./network.md#nginx-configuration))
- [ ] A database restore has been tested ([database.md](./database.md#backups))

---

## 6. After Go-live

Once users are on PIPES, your team runs it: applying new releases, keeping backups, and watching
its health. [operations.md](./operations.md) covers each of these:

- **[Upgrades](./operations.md#upgrades):** read the release notes, snapshot the database, deploy
  the new tag, and confirm it's healthy.
- **[Rollback](./operations.md#rollback):** what to restore when a release has to be undone.
- **[Backups](./operations.md#backups):** the database, object storage, and configuration.
- **[Monitoring and logs](./operations.md#monitoring-and-logs):** health checks, where logs go,
  and what to watch.
- **[Troubleshooting](./operations.md#troubleshooting):** common symptoms and their causes.

---

Questions or feedback on these guides? Contact the PIPES team at `pipes@nlr.gov`.

Happy Deploying!
