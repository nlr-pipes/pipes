from django.contrib import admin
from .models import FamilyValidator


@admin.register(FamilyValidator)
class FamilyValidatorAdmin(admin.ModelAdmin):
    list_display = ['family', 'display_name', 'is_builtin', 'version']
    list_filter = ['is_builtin']
