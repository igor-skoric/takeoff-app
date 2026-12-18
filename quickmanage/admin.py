from django.contrib import admin

from .models import (
    Customer,
    Driver,
    EntitySyncState,
    QMUser,
    QuickManageCompany,
    SyncState,
    Trailer,
    Trip,
    Truck,
)


@admin.register(QuickManageCompany)
class QuickManageCompanyAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "slug",
        "is_active",
        "env_keys",
        "oauth_from_env",
        "updated_at",
    )
    list_filter = ("is_active",)
    search_fields = ("name", "slug")
    readonly_fields = ("created_at", "updated_at", "env_hint")

    @admin.display(description="env keys")
    def env_keys(self, obj: QuickManageCompany) -> str:
        return f"{obj.env_client_id_key} / {obj.env_client_secret_key}"

    @admin.display(boolean=True, description="oauth in .env")
    def oauth_from_env(self, obj: QuickManageCompany) -> bool:
        return obj.has_oauth_credentials

    @admin.display(description="Credentials")
    def env_hint(self, obj: QuickManageCompany) -> str:
        return f"{obj.env_client_id_key}= / {obj.env_client_secret_key}="


@admin.register(Trip)
class TripAdmin(admin.ModelAdmin):
    list_display = (
        "company",
        "trip_num",
        "status",
        "hauling_rate",
        "total_distance",
        "booked_by_display",
        "schedule_date",
        "first_pickup_local_date",
    )
    list_filter = ("company", "status")
    search_fields = ("qm_trip_id", "ref_number", "booked_by_id")
    raw_id_fields = ("company", "booked_by_user")


@admin.register(QMUser)
class QMUserAdmin(admin.ModelAdmin):
    list_display = ("company", "first_name", "last_name", "role", "status", "qm_id")
    list_filter = ("company", "role", "status")
    search_fields = ("qm_id", "first_name", "last_name", "email")


@admin.register(Driver)
class DriverAdmin(admin.ModelAdmin):
    list_display = ("company", "number", "first_name", "last_name", "status")
    list_filter = ("company", "status")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("company", "company_name", "mc_number", "status")
    list_filter = ("company", "status")


@admin.register(Truck)
class TruckAdmin(admin.ModelAdmin):
    list_display = ("company", "unit_number", "plate_number", "status")
    list_filter = ("company", "status")


@admin.register(Trailer)
class TrailerAdmin(admin.ModelAdmin):
    list_display = ("company", "unit_number", "plate_number", "status")
    list_filter = ("company", "status")


@admin.register(SyncState)
class SyncStateAdmin(admin.ModelAdmin):
    list_display = ("company", "last_successful_sync_at", "last_imported_count")


@admin.register(EntitySyncState)
class EntitySyncStateAdmin(admin.ModelAdmin):
    list_display = ("company", "entity", "last_successful_sync_at", "last_imported_count")
