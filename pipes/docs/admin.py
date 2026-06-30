from django.contrib import admin
from .models import ViewSideDocBinding


@admin.register(ViewSideDocBinding)
class ViewSideDocBindingAdmin(admin.ModelAdmin):
    list_display = ('view_name', 'page')
    search_fields = ('view_name',)
