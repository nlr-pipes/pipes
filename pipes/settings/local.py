import socket

from .base import *

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True

# Debug Toolbar settings
INSTALLED_APPS.append("debug_toolbar")

MIDDLEWARE.insert(0, "debug_toolbar.middleware.DebugToolbarMiddleware")

# Simple INTERNAL_IPS for Docker - allow all private ranges
INTERNAL_IPS = [
    "127.0.0.1",
    "localhost",
]
# for i in range(256):
#     INTERNAL_IPS.append(f"172.17.0.{i}")
#     INTERNAL_IPS.append(f"172.18.0.{i}")

# For Docker development - show toolbar always
DEBUG_TOOLBAR_CONFIG = {
    "SHOW_TOOLBAR_CALLBACK": lambda request: DEBUG,
    "IS_RUNNING_TESTS": False,
}


# SECURITY WARNING: define the correct hosts in production!
ALLOWED_HOSTS = ["*"]

# Email settings - during development, send emails to the console
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"


# Base URL to use when referring to full URLs within the Wagtail admin backend -
# e.g. in notification emails. Don't include '/admin' or a trailing slash
WAGTAILADMIN_BASE_URL = "http://127.0.0.1:8000"


# Disable Cross-Origin-Opener-Policy header for development
# See https://docs.djangoproject.com/en/stable/ref/settings/#secure-cross-origin-opener-policy
SECURE_CROSS_ORIGIN_OPENER_POLICY = None
