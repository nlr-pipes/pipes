from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone
from tinymce.models import HTMLField


class Comment(models.Model):
    content = HTMLField(verbose_name='Content', max_length=2000)  # Plain text only — stored as HTMLField for legacy reasons; never render with |safe
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    created_at = models.DateTimeField(verbose_name='Created At', default=timezone.now)
    is_removed = models.BooleanField(verbose_name='Is Removed', default=False)

    # Content-object field
    content_type = models.ForeignKey(ContentType, verbose_name='content type', on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField(
        verbose_name='Object Id',
        db_index=True,
    )
    content_object = GenericForeignKey(ct_field='content_type', fk_field='object_id')

    class Meta:
        verbose_name = 'Comment'
        verbose_name_plural = 'Comments'
        ordering = ('-created_at',)
        db_table = 'pipes_comments'
