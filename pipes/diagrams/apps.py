from django.apps import AppConfig


class DiagramsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.diagrams"

    def ready(self):
        import pipes.diagrams.signals  # noqa: F401
        from pipes.diagrams.signals import _connect_entity_signal
        _connect_entity_signal()
