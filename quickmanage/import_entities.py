"""Import QM users/drivers/customers/trucks/trailers and link trips → dispatchers."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from django.db.models import Count, DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from .import_trips import NIL_TRUCK_ID, _dt
from .models import (
    Customer,
    Driver,
    QMUser,
    QuickManageCompany,
    Trailer,
    Trip,
    Truck,
)
from .search_import import SearchImportStats, import_search_entity


def _s(value: Any, n: int = 255) -> str:
    return str(value or "")[:n]


def defaults_user(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "first_name": _s(item.get("first_name"), 128),
        "last_name": _s(item.get("last_name"), 128),
        "email": _s(item.get("email")),
        "phone_number": _s(item.get("phone_number"), 64),
        "status": _s(item.get("status"), 64),
        "role": _s(item.get("role"), 64),
        "qm_created_at": _dt(item.get("created_at")),
    }


def defaults_driver(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "number": item.get("number"),
        "first_name": _s(item.get("first_name"), 128),
        "middle_name": _s(item.get("middle_name"), 128),
        "last_name": _s(item.get("last_name"), 128),
        "email": _s(item.get("email")),
        "phone": _s(item.get("phone"), 64),
        "status": _s(item.get("status"), 64),
        "hired_date": _dt(item.get("hired_date")),
        "terminated_date": _dt(item.get("terminated_date")),
    }


def defaults_customer(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "company_name": _s(item.get("name") or item.get("company_name")),
        "mc_number": _s(item.get("mc_number"), 64),
        "customer_type": _s(item.get("type"), 64),
        "status": _s(item.get("status"), 64),
    }


def defaults_truck(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "unit_number": _s(item.get("unit") or item.get("unit_number"), 64),
        "vin": _s(item.get("vin"), 64),
        "plate_number": _s(item.get("plate_number"), 64),
        "status": _s(item.get("status"), 64),
    }


def defaults_trailer(item: dict[str, Any]) -> dict[str, Any]:
    return defaults_truck(item)


ENTITY_SPECS: dict[str, dict[str, Any]] = {
    "users": {
        "path": "/x/users/search",
        "model": QMUser,
        "defaults": defaults_user,
        "sample_keys": ("first_name", "last_name", "role", "status"),
    },
    "drivers": {
        "path": "/x/drivers/search",
        "model": Driver,
        "defaults": defaults_driver,
        "sample_keys": ("first_name", "last_name", "number", "status"),
    },
    "customers": {
        "path": "/x/customers/search",
        "model": Customer,
        "defaults": defaults_customer,
        "sample_keys": ("company_name", "mc_number", "status"),
    },
    "trucks": {
        "path": "/x/trucks/search",
        "model": Truck,
        "defaults": defaults_truck,
        "sample_keys": ("unit_number", "plate_number", "status"),
    },
    "trailers": {
        "path": "/x/trailers/search",
        "model": Trailer,
        "defaults": defaults_trailer,
        "sample_keys": ("unit_number", "plate_number", "status"),
    },
}


def import_entity(
    company: QuickManageCompany | str,
    entity: str,
    *,
    page_size: int = 100,
    max_pages: int | None = 20,
    store_raw: bool = False,
) -> SearchImportStats:
    if isinstance(company, str):
        company = QuickManageCompany.get_active(company)
    entity = entity.lower().strip()
    if entity not in ENTITY_SPECS:
        raise ValueError(f"Unknown entity {entity!r}. Choose: {sorted(ENTITY_SPECS)}")
    spec = ENTITY_SPECS[entity]
    return import_search_entity(
        company=company,
        entity=entity,
        path=spec["path"],
        defaults_from_item=spec["defaults"],
        model=spec["model"],
        page_size=page_size,
        max_pages=max_pages,
        store_raw=store_raw,
        sample_keys=tuple(spec["sample_keys"]),
    )


def link_trips_to_users(company: QuickManageCompany | None = None) -> dict[str, int]:
    """Set Trip.booked_by_user from Trip.booked_by_id ↔ QMUser.qm_id."""
    trips = Trip.objects.exclude(booked_by_id="").filter(booked_by_user__isnull=True)
    users = QMUser.objects.all()
    if company is not None:
        trips = trips.filter(company=company)
        users = users.filter(company=company)

    by_key = {(u.company_id, u.qm_id): u.id for u in users.only("id", "company_id", "qm_id")}
    linked = 0
    batch: list[Trip] = []
    for trip in trips.only("id", "company_id", "booked_by_id", "booked_by_user_id"):
        uid = by_key.get((trip.company_id, trip.booked_by_id))
        if not uid:
            continue
        trip.booked_by_user_id = uid
        batch.append(trip)
        if len(batch) >= 500:
            Trip.objects.bulk_update(batch, ["booked_by_user"])
            linked += len(batch)
            batch = []
    if batch:
        Trip.objects.bulk_update(batch, ["booked_by_user"])
        linked += len(batch)
    return {"linked": linked, "still_unlinked": trips.filter(booked_by_user__isnull=True).count()}


DISPATCHER_MATCH_RULE = (
    "Identity match: (1) prefer QuickManage user id (`booked_by_id` / `QMUser.qm_id`) — "
    "the same UUID across tenants is one person; (2) else merge accounts that share the "
    "same normalized first_name + last_name + email; (3) trips without booked_by are omitted."
)

PERIOD_CHOICES = (
    ("all", "All time"),
    ("this_week", "This week"),
    ("this_month", "This month"),
    ("last_month", "Last month"),
    ("this_year", "This year"),
    ("custom", "Custom range"),
)


def _parse_ymd(value: str | None) -> date | None:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def resolve_analytics_period(
    period: str | None = None,
    date_from: str | date | None = None,
    date_to: str | date | None = None,
    *,
    today: date | None = None,
) -> dict[str, Any]:
    """
    Resolve UI period → inclusive local-date bounds for first-pickup filtering.

    Presets use Django TIME_ZONE (Europe/Belgrade). Week = Monday–Sunday.
    """
    today = today or timezone.localdate()
    key = (period or "all").strip().lower().replace("-", "_")
    if key in {"", "all", "all_time", "*"}:
        key = "all"

    start: date | None = None
    end: date | None = None

    if key == "this_week":
        start = today - timedelta(days=today.weekday())  # Monday
        end = start + timedelta(days=6)
    elif key == "this_month":
        start = today.replace(day=1)
        end = today
    elif key == "last_month":
        first_this = today.replace(day=1)
        end = first_this - timedelta(days=1)
        start = end.replace(day=1)
    elif key == "this_year":
        start = date(today.year, 1, 1)
        end = today
    elif key == "custom":
        start = date_from if isinstance(date_from, date) else _parse_ymd(
            str(date_from) if date_from else None
        )
        end = date_to if isinstance(date_to, date) else _parse_ymd(
            str(date_to) if date_to else None
        )
        if start and end and start > end:
            start, end = end, start
    else:
        key = "all"

    label = dict(PERIOD_CHOICES).get(key, "All time")
    if key == "custom" and (start or end):
        label = f"Custom ({start or '…'} → {end or '…'})"
    elif key != "all" and start and end:
        label = f"{label} ({start.isoformat()} → {end.isoformat()})"

    return {
        "period": key,
        "date_from": start,
        "date_to": end,
        "label": label,
        "date_from_str": start.isoformat() if start else "",
        "date_to_str": end.isoformat() if end else "",
    }


def apply_trip_period_filter(qs, date_from: date | None, date_to: date | None):
    """Filter trips by first pickup appointment local date (inclusive)."""
    if date_from is None and date_to is None:
        return qs
    if date_from is not None:
        qs = qs.filter(first_pickup_local_date__gte=date_from)
    if date_to is not None:
        qs = qs.filter(first_pickup_local_date__lte=date_to)
    return qs


def _norm_person(value: str) -> str:
    return (value or "").strip().lower()


def _rpm(gross: Decimal, miles: Decimal) -> float | None:
    if miles and miles > 0:
        return round(float(gross) / float(miles), 2)
    return None


def _gpu(gross: Decimal, driver_count: int) -> float | None:
    """Gross per unit = gross / distinct driver count."""
    if driver_count > 0:
        return round(float(gross) / driver_count, 2)
    return None


def _trip_has_truck(assigned_truck_ids: Any) -> bool:
    """True when stops yielded at least one non-nil assigned_truck.id."""
    if not isinstance(assigned_truck_ids, list):
        return False
    for tid in assigned_truck_ids:
        s = str(tid).strip()
        if s and s != NIL_TRUCK_ID:
            return True
    return False


def _collect_non_nil_ids(ids: Any) -> list[str]:
    """Normalize a JSON id list, dropping blanks and the nil UUID."""
    if not isinstance(ids, list):
        return []
    out: list[str] = []
    for raw in ids:
        s = str(raw).strip()
        if s and s != NIL_TRUCK_ID:
            out.append(s)
    return out


def _union_find():
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> str:
        ra, rb = find(a), find(b)
        if ra == rb:
            return ra
        # Prefer lexicographically smaller UUID as canonical root.
        if ra < rb:
            parent[rb] = ra
            return ra
        parent[ra] = rb
        return rb

    return find, union, parent


# QMUser.role values that count as dispatchers on TV / analytics.
DISPATCHER_ROLES = frozenset({"DISPATCH", "DISPATCH WITH FILE"})


def _norm_role(value: str) -> str:
    return (value or "").strip().upper()


def _display_first_name(first_name: str, full_name: str) -> str:
    """Stats/TV label: first name only, falling back to the first token."""
    first = (first_name or "").strip()
    if first:
        return first
    parts = (full_name or "").strip().split()
    return parts[0] if parts else ""


def is_dispatcher_role(role: str) -> bool:
    return _norm_role(role) in DISPATCHER_ROLES


def dispatcher_qm_ids() -> set[str]:
    """QM user UUIDs that have a dispatcher role on at least one company."""
    ids: set[str] = set()
    for u in QMUser.objects.only("qm_id", "role").iterator():
        if is_dispatcher_role(u.role):
            ids.add(u.qm_id)
    return ids


def _dispatcher_identity_index():
    """Build qm_id union (shared id + name/email merge) and display metadata.

    Returns (find, meta, by_name_email) where find(qm_id) → canonical root id.
    Only dispatcher-role users are indexed for name/email merge; trip filtering
    still uses ``dispatcher_qm_ids()``.
    """
    find, union, _parent = _union_find()
    meta: dict[str, dict[str, str]] = {}
    by_name_email: dict[tuple[str, str, str], str] = {}

    for u in QMUser.objects.only(
        "qm_id", "first_name", "last_name", "email", "role"
    ).iterator():
        if not is_dispatcher_role(u.role):
            continue
        find(u.qm_id)
        name = f"{u.first_name} {u.last_name}".strip()
        first = (u.first_name or "").strip()
        info = meta.setdefault(
            u.qm_id,
            {
                "name": name,
                "first_name": first,
                "email": (u.email or "").strip(),
                "match": "qm_id",
            },
        )
        if name and not info["name"]:
            info["name"] = name
        if first and not info.get("first_name"):
            info["first_name"] = first
        if u.email and not info["email"]:
            info["email"] = u.email.strip()

        email = _norm_person(u.email)
        if not email:
            continue
        key = (_norm_person(u.first_name), _norm_person(u.last_name), email)
        if key in by_name_email:
            existing = by_name_email[key]
            # Same UUID re-imported under another tenant stays qm_id match.
            if find(existing) != find(u.qm_id):
                root = union(existing, u.qm_id)
                by_name_email[key] = root
                dst = meta.setdefault(
                    root,
                    {
                        "name": name,
                        "first_name": first,
                        "email": (u.email or "").strip(),
                        "match": "name_email",
                    },
                )
                dst["match"] = "name_email"
                if name and not dst.get("name"):
                    dst["name"] = name
                if first and not dst.get("first_name"):
                    dst["first_name"] = first
                if u.email and not dst.get("email"):
                    dst["email"] = u.email.strip()
            else:
                by_name_email[key] = find(u.qm_id)
        else:
            by_name_email[key] = u.qm_id

    return find, meta, by_name_email


def resolve_dispatcher_identity(
    *,
    booked_by_id: str,
    first_name: str = "",
    last_name: str = "",
    email: str = "",
    find=None,
    meta: dict[str, dict[str, str]] | None = None,
    by_name_email: dict[tuple[str, str, str], str] | None = None,
) -> tuple[str, str]:
    """Return (identity_key, match_method): prefer qm user id, else name+email."""
    if find is None or meta is None or by_name_email is None:
        find, meta, by_name_email = _dispatcher_identity_index()

    bid = (booked_by_id or "").strip()
    if bid:
        root = find(bid)
        match = meta.get(root, {}).get("match") or "qm_id"
        return root, match

    email_n = _norm_person(email)
    if email_n:
        key = (_norm_person(first_name), _norm_person(last_name), email_n)
        if key in by_name_email:
            return find(by_name_email[key]), "name_email"
        return f"ne:{key[0]}|{key[1]}|{key[2]}", "name_email"

    name = f"{first_name} {last_name}".strip().lower()
    if name:
        return f"name:{name}", "name_only"
    return "unknown", "unknown"


def unified_dispatcher_stats(
    *,
    company_slug: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[dict]:
    """
    Aggregate trips by merged dispatcher identity across companies (or one).

    Optional date_from/date_to filter on first pickup appointment local date (inclusive).
    Each row: identity_key, name, email, match, trip_count, gross, miles, rpm,
    qm_ids, companies, by_company[{company, trip_count, gross, miles, rpm}].
    """
    find, meta, by_name_email = _dispatcher_identity_index()
    # Map every qm_id → root once (after unions).
    roots_for = {}
    for qm_id in list(meta.keys()):
        roots_for[qm_id] = find(qm_id)
    # Propagate display meta to roots; mark name_email when multiple ids share root.
    root_members: dict[str, set[str]] = {}
    for qm_id, root in roots_for.items():
        root_members.setdefault(root, set()).add(qm_id)
    for root, members in root_members.items():
        if len(members) > 1:
            meta.setdefault(root, meta.get(next(iter(members)), {})).update(
                {"match": "name_email"}
            )
            # Prefer non-empty name/email from any member
            for mid in members:
                src = meta.get(mid) or {}
                dst = meta.setdefault(
                    root,
                    {"name": "", "first_name": "", "email": "", "match": "name_email"},
                )
                if src.get("name") and not dst.get("name"):
                    dst["name"] = src["name"]
                if src.get("first_name") and not dst.get("first_name"):
                    dst["first_name"] = src["first_name"]
                if src.get("email") and not dst.get("email"):
                    dst["email"] = src["email"]

    zero = Value(Decimal("0"), output_field=DecimalField(max_digits=14, decimal_places=2))
    dispatch_ids = dispatcher_qm_ids()
    base_qs = Trip.objects.exclude(booked_by_id="").filter(booked_by_id__in=dispatch_ids)
    if company_slug:
        base_qs = base_qs.filter(company__slug=company_slug)
    base_qs = apply_trip_period_filter(base_qs, date_from, date_to)
    qs = (
        base_qs.values(
            "company__slug",
            "booked_by_id",
            "booked_by_first_name",
            "booked_by_last_name",
        )
        .annotate(
            trip_count=Count("id"),
            hauling=Sum(Coalesce(F("hauling_rate"), zero)),
            assignees_base=Sum(Coalesce(F("assignees_rate"), zero)),
            loaded_miles=Sum(Coalesce(F("total_distance"), zero)),
            empty_miles=Sum(Coalesce(F("total_deadhead"), zero)),
        )
        .order_by()
    )

    # email lookup for name+email when trip id not in meta (should be rare)
    email_by_id = {qid: (meta.get(qid) or {}).get("email", "") for qid in meta}

    def _empty_money() -> dict:
        return {
            "hauling": Decimal("0"),
            "assignees_base": Decimal("0"),
            "delivered_accessorials": Decimal("0"),
            "magic_fee": Decimal("0"),
            "loaded_miles": Decimal("0"),
            "empty_miles": Decimal("0"),
            "truck_ids": set(),
            "driver_ids": set(),
            "trip_count": 0,
        }

    buckets: dict[str, dict] = {}
    for row in qs:
        bid = row["booked_by_id"]
        email = email_by_id.get(bid, "")
        identity, match = resolve_dispatcher_identity(
            booked_by_id=bid,
            first_name=row["booked_by_first_name"],
            last_name=row["booked_by_last_name"],
            email=email,
            find=find,
            meta=meta,
            by_name_email=by_name_email,
        )
        # If id was unioned, use root match label
        root_meta = meta.get(identity) or {}
        if root_meta.get("match") == "name_email":
            match = "name_email"

        bucket = buckets.get(identity)
        if bucket is None:
            trip_name = (
                f"{row['booked_by_first_name']} {row['booked_by_last_name']}"
            ).strip()
            trip_first = (row["booked_by_first_name"] or "").strip()
            bucket = {
                "identity_key": identity,
                "booked_by_id": identity if not identity.startswith(("ne:", "name:")) else bid,
                "name": root_meta.get("name") or trip_name,
                "first_name": root_meta.get("first_name") or trip_first,
                "email": root_meta.get("email") or email,
                "match": match,
                "qm_ids": set(),
                **_empty_money(),
                "by_company": {},
            }
            buckets[identity] = bucket

        bucket["qm_ids"].add(bid)
        hauling = row["hauling"] or Decimal("0")
        assignees_base = row["assignees_base"] or Decimal("0")
        loaded = row["loaded_miles"] or Decimal("0")
        empty = row["empty_miles"] or Decimal("0")
        trips_n = row["trip_count"]
        bucket["trip_count"] += trips_n
        bucket["hauling"] += hauling
        bucket["assignees_base"] += assignees_base
        bucket["loaded_miles"] += loaded
        bucket["empty_miles"] += empty
        if not bucket["name"]:
            bucket["name"] = (
                f"{row['booked_by_first_name']} {row['booked_by_last_name']}"
            ).strip()
        if not bucket.get("first_name"):
            bucket["first_name"] = (row["booked_by_first_name"] or "").strip()

        coslug = row["company__slug"]
        comp = bucket["by_company"].get(coslug)
        if comp is None:
            comp = {"company": coslug, **_empty_money()}
            bucket["by_company"][coslug] = comp
        comp["trip_count"] += trips_n
        comp["hauling"] += hauling
        comp["assignees_base"] += assignees_base
        comp["loaded_miles"] += loaded
        comp["empty_miles"] += empty

    # Per-trip: distinct drivers (GPU), trucks (Magic), delivered accessorials.
    # QM UI: After Magic = assignees + delivered accessorials; Magic = service_fee when truck assigned;
    # Gross = After Magic + Magic. GPU = Gross / distinct drivers.
    for trow in base_qs.values(
        "company__slug",
        "booked_by_id",
        "booked_by_first_name",
        "booked_by_last_name",
        "assigned_truck_ids",
        "assigned_driver_ids",
        "status",
        "accessorials_total",
        "service_fee",
    ).iterator(chunk_size=2000):
        bid = trow["booked_by_id"]
        email = email_by_id.get(bid, "")
        identity, _match = resolve_dispatcher_identity(
            booked_by_id=bid,
            first_name=trow["booked_by_first_name"],
            last_name=trow["booked_by_last_name"],
            email=email,
            find=find,
            meta=meta,
            by_name_email=by_name_email,
        )
        bucket = buckets.get(identity)
        if bucket is None:
            continue
        truck_ids = _collect_non_nil_ids(trow.get("assigned_truck_ids"))
        driver_ids = _collect_non_nil_ids(trow.get("assigned_driver_ids"))
        has_truck = bool(truck_ids)
        coslug = trow["company__slug"]
        comp = bucket["by_company"].get(coslug)
        for tid_s in truck_ids:
            bucket["truck_ids"].add(tid_s)
            if comp is not None:
                comp["truck_ids"].add(tid_s)
        for did_s in driver_ids:
            bucket["driver_ids"].add(did_s)
            if comp is not None:
                comp["driver_ids"].add(did_s)

        acc = trow.get("accessorials_total") or Decimal("0")
        sf = trow.get("service_fee") or Decimal("0")
        if str(trow.get("status") or "").lower() == "delivered":
            bucket["delivered_accessorials"] += acc
            if comp is not None:
                comp["delivered_accessorials"] += acc
        if has_truck:
            bucket["magic_fee"] += sf
            if comp is not None:
                comp["magic_fee"] += sf

    def _finalize_money(src: dict) -> tuple[Decimal, Decimal, Decimal]:
        after_magic = src["assignees_base"] + src["delivered_accessorials"]
        magic = src["magic_fee"]
        gross = after_magic + magic
        return gross, after_magic, magic

    rows: list[dict] = []
    for bucket in buckets.values():
        by_company = []
        for comp in sorted(bucket["by_company"].values(), key=lambda c: c["company"]):
            loaded = comp["loaded_miles"]
            empty = comp["empty_miles"]
            total_miles = loaded + empty
            truck_count = len(comp.get("truck_ids") or ())
            driver_count = len(comp.get("driver_ids") or ())
            gross, after_magic, magic = _finalize_money(comp)
            by_company.append(
                {
                    "company": comp["company"],
                    "trip_count": comp["trip_count"],
                    "gross": gross,
                    "assignees_rate": after_magic,
                    "loaded_miles": loaded,
                    "empty_miles": empty,
                    "truck_count": truck_count,
                    "driver_count": driver_count,
                    "magic": magic,
                    "miles": total_miles,
                    "rpm": _rpm(gross, total_miles),
                    "gpu": _gpu(gross, driver_count),
                    "drpm": _rpm(after_magic, total_miles),
                }
            )
        loaded = bucket["loaded_miles"]
        empty = bucket["empty_miles"]
        total_miles = loaded + empty
        truck_count = len(bucket["truck_ids"])
        driver_count = len(bucket["driver_ids"])
        gross, after_magic, magic = _finalize_money(bucket)
        rows.append(
            {
                "identity_key": bucket["identity_key"],
                "booked_by_id": bucket["booked_by_id"],
                "name": bucket["name"],
                "first_name": _display_first_name(
                    bucket.get("first_name") or "", bucket.get("name") or ""
                ),
                "email": bucket["email"],
                "match": bucket["match"],
                "qm_ids": sorted(bucket["qm_ids"]),
                "companies": [c["company"] for c in by_company],
                "trip_count": bucket["trip_count"],
                "gross": gross,
                "assignees_rate": after_magic,
                "magic": magic,
                "loaded_miles": loaded,
                "empty_miles": empty,
                "miles": total_miles,
                "truck_count": truck_count,
                "driver_count": driver_count,
                "rpm": _rpm(gross, total_miles),
                "gpu": _gpu(gross, driver_count),
                "drpm": _rpm(after_magic, total_miles),
                "by_company": by_company,
            }
        )
    rows.sort(key=lambda r: r["gross"], reverse=True)

    # GPU tone vs peer average (TV green/red); only among rows with GPU.
    gpu_vals = [r["gpu"] for r in rows if r.get("gpu") is not None]
    gpu_avg = (sum(gpu_vals) / len(gpu_vals)) if gpu_vals else None
    for r in rows:
        g = r.get("gpu")
        if g is None or gpu_avg is None:
            r["gpu_tone"] = ""
        elif g >= gpu_avg:
            r["gpu_tone"] = "pos"
        else:
            r["gpu_tone"] = "neg"
    return rows


def dispatcher_stats(
    company: QuickManageCompany | str | None = None,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
):
    """
    Aggregate trips per dispatcher.

    - company set → filter that company (still merges identity within it)
    - company None → all companies, unified identity
    - optional inclusive first-pickup local-date bounds
    Returns (company_or_None, rows).
    """
    company_obj: QuickManageCompany | None
    slug: str | None
    if company is None:
        company_obj = None
        slug = None
    elif isinstance(company, str):
        company_obj = QuickManageCompany.get_active(company)
        slug = company_obj.slug
    else:
        company_obj = company
        slug = company.slug

    rows = unified_dispatcher_stats(
        company_slug=slug, date_from=date_from, date_to=date_to
    )
    return company_obj, rows
