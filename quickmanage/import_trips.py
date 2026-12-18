"""Upsert trips from QuickManage Trips Search into local Trip rows."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .client import QuickManageClient
from .models import QuickManageCompany, SyncState, Trip


def _dec(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _dt(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    parsed = parse_datetime(str(value))
    if parsed is not None and timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.utc)
    return parsed


NIL_TRUCK_ID = "00000000-0000-0000-0000-000000000000"


def _sum_stops(stops: Any, key: str) -> tuple[Decimal | None, int]:
    if not isinstance(stops, list):
        return None, 0
    total = Decimal("0")
    seen = False
    for stop in stops:
        if not isinstance(stop, dict):
            continue
        part = _dec(stop.get(key))
        if part is None:
            continue
        total += part
        seen = True
    return (total if seen else None), len(stops)


def first_pickup_local_date_from_stops(stops: Any) -> date | None:
    """Local calendar date of the first pickup stop appointment.

    Uses ``stops[].appointment_date`` converted into ``appointment_timezone``.
    """
    if not isinstance(stops, list):
        return None
    pickup = None
    for stop in stops:
        if isinstance(stop, dict) and stop.get("pickup"):
            pickup = stop
            break
    if pickup is None:
        return None
    raw = pickup.get("appointment_date")
    if not raw:
        return None
    text = str(raw).strip()
    tzname = str(pickup.get("appointment_timezone") or "").strip()
    parsed = parse_datetime(text)
    if parsed is None:
        return parse_date(text[:10])
    if parsed.tzinfo is None:
        if tzname:
            try:
                parsed = parsed.replace(tzinfo=ZoneInfo(tzname))
            except ZoneInfoNotFoundError:
                parsed = timezone.make_aware(parsed, timezone.utc)
        else:
            return parsed.date()
    if tzname:
        try:
            return parsed.astimezone(ZoneInfo(tzname)).date()
        except ZoneInfoNotFoundError:
            pass
    return parsed.date()


def assigned_truck_ids_from_stops(stops: Any) -> list[str]:
    """Distinct non-nil assigned_truck.id values from trip stops."""
    if not isinstance(stops, list):
        return []
    seen: set[str] = set()
    ordered: list[str] = []
    for stop in stops:
        if not isinstance(stop, dict):
            continue
        truck = stop.get("assigned_truck")
        if not isinstance(truck, dict):
            continue
        tid = str(truck.get("id") or "").strip()
        if not tid or tid == NIL_TRUCK_ID:
            continue
        if tid not in seen:
            seen.add(tid)
            ordered.append(tid)
    return ordered


def assigned_driver_ids_from_stops(stops: Any) -> list[str]:
    """Distinct non-nil assigned_drivers[].id values from trip stops."""
    if not isinstance(stops, list):
        return []
    seen: set[str] = set()
    ordered: list[str] = []
    for stop in stops:
        if not isinstance(stop, dict):
            continue
        drivers = stop.get("assigned_drivers")
        if not isinstance(drivers, list):
            continue
        for drv in drivers:
            if not isinstance(drv, dict):
                continue
            did = str(drv.get("id") or "").strip()
            if not did or did == NIL_TRUCK_ID:
                continue
            if did not in seen:
                seen.add(did)
                ordered.append(did)
    return ordered


@dataclass
class ImportStats:
    company: str
    fetched: int = 0
    created: int = 0
    updated: int = 0
    skipped: int = 0
    pages: int = 0
    api_count: int | None = None
    filter_note: str = ""
    with_hauling_rate: int = 0
    with_miles: int = 0
    with_booked_by: int = 0
    missing_id: int = 0
    samples: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None


def build_search_payload(
    *,
    page: int,
    page_size: int,
    schedule_after: str | None = None,
    schedule_before: str | None = None,
    updated_after: str | None = None,
    created_after: str | None = None,
    extra_filters: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Apidog body: query + filters + page (0-based) + page_size.

    Date filters use ``date_is_after`` / ``date_is_before`` (yyyy-mm-dd).
    ``updated_at`` / ``created_at`` are accepted by the API (catch late-booked
    trips whose schedule_date is older than the sync bookmark).
    """
    filters: list[dict[str, str]] = list(extra_filters or [])
    if schedule_after:
        filters.append(
            {
                "field": "schedule_date",
                "operator": "date_is_after",
                "value": schedule_after,
            }
        )
    if schedule_before:
        filters.append(
            {
                "field": "schedule_date",
                "operator": "date_is_before",
                "value": schedule_before,
            }
        )
    if updated_after:
        filters.append(
            {
                "field": "updated_at",
                "operator": "date_is_after",
                "value": updated_after,
            }
        )
    if created_after:
        filters.append(
            {
                "field": "created_at",
                "operator": "date_is_after",
                "value": created_after,
            }
        )
    return {
        "query": "",
        "filters": filters,
        "page": page,
        "page_size": page_size,
    }


