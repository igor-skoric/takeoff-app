"""Login-protected browse + dispatcher analytics views."""

from __future__ import annotations

from config.auth import superuser_required
from django.core.paginator import Paginator
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from .companies import normalize_company_slug
from .import_entities import (
    DISPATCHER_MATCH_RULE,
    PERIOD_CHOICES,
    apply_trip_period_filter,
    dispatcher_stats,
    resolve_analytics_period,
)
from .models import (
    Customer,
    Driver,
    QMUser,
    QuickManageCompany,
    Trailer,
    Trip,
    Truck,
)

ENTITY_BROWSE = {
    "users": (QMUser, ("qm_id", "first_name", "last_name", "role", "status", "email")),
    "drivers": (Driver, ("qm_id", "number", "first_name", "last_name", "status", "phone")),
    "customers": (Customer, ("qm_id", "company_name", "mc_number", "customer_type", "status")),
    "trucks": (Truck, ("qm_id", "unit_number", "vin", "plate_number", "status")),
    "trailers": (Trailer, ("qm_id", "unit_number", "vin", "plate_number", "status")),
}


def _companies():
    return QuickManageCompany.objects.filter(is_active=True).order_by("slug")


@superuser_required
@require_GET
def entity_list(request: HttpRequest, entity: str) -> HttpResponse:
    entity = entity.lower()
    if entity not in ENTITY_BROWSE:
        return HttpResponse("Unknown entity", status=404)
    model, columns = ENTITY_BROWSE[entity]
    company_slug = normalize_company_slug(request.GET.get("company") or "")
    qs = model.objects.select_related("company").all()
    if company_slug:
        qs = qs.filter(company__slug=company_slug)
    qs = qs.order_by("id")
    page_obj = Paginator(qs, 50).get_page(request.GET.get("page"))
    rows = []
    for obj in page_obj.object_list:
        rows.append(
            {
                "company_slug": obj.company.slug,
                "values": [getattr(obj, col, None) for col in columns],
            }
        )
    params = []
    if company_slug:
        params.append(f"company={company_slug}")
    return render(
        request,
        "quickmanage/entity_list.html",
        {
            "entity": entity,
            "columns": columns,
            "page_obj": page_obj,
            "rows": rows,
            "companies": _companies(),
            "company_slug": company_slug,
            "querystring": "&".join(params),
            "nav_entity": entity,
        },
    )


_SORT_KEYS = {
    "gross": "gross",
    "assignees": "assignees_rate",
    "assignees_rate": "assignees_rate",
    "magic": "magic",
    "rpm": "rpm",
    "miles": "miles",
    "loaded": "loaded_miles",
    "loaded_miles": "loaded_miles",
    "empty": "empty_miles",
    "empty_miles": "empty_miles",
    "trips": "trip_count",
    "trip_count": "trip_count",
    "name": "name",
}


def _dispatcher_querystring(
    *,
    company_slug: str = "",
    sort: str = "gross",
    direction: str = "desc",
    q: str = "",
    show_breakdown: bool = True,
    period: str = "all",
    date_from_str: str = "",
    date_to_str: str = "",
) -> str:
    """Build analytics querystring (omit defaults: sort=gross&dir=desc, period=all)."""
    from urllib.parse import urlencode

    params: dict[str, str] = {}
    if company_slug:
        params["company"] = company_slug
    if sort and sort != "gross":
        params["sort"] = sort
    if direction and direction != "desc":
        params["dir"] = direction
        if sort == "gross":
            params["sort"] = "gross"
    if q:
        params["q"] = q
    if not show_breakdown:
        params["breakdown"] = "0"
    if period and period != "all":
        params["period"] = period
    if period == "custom":
        if date_from_str:
            params["from"] = date_from_str
        if date_to_str:
            params["to"] = date_to_str
    return urlencode(params)


