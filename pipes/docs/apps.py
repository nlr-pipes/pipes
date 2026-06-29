from django.apps import AppConfig


class DocsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pipes.docs"

    def ready(self):
        from pipes.docs import schema_registry
        schema_registry.SCHEMA_REGISTRY.update(schema_registry.build_schema_registry())
