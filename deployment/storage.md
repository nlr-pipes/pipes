# Object Storage: Media Uploads

[← Deployment overview](./README.md)

PIPES stores user uploads (docs CMS documents and images, and other media) in object storage, not
on the app host. That keeps the app stateless, so containers and servers can be replaced without
losing files. See ADR 0014.

| | |
|---|---|
| **Required** | Yes |
| **Default integration** | Amazon S3 |
| **Your options** | Amazon S3 from any host (AWS, another cloud, or on-premises). S3-compatible stores are untested (see below). |

Static files (CSS, JavaScript) are **not** stored here. The reverse proxy serves them
([network.md](./network.md)).

---

## Set up an S3 bucket

1. Create a bucket, e.g. `example-pipes-media`, in the region closest to your app hosts.
2. Keep **Block all public access** **on**, for the bucket and the account. The bucket never needs
   public access: PIPES serves files through time-limited signed URLs, except catalog logos, which
   the app itself reads from the bucket and serves at `/logos/<name>` (see below).
3. Turn on **versioning**, so that deleted or overwritten files can be recovered.
4. Optionally turn on default encryption (SSE-S3 or SSE-KMS) and lifecycle rules for old
   versions.

### Access policy

Grant the app this policy, either through an IAM role (preferred when the app runs on AWS: ECS
task role, EC2 instance profile, EKS IRSA) or through an IAM user's access keys (for hosts outside
AWS):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
      "Resource": "arn:aws:s3:::example-pipes-media/*"
    },
    {
      "Effect": "Allow",
      "Action": ["s3:ListBucket"],
      "Resource": "arn:aws:s3:::example-pipes-media"
    }
  ]
}
```

### Catalog logos

Catalog, group and item logo images are stored under the `catalog-logos/` prefix. The bucket stays
private: PIPES reads each object with its own credentials and serves it at
`/logos/<catalog-logos key>` (`pipes.common.views.LogoFileView`, no login, so anonymous visitors of a
public catalog see logos). The address is permanent and unsigned, and every logo view passes through
the app. The access policy above (`s3:GetObject` and `s3:PutObject` on the bucket) already covers it;
there is no bucket policy to add and no extra environment variable.

---

## Configuration

| Variable | Example | Notes |
|----------|---------|-------|
| `AWS_STORAGE_BUCKET_NAME` | `example-pipes-media` | Required |
| `AWS_DEFAULT_REGION` | `us-east-1` | The bucket's region |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | *(secret)* | Only when there's no IAM role. See [secrets.md](./secrets.md). |

Credentials resolve through boto3's standard chain: environment variables first, then the role
attached to the host. Files with the same name never overwrite each other; S3 storage adds a
unique suffix instead.

---

## S3-compatible stores (MinIO, Ceph, StorageGRID, ...)

`pipes/settings/production.py` always uses the S3 storage backend. boto3 also reads the
`AWS_ENDPOINT_URL_S3` environment variable, so pointing it at an S3-compatible endpoint
**should** work without code changes. **The PIPES team hasn't tested this yet.** If you need it,
test it in a staging environment (upload, download, delete) or ask the PIPES team. Making the
storage backend and endpoint configurable is on the list of remaining work in the
[overview](./README.md#current-aws-dependencies).

---

## Backups

Versioning protects against accidental deletes. For disaster recovery, also replicate the bucket
to another region or account, or back it up with your organization's tooling. Keep storage and
[database](./database.md) backups from roughly the same point in time, because the database
references files by key.