@superuser_required
@require_GET
def dispatcher_analytics(request: HttpRequest) -> HttpResponse:
    raw = (request.GET.get("company") or "").strip()
    period_raw = (request.GET.get("period") or "all").strip()
    from_raw = request.GET.get("from") or request.GET.get("date_from")
    to_raw = request.GET.get("to") or request.GET.get("date_to")
    # If from/to posted while period left on all, treat as custom.
    if period_raw in {"", "all"} and (from_raw or to_raw):
        period_raw = "custom"
    period_info = resolve_analytics_period(period_raw, from_raw, to_raw)
    date_from = period_info["date_from"]
    date_to = period_info["date_to"]
    period = period_info["period"]

    # Default: all companies. Explicit slug filters; ALL / * / empty = unified.
    if not raw or raw.upper() in {"ALL", "*"}:
        company_slug = ""
        company = None
        _company, rows = dispatcher_stats(
            None, date_from=date_from, date_to=date_to
        )
        trip_qs = Trip.objects.all()
    else:
        company_slug = normalize_company_slug(raw)
        company = get_object_or_404(
            QuickManageCompany, slug=company_slug, is_active=True
        )
        _company, rows = dispatcher_stats(
            company, date_from=date_from, date_to=date_to
        )
        trip_qs = Trip.objects.filter(company=company)

    trip_qs = apply_trip_period_filter(trip_qs, date_from, date_to)

    show_breakdown = (request.GET.get("breakdown") or "1").lower() not in {
        "0",
        "false",
        "no",
    }

    q = (request.GET.get("q") or "").strip()
    if q:
        q_lower = q.lower()
        rows = [
            r
            for r in rows
            if q_lower in (r.get("name") or "").lower()
            or q_lower in (r.get("email") or "").lower()
        ]

    sort_raw = (request.GET.get("sort") or "gross").strip().lower()
    sort = sort_raw if sort_raw in _SORT_KEYS else "gross"
    sort_field = _SORT_KEYS[sort]
    if sort_field == "trip_count":
        sort_param = "trips"
    elif sort_field == "assignees_rate":
        sort_param = "assignees"
    elif sort_field == "magic":
        sort_param = "magic"
    elif sort_field == "loaded_miles":
        sort_param = "loaded"
    elif sort_field == "empty_miles":
        sort_param = "empty"
    else:
        sort_param = sort
    direction = (request.GET.get("dir") or "desc").strip().lower()
    if direction not in {"asc", "desc"}:
        direction = "desc"
    reverse = direction == "desc"

    def sort_key_safe(row: dict):
        val = row.get(sort_field)
        if sort_field == "name":
            return (val or "").lower()
        if val is None:
            return float("-inf") if not reverse else float("inf")
        return val

    rows = sorted(rows, key=sort_key_safe, reverse=reverse)

    def link(**overrides) -> str:
        return _dispatcher_querystring(
            company_slug=overrides.get("company_slug", company_slug),
            sort=overrides.get("sort", sort_param),
            direction=overrides.get("direction", direction),
            q=overrides.get("q", q),
            show_breakdown=overrides.get("show_breakdown", show_breakdown),
            period=overrides.get("period", period),
            date_from_str=overrides.get(
                "date_from_str", period_info["date_from_str"]
            ),
            date_to_str=overrides.get("date_to_str", period_info["date_to_str"]),
        )

    def sort_toggle(field: str) -> str:
        if field == sort_param:
            new_dir = "asc" if direction == "desc" else "desc"
        else:
            new_dir = "asc" if field == "name" else "desc"
        return link(sort=field, direction=new_dir)

    companies = list(_companies())
    company_chips = [{"slug": "", "label": "ALL", "qs": link(company_slug="")}]
    company_chips.extend(
        {"slug": c.slug, "label": c.slug, "qs": link(company_slug=c.slug)}
        for c in companies
    )
    period_chips = [
        {
            "key": key,
            "label": label,
            "qs": link(
                period=key,
                date_from_str=period_info["date_from_str"] if key == "custom" else "",
                date_to_str=period_info["date_to_str"] if key == "custom" else "",
            ),
        }
        for key, label in PERIOD_CHOICES
        if key != "custom"
    ]
    return render(
        request,
        "quickmanage/dispatcher_stats.html",
        {
            "company": company,
            "rows": rows,
            "companies": companies,
            "company_slug": company_slug,
            "nav_entity": "analytics",
            "trip_total": trip_qs.count(),
            "match_rule": DISPATCHER_MATCH_RULE,
            "show_breakdown": show_breakdown,
            "unified": company is None,
            "q": q,
            "sort": sort_param,
            "direction": direction,
            "querystring": link(),
            "sort_links": {
                "name": sort_toggle("name"),
                "trips": sort_toggle("trips"),
                "gross": sort_toggle("gross"),
                "assignees": sort_toggle("assignees"),
                "magic": sort_toggle("magic"),
                "miles": sort_toggle("miles"),
                "loaded": sort_toggle("loaded"),
                "empty": sort_toggle("empty"),
                "rpm": sort_toggle("rpm"),
            },
            "company_chips": company_chips,
            "period_chips": period_chips,
            "period": period,
            "period_label": period_info["label"],
            "period_choices": PERIOD_CHOICES,
            "date_from": period_info["date_from_str"],
            "date_to": period_info["date_to_str"],
            "breakdown_toggle_qs": link(show_breakdown=not show_breakdown),
            "tv_url": "/analytics/dispatchers/tv/",
        },
    )


