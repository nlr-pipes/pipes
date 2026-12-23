from .base import *

DEBUG = False

# HOSTS
# Comma-separated; spaces around a name are ignored.
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(",") if h.strip()]

WAGTAILADMIN_BASE_URL = os.environ.get("WAGTAILADMIN_BASE_URL")

# STATIC
# ------------------------
STATIC_ROOT = "/static"

# MEDIA — S3
# ------------------------------------------------------------------------------
AWS_STORAGE_BUCKET_NAME = os.environ.get("AWS_STORAGE_BUCKET_NAME")
AWS_S3_FILE_OVERWRITE = False
STORAGES["default"]["BACKEND"] = "storages.backends.s3boto3.S3Boto3Storage"
# Catalog logos: the bucket stays private; the app reads each object and serves it at /logos/<name>
# (pipes.common.views.LogoFileView), so the URLs are permanent and unsigned.
STORAGES["catalog_logos"] = {
    "BACKEND": "pipes.common.helpers.storage.AppServedS3Storage",
    "OPTIONS": {
        "location": "catalog-logos",
        "file_overwrite": False,
    },
}

# Email
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL")


# Security
# ------------------------------------------------------------------------------
# CSRF
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]
CSRF_COOKIE_HTTPONLY = True

# X-XSS-Protection
SECURE_BROWSER_XSS_FILTER = True

# SECURE EXPECT CT
SECURE_EXPECT_CT = True
SECURE_EXPECT_CT_ENFORCE = True
SECURE_EXPECT_CT_MAX_AGE = 63072000
SECURE_EXPECT_CT_REPORT_URI = None

# https://docs.djangoproject.com/en/dev/ref/settings/#secure-proxy-ssl-header
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-ssl-redirect
SECURE_SSL_REDIRECT = os.environ.get("DJANGO_SECURE_SSL_REDIRECT", "1") == "1"
# Exempt paths from SSL redirect (comma-separated regex patterns)
# ALB and container health checks send HTTP - they must not be redirected to HTTPS
_exempt = os.environ.get("SECURE_REDIRECT_EXEMPT", "")
SECURE_REDIRECT_EXEMPT = [p.strip() for p in _exempt.split(",") if p.strip()] if _exempt else []
# https://docs.djangoproject.com/en/dev/ref/settings/#session-cookie-secure
SESSION_COOKIE_SECURE = True
# https://docs.djangoproject.com/en/dev/ref/settings/#csrf-cookie-secure
CSRF_COOKIE_SECURE = True
# https://docs.djangoproject.com/en/dev/topics/security/#ssl-https
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-hsts-seconds
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "63072000"))
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-hsts-include-subdomains
SECURE_HSTS_INCLUDE_SUBDOMAINS = os.environ.get("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", "1") == "1"
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-hsts-preload
SECURE_HSTS_PRELOAD = os.environ.get("DJANGO_SECURE_HSTS_PRELOAD", "1") == "1"
# https://docs.djangoproject.com/en/dev/ref/middleware/#x-content-type-options-nosniff
SECURE_CONTENT_TYPE_NOSNIFF = os.environ.get("DJANGO_SECURE_CONTENT_TYPE_NOSNIFF", "1") == "1"


# ManifestStaticFilesStorage is recommended in production, to prevent
# outdated JavaScript / CSS assets being served from cache
# (e.g. after a Wagtail upgrade).
# See https://docs.djangoproject.com/en/5.2/ref/contrib/staticfiles/#manifeststaticfilesstorage
STORAGES["staticfiles"]["BACKEND"] = "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"

# Set a secure Cross-Origin-Opener-Policy for production
# See https://docs.djangoproject.com/en/stable/ref/settings/#secure-cross-origin-opener-policy
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
