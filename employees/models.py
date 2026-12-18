"""Placeholder models for future employee / HR features."""

from __future__ import annotations

from django.db import models


class Employee(models.Model):
    """Minimal stub; expand when employee workflows are scoped."""

    # Intentionally sparse — registered so migrations/admin can grow later.
    external_id = models.CharField(
        max_length=64,
        blank=True,
        default="",
        help_text="Optional id from an external HR/TMS system.",
    )
    display_name = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_name", "id"]

    def __str__(self) -> str:
        return self.display_name or f"Employee #{self.pk}"