def _tv_rotate_deg(raw: str | None, *, default: int = 0) -> int:
    if raw is None or str(raw).strip() == "":
        return default if default in {0, 90, 180, 270} else 0
    try:
        deg = int(str(raw).strip())
    except ValueError:
        return default if default in {0, 90, 180, 270} else 0
    return deg if deg in {0, 90, 180, 270} else (
        default if default in {0, 90, 180, 270} else 0
    )


def _dispatcher_tv_context(
    request: HttpRequest,
    *,
    include_rotate: bool = False,
    default_sort: str = "rpm",
    default_rotate: int = 0,
) -> dict:
    """Shared TV filters: DISPATCH roles via dispatcher_stats, this_week default."""
    raw = (request.GET.get("company") or "").strip()
    period_raw = (request.GET.get("period") or "this_week").strip().lower()
    if period_raw not in {"this_week", "this_month", "last_month", "this_year", "all"}:
        if request.GET.get("from") or request.GET.get("to"):
            period_raw = "custom"
        else:
            period_raw = "this_week"
    period_info = resolve_analytics_period(
        period_raw,
        request.GET.get("from"),
        request.GET.get("to"),
    )
    date_from = period_info["date_from"]
    date_to = period_info["date_to"]
    period = period_info["period"]

    if not raw or raw.upper() in {"ALL", "*"}:
        company_slug = ""
        company = None
        _company, rows = dispatcher_stats(
            None, date_from=date_from, date_to=date_to
        )
    else:
        company_slug = normalize_company_slug(raw)
        company = get_object_or_404(
            QuickManageCompany, slug=company_slug, is_active=True
        )
        _company, rows = dispatcher_stats(
            company, date_from=date_from, date_to=date_to
        )

    fallback_sort = default_sort if default_sort in {"gross", "rpm"} else "rpm"
    sort_raw = (request.GET.get("sort") or fallback_sort).strip().lower()
    sort = sort_raw if sort_raw in {"gross", "rpm"} else fallback_sort
    direction = (request.GET.get("dir") or "desc").strip().lower()
    if direction not in {"asc", "desc"}:
        direction = "desc"
    reverse = direction == "desc"

    def sort_key(row: dict):
        val = row.get(sort)
        if val is None:
            return float("-inf") if not reverse else float("inf")
        return val

    rows = sorted(rows, key=sort_key, reverse=reverse)

    refresh_sec = 300
    try:
        refresh_sec = max(60, min(3600, int(request.GET.get("refresh") or 300)))
    except ValueError:
        refresh_sec = 300

    rotate = (
        _tv_rotate_deg(request.GET.get("rotate"), default=default_rotate)
        if include_rotate
        else 0
    )

    from urllib.parse import urlencode

    qs_params: dict[str, str] = {}
    if company_slug:
        qs_params["company"] = company_slug
    if period and period != "this_week":
        qs_params["period"] = period
    elif period == "this_week":
        qs_params["period"] = "this_week"
    if sort != fallback_sort:
        qs_params["sort"] = sort
    if direction != "desc":
        qs_params["dir"] = direction
    if refresh_sec != 300:
        qs_params["refresh"] = str(refresh_sec)
    if include_rotate and rotate != default_rotate:
        qs_params["rotate"] = str(rotate)
    querystring = urlencode(qs_params)

    return {
        "rows": rows,
        "company": company,
        "company_slug": company_slug,
        "companies": QuickManageCompany.objects.filter(is_active=True).order_by("slug"),
        "period": period,
        "period_label": period_info["label"],
        "sort": sort,
        "direction": direction,
        "refresh_sec": refresh_sec,
        "querystring": querystring,
        "dispatcher_count": len(rows),
        "rotate": rotate,
    }


@superuser_required
@require_GET
def dispatcher_analytics_tv(request: HttpRequest) -> HttpResponse:
    """
    TV / kiosk wall: horizontal dispatcher cards.

    Auth: login_required (default). For unattended TV walls without a session,
    a shared token/query gate can be added later if needed.
    Defaults: period=this_week, sort=rpm desc. Auto-refresh every 5 minutes.
    """
    return render(
        request,
        "quickmanage/dispatcher_tv.html",
        _dispatcher_tv_context(request, default_sort="rpm"),
    )


@superuser_required
@require_GET
def dispatcher_analytics_tv_table(request: HttpRequest) -> HttpResponse:
    """
    TV / kiosk table: all dispatchers ranked 1..n.

    Same filters/metrics as the card TV. Defaults: sort=rpm desc, rotate=90.
    Optional ?rotate=0|90|180|270. No sidebar/header.
    """
    return render(
        request,
        "quickmanage/dispatcher_tv_table.html",
        _dispatcher_tv_context(
            request,
            include_rotate=True,
            default_sort="rpm",
            default_rotate=90,
        ),
    )
