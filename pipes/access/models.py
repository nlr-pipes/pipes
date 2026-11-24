from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class AccessRole(models.Model):
    name = models.CharField(verbose_name='Role Name', max_length=30, unique=True)
    level = models.PositiveIntegerField(
        verbose_name='Level',
        help_text='Role level, higher means more privileges'
    )
    description = models.CharField(max_length=256, null=True, blank=True)

    class Meta:
        verbose_name = 'Access Role'
        verbose_name_plural = 'Access Roles'
        db_table = 'pipes_access_roles'
        ordering = ['level']

    def __str__(self):
        return f"{self.name} (Level {self.level})"


class AccessGroup(models.Model):
    name = models.CharField(verbose_name='Group Name', max_length=256)
    description = models.CharField(max_length=256, null=True, blank=True)
    users = models.ManyToManyField(
        User,
        through='GroupMembership',
        related_name='access_groups',
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Access Group'
        verbose_name_plural = 'Access Groups'
        db_table = 'pipes_access_groups'
        ordering = ['name']

    def __str__(self):
        return self.name


class GroupMembership(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='group_memberships')
    group = models.ForeignKey(AccessGroup, on_delete=models.CASCADE, related_name='memberships')
    role = models.ForeignKey(AccessRole, on_delete=models.CASCADE, related_name='group_memberships')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Group Membership'
        verbose_name_plural = 'Group Memberships'
        db_table = 'pipes_group_memberships'
        unique_together = ('user', 'group')

    def __str__(self):
        return f"{self.user.email} → {self.group.name} ({self.role.name})"


class InvitationStatus(models.TextChoices):
    PENDING = 'pending', 'Pending'
    SENT = 'sent', 'Sent'
    ACCEPTED = 'accepted', 'Accepted'
    EXPIRED = 'expired', 'Expired'
    REVOKED = 'revoked', 'Revoked'

    @classmethod
    def get_choices(cls):
        # Passed to the field as a callable, so migrations store a reference to
        # this method instead of the list: editing statuses needs no migration.
        return cls.choices


class AccessInvitation(models.Model):

    email = models.EmailField(max_length=254)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    organization = models.CharField(max_length=256, blank=True)
    group = models.ForeignKey(
        AccessGroup,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='invitations',
    )
    role = models.ForeignKey(
        AccessRole,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='invitations',
    )
    status = models.CharField(max_length=10, choices=InvitationStatus.get_choices, default=InvitationStatus.PENDING)
    token = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sent_invitations',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Access Invitation'
        verbose_name_plural = 'Access Invitations'
        db_table = 'pipes_access_invitations'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.email} → {self.group.name if self.group else '(no group)'} ({self.status})"


class GroupResourceBinding(models.Model):
    group = models.ForeignKey(AccessGroup, on_delete=models.CASCADE, related_name='resource_bindings')
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, related_name='+')
    object_id = models.PositiveIntegerField()
    target = GenericForeignKey('content_type', 'object_id')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Group Resource Binding'
        verbose_name_plural = 'Group Resource Bindings'
        db_table = 'pipes_group_resource_bindings'
        unique_together = ('content_type', 'object_id', 'group')
        ordering = ['group__name']

    def __str__(self):
        return f"{self.group.name} → {self.content_type.model}:{self.object_id}"


class UserResourceBinding(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='resource_bindings')
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, related_name='+')
    object_id = models.PositiveIntegerField()
    target = GenericForeignKey('content_type', 'object_id')
    role = models.ForeignKey(AccessRole, on_delete=models.CASCADE, related_name='user_bindings')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'User Resource Binding'
        verbose_name_plural = 'User Resource Bindings'
        db_table = 'pipes_user_resource_bindings'
        unique_together = ('user', 'content_type', 'object_id')
        ordering = ['user__username']

    def __str__(self):
        return f"{self.user.username} → {self.content_type.model}:{self.object_id} ({self.role.name})"
