# Secrets and Configuration

[← Deployment overview](./README.md)

PIPES reads all configuration from environment variables. Nothing environment-specific lives in
the code or the image. This page is the complete variable reference.

| | |
|---|---|
| **Required** | Yes |
| **Default integration** | Environment variables, injected at start-up |
| **Your options** | HashiCorp Vault, Kubernetes Secrets, AWS Secrets Manager / SSM Parameter Store, Azure Key Vault, or a root-only env file on the server |

---

## Handling secrets

- **Never commit real values to Git.** The repository's `.env` is for local development only, and
  `.dockerignore` keeps it out of images.
- Inject secrets at runtime: `envFrom` a Kubernetes `Secret`, ECS task-definition `secrets`, a
  Compose `env_file` readable only by the deploy user, or a systemd `EnvironmentFile` with mode
  `640`.
- Prefer **IAM roles** to static AWS keys wherever the host runs on AWS (ECS task role, EC2
  instance profile, EKS IRSA). Then `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` aren't needed
  at all.
- Rotate the database password, API keys, and AWS keys on your normal schedule. Rotate
  `DJANGO_SECRET_KEY` only when you must (see below).

**Generating `DJANGO_SECRET_KEY`:**

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Keep it stable. Changing it signs every user out and invalidates activation, password-reset, and
invitation links already sent.

**Env-file format.** Use one `KEY=value` per line and quote values containing spaces or `< >`, e.g.
`DEFAULT_FROM_EMAIL="PIPES <pipes@example.org>"`. Docker Compose, systemd, and bash all read that
format.

---

## Required variables

| Variable | Example | Component |
|----------|---------|-----------|
| `DJANGO_SECRET_KEY` | *(generated, secret)* | Core |
| `DJANGO_ALLOWED_HOSTS` | `pipes.example.org` | [Network](./network.md). Comma-separated. **Defaults to `*`; always set it.** |
| `CSRF_TRUSTED_ORIGINS` | `https://pipes.example.org` | [Network](./network.md). Comma-separated, with scheme. |
| `WAGTAILADMIN_BASE_URL` | `https://pipes.example.org` | Docs CMS links. No trailing slash. |
| `POSTGRES_HOST` | `db.internal` | [Database](./database.md) |
| `POSTGRES_PORT` | `5432` | [Database](./database.md) |
| `POSTGRES_DB` | `pipes` | [Database](./database.md) |
| `POSTGRES_USER` | `pipes` | [Database](./database.md) |
| `POSTGRES_PASSWORD` | *(secret)* | [Database](./database.md) |
| `AWS_STORAGE_BUCKET_NAME` | `example-pipes-media` | [Storage](./storage.md). Catalog logos use the same bucket under `catalog-logos/`, kept private and served by the app (no extra variable). |
| `AWS_DEFAULT_REGION` | `us-east-1` | [Storage](./storage.md) |
| `DEFAULT_FROM_EMAIL` | `PIPES <pipes@example.org>` | [Email](./email.md) |
| `PIPES_TEAM_EMAIL` | `pipes-team@example.org` | [Email](./email.md) |
| `AWS_SES_REGION_NAME` | `us-east-1` | [Email](./email.md). Defaults to `us-west-2`. |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | *(secret)* | [Storage](./storage.md), [Email](./email.md). Omit when using an IAM role. |

## Optional variables

| Variable | Default | Component |
|----------|---------|-----------|
| `DJANGO_SETTINGS_MODULE` | Set by the container entrypoint | [Host](./host/server.md). **Set it to `pipes.settings.production` on a Linux server.** Otherwise `pipes/asgi.py` falls back to development settings. |
| `PIPES_AUTH_BACKEND` | `DJANGO` | [Authentication](./authentication.md): `DJANGO` or `COGNITO` |
| `AWS_COGNITO_USER_POOL_ID` / `AWS_COGNITO_APP_CLIENT_ID` / `AWS_COGNITO_REGION_NAME` | none | [Authentication](./authentication.md). Required with `COGNITO`. |
| `PIPES_ENVIRONMENT` | `local` | `local`, `dev`, `stage` or `prod`. Names the deployment and decides who is emailed: `prod` emails every recipient of a notification; in any other environment only a superuser sends notification emails, to the addresses they tick, and everyone else sends none (even with SES enabled). An unknown value counts as not prod. |
| `PIPES_ASSISTANT_BACKEND` | empty (off) | [AI assistant](./ai-assistant.md): `LITELLM_OPENAI` or `AZURE_OPENAI` |
| `LITELLM_BASE_URL` / `LITELLM_API_KEY` / `LITELLM_MODEL_NAME` | none | [AI assistant](./ai-assistant.md) |
| `AZURE_OPENAI_ENDPOINT` / `AZURE_OPENAI_API_KEY` / `AZURE_OPENAI_DEPLOYMENT_NAME` / `AZURE_OPENAI_API_VERSION` | none | [AI assistant](./ai-assistant.md) |
| `DJANGO_SECURE_SSL_REDIRECT` | `1` | [Network](./network.md#https-and-security-headers) |
| `SECURE_REDIRECT_EXEMPT` | empty | [Network](./network.md#health-checks). Regexes without the leading slash for paths that must answer plain HTTP; `/health/` needs none. |
| `DJANGO_SECURE_HSTS_SECONDS` | `63072000` | [Network](./network.md#https-and-security-headers) |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | `1` | [Network](./network.md#https-and-security-headers). **Review before go-live.** |
| `DJANGO_SECURE_HSTS_PRELOAD` | `1` | [Network](./network.md#https-and-security-headers). **Review before go-live.** |
| `DJANGO_SECURE_CONTENT_TYPE_NOSNIFF` | `1` | [Network](./network.md#https-and-security-headers) |

---

## Example env file

```bash
# Core
DJANGO_SECRET_KEY=<generated-secret>
DJANGO_ALLOWED_HOSTS=pipes.example.org
CSRF_TRUSTED_ORIGINS=https://pipes.example.org
WAGTAILADMIN_BASE_URL=https://pipes.example.org
# DJANGO_SETTINGS_MODULE=pipes.settings.production   # Linux server only

# Database
POSTGRES_HOST=db.internal
POSTGRES_PORT=5432
POSTGRES_DB=pipes
POSTGRES_USER=pipes
POSTGRES_PASSWORD=<db-password>

# Storage + email (omit the two keys when using an IAM role)
AWS_ACCESS_KEY_ID=<key-id>
AWS_SECRET_ACCESS_KEY=<secret>
AWS_DEFAULT_REGION=us-east-1
AWS_STORAGE_BUCKET_NAME=example-pipes-media
AWS_SES_REGION_NAME=us-east-1
DEFAULT_FROM_EMAIL="PIPES <pipes@example.org>"

# Authentication
PIPES_AUTH_BACKEND=DJANGO

# AI assistant (empty = off)
PIPES_ASSISTANT_BACKEND=

# Security headers: review before go-live
DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS=0
DJANGO_SECURE_HSTS_PRELOAD=0
```