def trip_defaults_from_item(item: dict[str, Any], *, store_raw: bool) -> dict[str, Any]:
    stops = item.get("stops")
    total_distance, stops_count = _sum_stops(stops, "distance")
    total_deadhead, _ = _sum_stops(stops, "deadhead")
    booked = item.get("booked_by") if isinstance(item.get("booked_by"), dict) else {}
    defaults: dict[str, Any] = {
        "trip_num": item.get("trip_num"),
        "ref_number": str(item.get("ref_number") or "")[:128],
        "status": str(item.get("status") or "")[:64],
        "shipment_type": str(item.get("shipment_type") or "")[:64],
        "customer_id": str(item.get("customer_id") or "")[:64],
        "customer_name": str(item.get("customer_name") or "")[:255],
        "hauling_rate": _dec(item.get("hauling_rate")),
        "accessorials_total": _dec(item.get("accessorials_total")),
        "assignees_rate": _dec(item.get("assignees_rate")),
        "service_fee": _dec(item.get("service_fee")),
        "accessorials_service_fee": _dec(item.get("accessorials_service_fee")),
        "total_distance": total_distance,
        "total_deadhead": total_deadhead,
        "stops_count": stops_count,
        "assigned_truck_ids": assigned_truck_ids_from_stops(stops),
        "assigned_driver_ids": assigned_driver_ids_from_stops(stops),
        "booked_by_id": str(booked.get("id") or "")[:64],
        "booked_by_first_name": str(booked.get("first_name") or "")[:128],
        "booked_by_last_name": str(booked.get("last_name") or "")[:128],
        "schedule_date": _dt(item.get("schedule_date")),
        "delivery_date": _dt(item.get("delivery_date")),
        "qm_created_at": _dt(item.get("created_at")),
        "first_pickup_local_date": first_pickup_local_date_from_stops(stops),
    }
    if store_raw:
        defaults["raw"] = item
    return defaults


