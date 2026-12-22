import socket
import sys

from .base import *

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True

# Debug Toolbar settings — only when not running tests
if "test" not in sys.argv:
    INSTALLED_APPS.append("debug_toolbar")
    MIDDLEWARE.insert(0, "debug_toolbar.middleware.DebugToolbarMiddleware")

    # Simple INTERNAL_IPS for Docker - allow all private ranges
    INTERNAL_IPS = [
        "127.0.0.1",
        "localhost",
    ]

    # For Docker development - show toolbar always
    DEBUG_TOOLBAR_CONFIG = {
        "SHOW_TOOLBAR_CALLBACK": lambda request: DEBUG,
        "IS_RUNNING_TESTS": False,
    }


# SECURITY WARNING: define the correct hosts in production!
ALLOWED_HOSTS = ["*"]

# Email settings - during development, save each email as an .eml file in
# `local-emails/` (git-ignored; open it in Outlook) and log one line per email,
# never the email content. During tests, use the in-memory backend so
# mail.outbox is populated.
if "test" in sys.argv:
    EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    # Tests assume everyone is emailed (the prod rule); tests of the other environments
    # override this (ADR 0044).
    PIPES_ENVIRONMENT = "prod"
else:
    EMAIL_BACKEND = "pipes.notification.backends.LocalFileEmailBackend"
    EMAIL_FILE_PATH = os.path.join(BASE_DIR, "local-emails")
    LOGGING["loggers"]["pipes.notification"] = {
        "handlers": ["console"],
        "level": "INFO",
        "propagate": False,
    }


# Base URL to use when referring to full URLs within the Wagtail admin backend -
# e.g. in notification emails. Don't include '/admin' or a trailing slash
WAGTAILADMIN_BASE_URL = "http://127.0.0.1:8000"


# Disable Cross-Origin-Opener-Policy header for development
# See https://docs.djangoproject.com/en/stable/ref/settings/#secure-cross-origin-opener-policy
SECURE_CROSS_ORIGIN_OPENER_POLICY = None

# Use plain (non-manifest) static storage locally so static file edits are served
# immediately without needing to re-run collectstatic or restart the server.
STORAGES["default"]["BACKEND"] = "django.core.files.storage.FileSystemStorage"
STORAGES["staticfiles"]["BACKEND"] = "django.contrib.staticfiles.storage.StaticFilesStorage"

# Disable the cached template loader so HTML/template edits are visible on the
# next browser refresh without a server restart.
TEMPLATES[0]["APP_DIRS"] = False
TEMPLATES[0]["OPTIONS"]["loaders"] = [
    "django.template.loaders.filesystem.Loader",
    "django.template.loaders.app_directories.Loader",
]
