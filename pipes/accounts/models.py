import hashlib
import secrets

from django.contrib.auth.models import User
from django.db import models


class Organization(models.Model):
    name = models.CharField(verbose_name='Name', max_length=256, unique=True)
    normalized_name = models.CharField(
        verbose_name='Normalized Name',
        max_length=256,
        null=True,
        blank=True,
    )
    domain = models.CharField(verbose_name='Domain', max_length=128, null=True, blank=True)
    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)

    class Meta:
        verbose_name = 'Organization'
        verbose_name_plural = 'Organizations'
        db_table = 'pipes_user_organizations'
        ordering = ['name']

    def __str__(self):
        return self.name


class UserProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        verbose_name='User',
        related_name='profile'
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name='Organization',
        related_name='user_profiles'
    )
    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)

    class Meta:
        verbose_name = 'User Profile'
        verbose_name_plural = 'User Profiles'
        db_table = 'pipes_user_profiles'
        ordering = ['user__username']

    def __str__(self):
        if self.organization:
            return f"{self.user.email} ({self.organization.name})"
        return self.user.email


class APIKeyModel(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='api_key',
        verbose_name='User',
    )
    prefix = models.CharField(max_length=12, verbose_name='Prefix')
    key_hash = models.CharField(max_length=64, unique=True, verbose_name='Key Hash')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Created At')
    last_used_at = models.DateTimeField(null=True, blank=True, verbose_name='Last Used At')

    class Meta:
        verbose_name = 'API Key'
        verbose_name_plural = 'API Keys'
        db_table = 'pipes_api_keys'

    def __str__(self):
        return f"{self.prefix}... ({self.user.email})"

    @classmethod
    def generate(cls, user):
        raw_key = "psk-" + secrets.token_urlsafe(30)
        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        cls.objects.filter(user=user).delete()
        api_key = cls.objects.create(
            user=user,
            prefix=raw_key[:12],
            key_hash=key_hash,
        )
        return api_key, raw_key
