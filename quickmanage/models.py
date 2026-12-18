"""QuickManage company registry + imported trip / sync state."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from .companies import (
    env_client_id_key,
    env_client_secret_key,
    normalize_company_slug,
    read_company_env_credentials,
)


class QuickManageCompany(models.Model):
    """One QuickManage company / tenant.

    Credentials are NOT stored here. Put them in ``.env`` as::

        QM_<SLUG>_CLIENT_ID=...
        QM_<SLUG>_CLIENT_SECRET=...

    where ``<SLUG>`` is the uppercase company code (e.g. DRIVEGNS).
    """

    name = models.CharField(max_length=200, help_text="Display name for this company.")
    slug = models.SlugField(
        max_length=80,
        unique=True,
        allow_unicode=False,
        help_text="UPPERCASE company code (e.g. DRIVEGNS). Maps to QM_<SLUG>_* env keys.",
    )
    base_url = models.URLField(
        max_length=255,
        blank=True,
        default="",
        help_text=(
            "Optional per-company API base. Empty → use QUICKMANAGE_BASE_URL "
            "from settings (.env)."
        ),
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Inactive companies are ignored by the client helpers.",
    )
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "QuickManage company"
        verbose_name_plural = "QuickManage companies"
        ordering = ["slug"]

    def __str__(self) -> str:
        status = "active" if self.is_active else "inactive"
        return f"{self.name} ({self.slug}, {status})"

    def clean(self) -> None:
        super().clean()
        self.slug = normalize_company_slug(self.slug)
        if not self.slug:
            raise ValidationError({"slug": "Slug is required (UPPERCASE company code)."})

    def save(self, *args, **kwargs) -> None:
        self.slug = normalize_company_slug(self.slug)
        super().save(*args, **kwargs)

    @property
    def effective_base_url(self) -> str:
        override = (self.base_url or "").strip().rstrip("/")
        if override:
            return override
        return (getattr(settings, "QUICKMANAGE_BASE_URL", "") or "").rstrip("/")

    @property
    def env_client_id_key(self) -> str:
        return env_client_id_key(self.slug)

    @property
    def env_client_secret_key(self) -> str:
        return env_client_secret_key(self.slug)

    def read_env_credentials(self) -> tuple[str, str]:
        return read_company_env_credentials(self.slug)

    @property
    def has_oauth_credentials(self) -> bool:
        client_id, client_secret = self.read_env_credentials()
        return bool(client_id and client_secret)

    @property
    def has_any_auth(self) -> bool:
        return self.has_oauth_credentials

    @classmethod
    def get_active(cls, slug: str) -> QuickManageCompany:
        """Load an active company by slug (case-insensitive → UPPER)."""
        return cls.objects.get(slug=normalize_company_slug(slug), is_active=True)


class Trip(models.Model):
    """Imported QuickManage trip (dispatcher-stat oriented fields)."""

    company = models.ForeignKey(
        QuickManageCompany,
        on_delete=models.CASCADE,
        related_name="trips",
    )
    qm_trip_id = models.CharField(max_length=64, help_text="QuickManage trip UUID.")
    trip_num = models.BigIntegerField(null=True, blank=True)
    ref_number = models.CharField(max_length=128, blank=True, default="")
    status = models.CharField(max_length=64, blank=True, default="")
    shipment_type = models.CharField(max_length=64, blank=True, default="")
    customer_id = models.CharField(max_length=64, blank=True, default="")
    customer_name = models.CharField(max_length=255, blank=True, default="")

    hauling_rate = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    accessorials_total = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    assignees_rate = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    service_fee = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    accessorials_service_fee = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )

    total_distance = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Sum of stops[].distance",
    )
    total_deadhead = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Sum of stops[].deadhead",
    )
    stops_count = models.PositiveIntegerField(default=0)
    assigned_truck_ids = models.JSONField(
        default=list,
        blank=True,
        help_text="Distinct non-nil stops[].assigned_truck.id values on this trip.",
    )
    assigned_driver_ids = models.JSONField(
        default=list,
        blank=True,
        help_text="Distinct non-nil stops[].assigned_drivers[].id values on this trip.",
    )

    booked_by_user = models.ForeignKey(
        "QMUser",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="booked_trips",
        help_text="Linked QM user (dispatcher) when users are imported.",
    )
    booked_by_id = models.CharField(
        max_length=64, blank=True, default="", help_text="QM user UUID from trip payload."
    )
    booked_by_first_name = models.CharField(max_length=128, blank=True, default="")
    booked_by_last_name = models.CharField(max_length=128, blank=True, default="")

    schedule_date = models.DateTimeField(null=True, blank=True)
    delivery_date = models.DateTimeField(null=True, blank=True)
    qm_created_at = models.DateTimeField(null=True, blank=True)
    first_pickup_local_date = models.DateField(
        null=True,
        blank=True,
        help_text="Local date of the first pickup stop appointment.",
    )

    raw = models.JSONField(
        null=True,
        blank=True,
        help_text="Optional raw trip payload for first-pass validation.",
    )
    imported_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-schedule_date", "-trip_num"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "qm_trip_id"],
                name="uniq_trip_company_qm_trip_id",
            )
        ]
        indexes = [
            models.Index(fields=["company", "status"]),
            models.Index(fields=["company", "booked_by_id"]),
            models.Index(fields=["company", "schedule_date"]),
            models.Index(fields=["first_pickup_local_date"]),
        ]

    def __str__(self) -> str:
        return f"{self.company.slug} trip {self.trip_num or self.qm_trip_id}"

    @property
    def booked_by_display(self) -> str:
        if self.booked_by_user_id:
            return str(self.booked_by_user)
        name = f"{self.booked_by_first_name} {self.booked_by_last_name}".strip()
        return name or self.booked_by_id or ""

    @property
    def gross(self):
        """Per-trip linehaul (hauling_rate). Dispatcher analytics Gross is QM-UI aggregate."""
        from decimal import Decimal

        if self.hauling_rate is not None:
            return self.hauling_rate
        return Decimal("0")

    @property
    def rpm(self):
        """Revenue per mile = gross / total_distance (None if no miles)."""
        from decimal import Decimal

        miles = self.total_distance
        if miles is None or miles <= 0:
            return None
        return (self.gross / miles).quantize(Decimal("0.01"))


class QMUser(models.Model):
    """Imported QuickManage user (often the trip booked_by / dispatcher)."""

    company = models.ForeignKey(
        QuickManageCompany, on_delete=models.CASCADE, related_name="qm_users"
    )
    qm_id = models.CharField(max_length=64)
    first_name = models.CharField(max_length=128, blank=True, default="")
    last_name = models.CharField(max_length=128, blank=True, default="")
    email = models.CharField(max_length=255, blank=True, default="")
    phone_number = models.CharField(max_length=64, blank=True, default="")
    status = models.CharField(max_length=64, blank=True, default="")
    role = models.CharField(max_length=64, blank=True, default="")
    qm_created_at = models.DateTimeField(null=True, blank=True)
    raw = models.JSONField(null=True, blank=True)
    imported_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "QM user"
        verbose_name_plural = "QM users"
        constraints = [
            models.UniqueConstraint(
                fields=["company", "qm_id"], name="uniq_qmuser_company_qm_id"
            )
        ]

    def __str__(self) -> str:
        name = f"{self.first_name} {self.last_name}".strip()
        return name or self.qm_id


class Driver(models.Model):
    company = models.ForeignKey(
        QuickManageCompany, on_delete=models.CASCADE, related_name="drivers"
    )
    qm_id = models.CharField(max_length=64)
    number = models.BigIntegerField(null=True, blank=True)
    first_name = models.CharField(max_length=128, blank=True, default="")
    middle_name = models.CharField(max_length=128, blank=True, default="")
    last_name = models.CharField(max_length=128, blank=True, default="")
    email = models.CharField(max_length=255, blank=True, default="")
    phone = models.CharField(max_length=64, blank=True, default="")
    status = models.CharField(max_length=64, blank=True, default="")
    hired_date = models.DateTimeField(null=True, blank=True)
    terminated_date = models.DateTimeField(null=True, blank=True)
    raw = models.JSONField(null=True, blank=True)
    imported_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "qm_id"], name="uniq_driver_company_qm_id"
            )
        ]

    def __str__(self) -> str:
        name = f"{self.first_name} {self.last_name}".strip()
        return name or str(self.number or self.qm_id)


class Customer(models.Model):
    company = models.ForeignKey(
        QuickManageCompany, on_delete=models.CASCADE, related_name="customers"
    )
    qm_id = models.CharField(max_length=64)
    company_name = models.CharField(max_length=255, blank=True, default="")
    mc_number = models.CharField(max_length=64, blank=True, default="")
    customer_type = models.CharField(max_length=64, blank=True, default="")
    status = models.CharField(max_length=64, blank=True, default="")
    raw = models.JSONField(null=True, blank=True)
    imported_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "qm_id"], name="uniq_customer_company_qm_id"
            )
        ]

    def __str__(self) -> str:
        return self.company_name or self.qm_id


class Truck(models.Model):
    company = models.ForeignKey(
        QuickManageCompany, on_delete=models.CASCADE, related_name="trucks"
    )
    qm_id = models.CharField(max_length=64)
    unit_number = models.CharField(max_length=64, blank=True, default="")
    vin = models.CharField(max_length=64, blank=True, default="")
    plate_number = models.CharField(max_length=64, blank=True, default="")
    status = models.CharField(max_length=64, blank=True, default="")
    raw = models.JSONField(null=True, blank=True)
    imported_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "qm_id"], name="uniq_truck_company_qm_id"
            )
        ]

    def __str__(self) -> str:
        return self.unit_number or self.qm_id


class Trailer(models.Model):
    company = models.ForeignKey(
        QuickManageCompany, on_delete=models.CASCADE, related_name="trailers"
    )
    qm_id = models.CharField(max_length=64)
    unit_number = models.CharField(max_length=64, blank=True, default="")
    vin = models.CharField(max_length=64, blank=True, default="")
    plate_number = models.CharField(max_length=64, blank=True, default="")
    status = models.CharField(max_length=64, blank=True, default="")
    raw = models.JSONField(null=True, blank=True)
    imported_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "qm_id"], name="uniq_trailer_company_qm_id"
            )
        ]

    def __str__(self) -> str:
        return self.unit_number or self.qm_id


class SyncState(models.Model):
    """Per-company trip sync bookmark / status."""

    company = models.OneToOneField(
        QuickManageCompany,
        on_delete=models.CASCADE,
        related_name="sync_state",
    )
    last_successful_sync_at = models.DateTimeField(null=True, blank=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")
    last_imported_count = models.PositiveIntegerField(default=0)
    last_filter_note = models.CharField(max_length=255, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Sync state"
        verbose_name_plural = "Sync states"

    def __str__(self) -> str:
        when = self.last_successful_sync_at or "never"
        return f"{self.company.slug} sync ({when})"


class EntitySyncState(models.Model):
    """Per-company sync bookmark for non-trip entities."""

    company = models.ForeignKey(
        QuickManageCompany,
        on_delete=models.CASCADE,
        related_name="entity_sync_states",
    )
    entity = models.CharField(max_length=32)
    last_successful_sync_at = models.DateTimeField(null=True, blank=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")
    last_imported_count = models.PositiveIntegerField(default=0)
    last_filter_note = models.CharField(max_length=255, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "entity"], name="uniq_entity_sync_company_entity"
            )
        ]

    def __str__(self) -> str:
        return f"{self.company.slug} {self.entity} sync"
