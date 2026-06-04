from django.contrib import admin
from .models import Family, FamilyKind


@admin.register(Family)
class FamilyAdmin(admin.ModelAdmin):
    list_display = ['name', 'display_name', 'validator', 'version']


@admin.register(FamilyKind)
class FamilyKindAdmin(admin.ModelAdmin):
    list_display = ['family', 'kind', 'label', 'label_plural', 'icon']
