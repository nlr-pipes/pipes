from django.apps import AppConfig


class DocsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.docs"

    def ready(self):
        from pipes.docs import registry
        registry.SCHEMA_REGISTRY.update(registry.build_schema_registry())
