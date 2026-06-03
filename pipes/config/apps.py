from django.apps import AppConfig


class ConfigConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.config"

    def ready(self):
        import pipes.config.signals  # noqa: F401
        from pipes.config.signals import _connect_entity_signal
        _connect_entity_signal()
