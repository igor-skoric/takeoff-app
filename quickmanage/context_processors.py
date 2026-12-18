"""Template context for Takeoff pages."""

from __future__ import annotations

from django.db.models import Max
from django.http import HttpRequest

from .models import SyncState


def latest_successful_sync_at():
    """Latest successful trip sync timestamp across companies, or None."""
    return SyncState.objects.aggregate(latest=Max("last_successful_sync_at"))["latest"]


def sync_stamp_value(latest=None) -> str:
    """Stable stamp string for TV reload-on-sync checks."""
    if latest is None:
        latest = latest_successful_sync_at()
    return latest.isoformat() if latest else ""


def last_sync(request: HttpRequest) -> dict:
    """Latest successful trip sync across companies (for subtle UI stamps)."""
    latest = latest_successful_sync_at()
    return {"last_sync_at": latest, "last_sync_stamp": sync_stamp_value(latest)}
