## ADR 0014 — S3 Media Storage

**Status:** Accepted
**Created:** 2026-07-07
**Updated:** 2026-07-07, 2026-12-03, 2026-12-08

---

### Context

PIPES allows users to upload files (Wagtail documents, images, and any other Django media).
In production the application runs in a container whose local filesystem is ephemeral; files
written there are lost on each deploy or container restart.

A durable, external object store is required for production media.

---

### Decision

Use `django-storages` with the `S3Boto3Storage` backend for the production `default` file
storage. Local development retains Django's built-in `FileSystemStorage`.

**Settings split:**

| Environment | `STORAGES["default"]["BACKEND"]` |
|-------------|----------------------------------|
| Local       | `django.core.files.storage.FileSystemStorage` (base default) |
| Production  | `storages.backends.s3boto3.S3Boto3Storage` |

**Production settings (`pipes/settings/production.py`):**

```python
AWS_STORAGE_BUCKET_NAME = os.environ.get("AWS_STORAGE_BUCKET_NAME")
AWS_S3_FILE_OVERWRITE = False
STORAGES["default"]["BACKEND"] = "storages.backends.s3boto3.S3Boto3Storage"
```

`AWS_S3_FILE_OVERWRITE = False` prevents silent data loss when two uploads share the same
filename — `S3Boto3Storage` appends a suffix to make the key unique instead of overwriting.

Credentials (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, or an IAM instance role) are
resolved automatically by `boto3`'s credential chain — no explicit setting required when the
container runs with an appropriate IAM role.

**Required environment variable (production only):**

| Variable | Description |
|----------|-------------|
| `AWS_STORAGE_BUCKET_NAME` | S3 bucket name for media files |

**Catalog logos (ADR 0040):** a second alias, `STORAGES["catalog_logos"]`, holds catalog, group and
item logo images. Locally it is `FileSystemStorage`. In production it is
`pipes.common.helpers.storage.AppServedS3Storage` (an `S3Boto3Storage`) with
`location="catalog-logos"` and `file_overwrite=False`. Its `url()` returns the app address
`/logos/<name>` (`logo_file`, `pipes.common.views.LogoFileView`), which reads the object with the
app's credentials, so the URLs are unsigned and never expire (an uploaded item logo's URL is stored in
metadata) while the whole bucket stays private. The logos need no environment variable of their own.

**Package:** `django-storages[s3]` is already declared in `requirements/base.txt`.

---

### Consequences

- Uploaded media persists across container restarts and deploys.
- The production container needs either an IAM role with `s3:PutObject` / `s3:GetObject` /
  `s3:DeleteObject` permissions on the bucket, or explicit AWS credential env vars.
- Local development is unchanged — no S3 bucket or AWS credentials needed.
- Static files are unaffected; they continue to use `ManifestStaticFilesStorage` (production)
  or `StaticFilesStorage` (local).
