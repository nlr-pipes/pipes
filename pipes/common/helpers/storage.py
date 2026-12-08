"""Logo file storage shared by the apps that hold logos (domain, catalog)."""
import uuid

from django.core.files.storage import storages
from django.db import transaction
from django.urls import reverse
from storages.backends.s3boto3 import S3Boto3Storage


def logo_storage():
    return storages["catalog_logos"]


def logo_upload_to(instance, filename):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "png"
    pk = instance.pk if getattr(instance, "pk", None) else "new"
    return f"{instance._meta.model_name}/{pk}/{uuid.uuid4().hex}.{ext}"


def delete_stored(name):
    """Delete the stored file `name` once the surrounding transaction commits."""
    if not name:
        return
    transaction.on_commit(lambda: logo_storage().delete(name))


class AppServedS3Storage(S3Boto3Storage):
    """Stores files in S3 but links to them through `LogoFileView` (`logo_file`).

    The bucket needs no public access and the URL is permanent and unsigned: the app reads the
    object with its own credentials when the URL is requested."""

    def url(self, name, *args, **kwargs):
        return reverse('logo_file', kwargs={'name': name})