def import_company_trips(
    company: QuickManageCompany | str,
    *,
    schedule_after: str | None = None,
    schedule_before: str | None = None,
    updated_after: str | None = None,
    created_after: str | None = None,
    page_size: int = 100,
    max_pages: int | None = 20,
    store_raw: bool = True,
    client: QuickManageClient | None = None,
) -> ImportStats:
    """Paginate Trips Search and upsert Trip rows for one company."""
    if isinstance(company, str):
        company = QuickManageCompany.get_active(company)
    stats = ImportStats(company=company.slug)
    note_parts = []
    if schedule_after:
        note_parts.append(f"schedule_date date_is_after {schedule_after}")
    if schedule_before:
        note_parts.append(f"schedule_date date_is_before {schedule_before}")
    if updated_after:
        note_parts.append(f"updated_at date_is_after {updated_after}")
    if created_after:
        note_parts.append(f"created_at date_is_after {created_after}")
    if not note_parts:
        note_parts.append("no date filter (all matching pages up to max_pages)")
    if max_pages is not None:
        note_parts.append(f"max_pages={max_pages}")
    stats.filter_note = "; ".join(note_parts)

    sync, _ = SyncState.objects.get_or_create(company=company)
    sync.last_attempt_at = timezone.now()
    sync.last_filter_note = stats.filter_note
    sync.save(update_fields=["last_attempt_at", "last_filter_note", "updated_at"])

    qm = client or QuickManageClient.for_company(company)
    try:
        page = 0
        while True:
            if max_pages is not None and page >= max_pages:
                break
            payload = build_search_payload(
                page=page,
                page_size=page_size,
                schedule_after=schedule_after,
                schedule_before=schedule_before,
                updated_after=updated_after,
                created_after=created_after,
            )
            body = qm.search_trips(payload)
            data = body.get("data") if isinstance(body, dict) else None
            if not isinstance(data, dict):
                raise ValueError(f"Unexpected search response shape: {type(data)}")
            if stats.api_count is None:
                stats.api_count = data.get("count")
            items = data.get("items") or []
            if not isinstance(items, list):
                raise ValueError("data.items is not a list")
            stats.pages += 1
            if not items:
                break

            with transaction.atomic():
                for item in items:
                    if not isinstance(item, dict):
                        stats.skipped += 1
                        continue
                    qm_id = str(item.get("id") or "").strip()
                    if not qm_id:
                        stats.missing_id += 1
                        stats.skipped += 1
                        continue
                    defaults = trip_defaults_from_item(item, store_raw=store_raw)
                    _obj, created = Trip.objects.update_or_create(
                        company=company,
                        qm_trip_id=qm_id,
                        defaults=defaults,
                    )
                    stats.fetched += 1
                    if created:
                        stats.created += 1
                    else:
                        stats.updated += 1
                    if defaults.get("hauling_rate") is not None:
                        stats.with_hauling_rate += 1
                    if defaults.get("total_distance") is not None:
                        stats.with_miles += 1
                    if defaults.get("booked_by_id"):
                        stats.with_booked_by += 1
                    if len(stats.samples) < 3:
                        stats.samples.append(
                            {
                                "qm_trip_id": _mask_id(qm_id),
                                "trip_num": defaults.get("trip_num"),
                                "status": defaults.get("status"),
                                "hauling_rate": (
                                    str(defaults["hauling_rate"])
                                    if defaults.get("hauling_rate") is not None
                                    else None
                                ),
                                "total_distance": (
                                    str(defaults["total_distance"])
                                    if defaults.get("total_distance") is not None
                                    else None
                                ),
                                "total_deadhead": (
                                    str(defaults["total_deadhead"])
                                    if defaults.get("total_deadhead") is not None
                                    else None
                                ),
                                "booked_by_id_set": bool(defaults.get("booked_by_id")),
                                "booked_by_name_set": bool(
                                    defaults.get("booked_by_first_name")
                                    or defaults.get("booked_by_last_name")
                                ),
                                "stops_count": defaults.get("stops_count"),
                            }
                        )

            if len(items) < page_size:
                break
            page += 1

        sync.last_successful_sync_at = timezone.now()
        sync.last_imported_count = stats.fetched
        sync.last_error = ""
        sync.save(
            update_fields=[
                "last_successful_sync_at",
                "last_imported_count",
                "last_error",
                "updated_at",
            ]
        )
    except Exception as exc:  # noqa: BLE001 — recorded on SyncState
        sync.last_error = f"{type(exc).__name__}: {exc}"[:2000]
        sync.save(update_fields=["last_error", "updated_at"])
        stats.error = sync.last_error
        raise

    return stats


def backfill_assigned_truck_ids(*, only_empty: bool = True) -> dict[str, int]:
    """Populate Trip.assigned_truck_ids from stored raw.stops (no API calls)."""
    qs = Trip.objects.exclude(raw=None)
    if only_empty:
        qs = qs.filter(assigned_truck_ids=[])
    updated = 0
    scanned = 0
    with_trucks = 0
    for trip in qs.iterator(chunk_size=500):
        scanned += 1
        raw = trip.raw if isinstance(trip.raw, dict) else {}
        ids = assigned_truck_ids_from_stops(raw.get("stops"))
        if ids == (trip.assigned_truck_ids or []):
            continue
        trip.assigned_truck_ids = ids
        trip.save(update_fields=["assigned_truck_ids", "imported_at"])
        updated += 1
        if ids:
            with_trucks += 1
    return {"scanned": scanned, "updated": updated, "with_trucks": with_trucks}


def backfill_assigned_driver_ids(*, only_empty: bool = True) -> dict[str, int]:
    """Populate Trip.assigned_driver_ids from stored raw.stops (no API calls)."""
    qs = Trip.objects.exclude(raw=None)
    if only_empty:
        qs = qs.filter(assigned_driver_ids=[])
    updated = 0
    scanned = 0
    with_drivers = 0
    for trip in qs.iterator(chunk_size=500):
        scanned += 1
        raw = trip.raw if isinstance(trip.raw, dict) else {}
        ids = assigned_driver_ids_from_stops(raw.get("stops"))
        if ids == (trip.assigned_driver_ids or []):
            continue
        trip.assigned_driver_ids = ids
        trip.save(update_fields=["assigned_driver_ids", "imported_at"])
        updated += 1
        if ids:
            with_drivers += 1
    return {"scanned": scanned, "updated": updated, "with_drivers": with_drivers}


def _mask_id(value: str) -> str:
    value = value or ""
    if len(value) <= 8:
        return "****"
    return f"{value[:4]}…{value[-4:]}"
