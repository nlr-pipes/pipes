from django.contrib import admin
from .models import ValidatorEntry


@admin.register(ValidatorEntry)
class ValidatorEntryAdmin(admin.ModelAdmin):
    list_display = ['family', 'display_name', 'is_builtin', 'version']
    list_filter = ['is_builtin']
