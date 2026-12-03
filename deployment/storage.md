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
2. Set **Block Public Access** for this bucket (and for the account, if it is set there): turn
   **off** `BlockPublicPolicy` and `RestrictPublicBuckets`, keep `BlockPublicAcls` and
   `IgnorePublicAcls` **on**. These settings apply to a whole bucket or account, never to a
   prefix. PIPES serves files through time-limited signed URLs, except catalog logos: they live
   under the `catalog-logos/` prefix and use unsigned, non-expiring URLs, so a bucket policy
   grants public read on that prefix only (see below) and everything else stays private.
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

### Public read for catalog logos

Catalog, group and item logo images are stored under the `catalog-logos/` prefix and linked
without a signature, so anonymous visitors of a public catalog can load them. Block Public
Access settings apply to the whole bucket (and the account), not to a prefix: on this bucket, and
on the account if it is set there, turn off `BlockPublicPolicy` and `RestrictPublicBuckets` (with
`RestrictPublicBuckets` on, anonymous reads are refused even with the policy below), and keep
`BlockPublicAcls` and `IgnorePublicAcls` on. Then add this bucket policy, which allows only
`s3:GetObject` and only on the `catalog-logos/` prefix:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": "*",
      "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::example-pipes-media/catalog-logos/*"
    }
  ]
}
```

The policy is scoped to `catalog-logos/*`, so everything else in the bucket stays private. There
is no extra environment variable.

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
