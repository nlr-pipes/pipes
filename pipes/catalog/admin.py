from django.contrib import admin
from .models import CatalogItem, Catalog, CatalogGroup, CatalogUngroupedScope


@admin.register(CatalogItem)
class CatalogItemAdmin(admin.ModelAdmin):
    list_display = ['id', 'entity', 'entity_version', 'created_by', 'created_at']
    list_filter = ['entity__kind', 'entity__family']
    raw_id_fields = ['entity', 'entity_version', 'created_by']


@admin.register(Catalog)
class CatalogAdmin(admin.ModelAdmin):
    list_display = ['id', 'name', 'is_public', 'created_by', 'created_at']
    list_filter = ['is_public']
    filter_horizontal = ['items']


@admin.register(CatalogGroup)
class CatalogGroupAdmin(admin.ModelAdmin):
    list_display = ['id', 'catalog', 'name', 'order']
    list_filter = ['catalog']
    filter_horizontal = ['items']


@admin.register(CatalogUngroupedScope)
class CatalogUngroupedScopeAdmin(admin.ModelAdmin):
    list_display = ['id', 'catalog']
    list_filter = ['catalog']
