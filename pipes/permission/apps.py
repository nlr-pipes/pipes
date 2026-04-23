from django.apps import AppConfig
from django.db.models.signals import post_migrate
from django.db import connection


class PermissionConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.permission"
