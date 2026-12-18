"""Login-protected HTML views for imported trips."""

from __future__ import annotations

from config.auth import superuser_required
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from .companies import normalize_company_slug
from .models import QuickManageCompany, Trip


@superuser_required
@require_GET
def trip_list(request: HttpRequest) -> HttpResponse:
    """Paginated trip table for comparing with QuickManage UI."""
    company_slug = normalize_company_slug(request.GET.get("company") or "")
    status_filter = (request.GET.get("status") or "").strip()

    qs = (
        Trip.objects.select_related("company")
        .all()
        .order_by("-schedule_date", "-trip_num", "id")
    )
    if company_slug:
        qs = qs.filter(company__slug=company_slug)
    if status_filter:
        qs = qs.filter(status=status_filter)

    paginator = Paginator(qs, 50)
    page_obj = paginator.get_page(request.GET.get("page"))

    companies = QuickManageCompany.objects.filter(is_active=True).order_by("slug")
    statuses = (
        Trip.objects.exclude(status="")
        .order_by("status")
        .values_list("status", flat=True)
        .distinct()
    )

    params = []
    if company_slug:
        params.append(f"company={company_slug}")
    if status_filter:
        params.append(f"status={status_filter}")
    querystring = "&".join(params)

    return render(
        request,
        "quickmanage/trip_list.html",
        {
            "page_obj": page_obj,
            "companies": companies,
            "company_slug": company_slug,
            "status_filter": status_filter,
            "statuses": list(statuses),
            "querystring": querystring,
        },
    )


@superuser_required
@require_GET
def home(request: HttpRequest) -> HttpResponse:
    """Simple landing that points to the trips table."""
    return render(
        request,
        "quickmanage/home.html",
        {
            "trips_url": reverse("trip-list"),
            "status_url": reverse("quickmanage-status"),
        },
    )
