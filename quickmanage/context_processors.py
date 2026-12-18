"""Template context for Takeoff pages."""

from __future__ import annotations

from django.db.models import Max
from django.http import HttpRequest

from .models import SyncState


def last_sync(request: HttpRequest) -> dict:
    """Latest successful trip sync across companies (for subtle UI stamps)."""
    latest = SyncState.objects.aggregate(latest=Max("last_successful_sync_at"))["latest"]
    return {"last_sync_at": latest}
