from django.contrib import admin

from .models import Employee


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("id", "display_name", "external_id", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("display_name", "external_id")
