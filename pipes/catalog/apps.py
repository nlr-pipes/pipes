from django.apps import AppConfig


class CatalogConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.catalog"

    def ready(self):
        import pipes.catalog.signals  # noqa: F401
