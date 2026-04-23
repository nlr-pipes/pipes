import re
from django.contrib.auth.models import User
from django.db import models

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX


class Organization(BaseModel):
    PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.ORGANIZATION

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
        db_table = 'pipes_organizations'
        ordering = ['name']

    def __str__(self):
        return self.name


class Account(BaseModel):
    PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.ACCOUNT

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        verbose_name='User',
        related_name='account'
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name='Organization',
        related_name='accounts'
    )
    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)

    class Meta:
        verbose_name = 'Account'
        verbose_name_plural = 'Accounts'
        db_table = 'pipes_accounts'
        ordering = ['user__username']

    def __str__(self):
        if self.organization:
            return f"{self.user.username} ({self.organization.name})"
        return self.user.username
