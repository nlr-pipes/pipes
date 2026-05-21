from django.apps import AppConfig


class ConfigsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.configs"

    def ready(self):
        import pipes.configs.signals  # noqa: F401
        from pipes.configs.signals import _connect_entity_signal
        _connect_entity_signal()
