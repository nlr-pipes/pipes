from django.contrib import admin

from .models import Entity, EntityRelationship, EntityVersion


@admin.register(Entity)
class EntityAdmin(admin.ModelAdmin):
    list_display = ['id', 'family', 'kind', 'name', 'is_active', 'is_public', 'created_at', 'created_by']
    list_filter = ['family', 'kind', 'is_active', 'is_public']
    search_fields = ['name', 'family', 'kind']
    readonly_fields = ['created_at', 'created_by']


@admin.register(EntityVersion)
class EntityVersionAdmin(admin.ModelAdmin):
    list_display = ['id', 'entity', 'version', 'schema_version', 'is_current', 'created_at']
    list_filter = ['is_current', 'schema_version']
    search_fields = ['entity__name']
    readonly_fields = ['created_at', 'created_by', 'is_current']


@admin.register(EntityRelationship)
class EntityRelationshipAdmin(admin.ModelAdmin):
    list_display = ['id', 'source', 'target', 'label', 'created_at']
    search_fields = ['source__name', 'target__name', 'label']
    readonly_fields = ['created_at', 'created_by']
