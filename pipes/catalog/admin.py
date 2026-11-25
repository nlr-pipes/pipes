from django.contrib import admin
from .models import CatalogItem, Catalog, CatalogGroup, CatalogUngroupedScope


@admin.register(CatalogItem)
class CatalogItemAdmin(admin.ModelAdmin):
    list_display = ['id', 'catalog', 'entity', 'group', 'status', 'approved_public', 'archived',
                    'created_at']
    list_filter = ['status', 'archived', 'catalog', 'entity__kind']
    raw_id_fields = ['entity', 'catalog', 'group', 'created_by']


@admin.register(Catalog)
class CatalogAdmin(admin.ModelAdmin):
    list_display = ['id', 'name', 'is_public', 'created_by', 'created_at']
    list_filter = ['is_public']


@admin.register(CatalogGroup)
class CatalogGroupAdmin(admin.ModelAdmin):
    list_display = ['id', 'catalog', 'name', 'order']
    list_filter = ['catalog']


@admin.register(CatalogUngroupedScope)
class CatalogUngroupedScopeAdmin(admin.ModelAdmin):
    list_display = ['id', 'catalog']
    list_filter = ['catalog']
