from django.apps import AppConfig


class DiagramConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.diagram"

    def ready(self):
        import pipes.diagram.signals  # noqa: F401
        from pipes.diagram.signals import _connect_entity_signal
        _connect_entity_signal()
