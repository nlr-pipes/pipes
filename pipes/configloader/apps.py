from django.apps import AppConfig


class ConfigLoaderConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.configloader"

    def ready(self):
        import pipes.configloader.signals  # noqa: F401
