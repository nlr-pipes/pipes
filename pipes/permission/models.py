from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX


class AccessRole(BaseModel):
    PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.ACCESS_ROLE

    name = models.CharField(verbose_name='Role Name', max_length=30, unique=True)
    level = models.PositiveIntegerField(verbose_name='Level', help_text='Role level, higher means more privileges')
    description = models.CharField(verbose_name='Description', max_length=256, null=True, blank=True)
    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)

    class Meta:
        verbose_name = 'Access Role'
        verbose_name_plural = 'Access Roles'
        db_table = 'pipes_access_roles'
        ordering = ['level']

    def __str__(self):
        return f"{self.name} (Level {self.level})"


class AccessGroup(BaseModel):
    PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.ACCESS_GROUP

    name = models.CharField(verbose_name='Group Name', max_length=256)
    description = models.CharField(verbose_name='Description', max_length=256, null=True, blank=True)
    users = models.ManyToManyField(
        User,
        through='GroupMembership',
        through_fields=('group', 'user'),
        related_name='access_groups',
        blank=True
    )
    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        verbose_name='Created By',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_access_groups'
    )
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)
    updated_by = models.ForeignKey(
        User,
        verbose_name='Updated By',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+'
    )

    class Meta:
        verbose_name = 'Access Group'
        verbose_name_plural = 'Access Groups'
        db_table = 'pipes_access_groups'
        ordering = ['name']

    def __str__(self):
        return self.name


class GroupMembership(BaseModel):
    PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.GROUP_MEMBERSHIP

    group = models.ForeignKey(AccessGroup, verbose_name='Access Group', on_delete=models.CASCADE)
    user = models.ForeignKey(User, verbose_name='User', on_delete=models.CASCADE)
    role = models.ForeignKey(AccessRole, verbose_name='Access Role', on_delete=models.CASCADE)
    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        verbose_name='Created By',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+'
    )
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)
    updated_by = models.ForeignKey(
        User,
        verbose_name='Updated By',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+'
    )

    class Meta:
        verbose_name = 'Group Membership'
        verbose_name_plural = 'Group Memberships'
        db_table = 'pipes_group_memberships'
        unique_together = ('user', 'group')
        ordering = ['user__username', 'group__name']

    def __str__(self):
        return f"{self.user.username} - {self.group.name} ({self.role.name})"


class GroupBinding(BaseModel):
    PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.GROUP_BINDING

    # Bind access group
    group = models.ForeignKey(AccessGroup, verbose_name='Access Group', on_delete=models.CASCADE)

    # Generic relation to target object
    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        related_name='+',
        verbose_name='Content Type'
    )
    object_id = models.PositiveIntegerField(verbose_name='Object ID')
    target = GenericForeignKey('content_type', 'object_id')

    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)

    class Meta:
        verbose_name = 'Group Binding'
        verbose_name_plural = 'Group Bindings'
        db_table = 'pipes_group_bindings'
        unique_together = ('content_type', 'object_id', 'group')
        ordering = ['group__name']

    def __str__(self):
        return f"{self.group.name} -> {self.content_type.model} ({self.target})"
