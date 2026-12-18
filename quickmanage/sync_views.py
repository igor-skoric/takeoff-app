"""Login-required QuickManage sync trigger (CSRF POST)."""

from __future__ import annotations

from django.contrib import messages
from config.auth import superuser_required
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from .models import SyncState
from .sync_run import format_sync_flash, run_quickmanage_sync


@superuser_required
@require_http_methods(["GET", "POST"])
def quickmanage_sync(request: HttpRequest) -> HttpResponse:
    """
    GET: confirm page with last sync times.
    POST: run upsert sync, flash counts, redirect to analytics (or ?next=).
    """
    next_url = (
        request.POST.get("next")
        or request.GET.get("next")
        or reverse("dispatcher-analytics")
    )
    if (
        not next_url.startswith("/")
        or next_url.startswith("//")
        or "\\" in next_url
    ):
        next_url = reverse("dispatcher-analytics")

    sync_states = (
        SyncState.objects.select_related("company")
        .order_by("company__slug")
    )

    if request.method == "POST":
        try:
            result = run_quickmanage_sync()
        except Exception as exc:  # noqa: BLE001
            messages.error(
                request,
                f"Sync failed: {type(exc).__name__}: {exc}"[:500],
            )
            return HttpResponseRedirect(next_url)

        flash = format_sync_flash(result)
        if result.get("ok"):
            messages.success(request, flash)
        else:
            messages.warning(request, flash)
            for err in (result.get("errors") or [])[:5]:
                messages.error(request, err[:400])
        # Stash brief result in session for optional detail on next page
        request.session["last_qm_sync"] = {
            "totals": result.get("totals"),
            "mode_trips": result.get("mode_trips"),
            "duration_sec": result.get("duration_sec"),
            "ok": result.get("ok"),
            "error_count": len(result.get("errors") or []),
        }
        return HttpResponseRedirect(next_url)

    return render(
        request,
        "quickmanage/sync.html",
        {
            "sync_states": sync_states,
            "next_url": next_url,
            "nav_entity": "sync",
        },
    )
