from django.apps import AppConfig


class DiagramBuilderConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.diagrambuilder"

    def ready(self):
        import pipes.diagrambuilder.signals  # noqa: F401
