"""Orchestrate login-triggered QuickManage re-import (trips + entities)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.utils import timezone

from .companies import COMPANY_SEEDS
from .import_entities import ENTITY_SPECS, import_entity, link_trips_to_users
from .import_trips import import_company_trips
from .models import QuickManageCompany, SyncState

# Fallback when no SyncState bookmark (same bound as last CLI re-import).
DEFAULT_SCHEDULE_AFTER = "2025-01-01"
# Lookback for updated_at / recent schedule_date passes.
# date_is_after is exclusive of the given day, so we subtract one extra day
# when building the filter value (see _exclusive_date_after).
INCREMENTAL_UPDATED_OVERLAP_DAYS = 7
# Always re-pull trips scheduled in this recent window (status + late books).
RECENT_SCHEDULE_LOOKBACK_DAYS = 21


def _exclusive_date_after(days_ago: int) -> str:
    """YYYY-MM-DD such that date_is_after includes (today − days_ago)."""
    local = timezone.localdate()
    # exclusive: after (start − 1) ⇒ from start onward
    return (local - timedelta(days=days_ago + 1)).isoformat()


def _trip_sync_plan(company: QuickManageCompany) -> dict[str, Any]:
    """
    Build trip import passes for one company.

    Incremental (has SyncState bookmark):
      1) updated_at after last sync − overlap — catches late-booked trips with
         older schedule_date and status/rate updates.
      2) schedule_date in recent lookback — safety net for this_week/month board.

    Full (no bookmark): schedule_date after DEFAULT_SCHEDULE_AFTER.
    """
    sync = SyncState.objects.filter(company=company).first()
    if sync and sync.last_successful_sync_at:
        updated_after = _exclusive_date_after(INCREMENTAL_UPDATED_OVERLAP_DAYS)
        schedule_after = _exclusive_date_after(RECENT_SCHEDULE_LOOKBACK_DAYS)
        return {
            "mode": "incremental",
            "passes": [
                {
                    "label": "updated_at",
                    "updated_after": updated_after,
                    "schedule_after": None,
                },
                {
                    "label": "recent_schedule",
                    "updated_after": None,
                    "schedule_after": schedule_after,
                },
            ],
        }
    return {
        "mode": "full",
        "passes": [
            {
                "label": "schedule_full",
                "updated_after": None,
                "schedule_after": DEFAULT_SCHEDULE_AFTER,
            }
        ],
    }


def run_quickmanage_sync(
    *,
    page_size: int = 100,
    store_raw: bool = True,
) -> dict[str, Any]:
    """
    Upsert entities + trips for all active seeded companies.

    Trips: incremental via updated_at + recent schedule_date windows when
    SyncState exists; else full schedule_date from DEFAULT_SCHEDULE_AFTER.
    Entities: full search upsert (API has no sync cursor beyond EntitySyncState stamp).
    """
    started = timezone.now()
    result: dict[str, Any] = {
        "ok": True,
        "started_at": started.isoformat(),
        "mode_trips": {},
        "companies": {},
        "totals": {
            "trips_fetched": 0,
            "trips_created": 0,
            "trips_updated": 0,
            "entities_fetched": 0,
            "entities_created": 0,
            "entities_updated": 0,
            "linked": 0,
        },
        "errors": [],
    }

    for seed in COMPANY_SEEDS:
        try:
            company = QuickManageCompany.get_active(seed.slug)
        except QuickManageCompany.DoesNotExist:
            result["errors"].append(f"{seed.slug}: missing active company")
            result["ok"] = False
            continue

        company_out: dict[str, Any] = {
            "entities": {},
            "trips": None,
            "trip_passes": [],
            "errors": [],
        }
        plan = _trip_sync_plan(company)
        result["mode_trips"][seed.slug] = plan["mode"]

        for entity in ENTITY_SPECS:
            try:
                stats = import_entity(
                    company,
                    entity,
                    page_size=page_size,
                    max_pages=None,
                    store_raw=False,
                )
                company_out["entities"][entity] = {
                    "fetched": stats.fetched,
                    "created": stats.created,
                    "updated": stats.updated,
                }
                result["totals"]["entities_fetched"] += stats.fetched
                result["totals"]["entities_created"] += stats.created
                result["totals"]["entities_updated"] += stats.updated
            except Exception as exc:  # noqa: BLE001
                msg = f"{seed.slug}/{entity}: {type(exc).__name__}: {exc}"
                company_out["errors"].append(msg)
                result["errors"].append(msg)
                result["ok"] = False

        trips_fetched = trips_created = trips_updated = 0
        trip_pass_outs: list[dict[str, Any]] = []
        try:
            for pass_spec in plan["passes"]:
                tstats = import_company_trips(
                    company,
                    schedule_after=pass_spec.get("schedule_after"),
                    updated_after=pass_spec.get("updated_after"),
                    page_size=page_size,
                    max_pages=None,
                    store_raw=store_raw,
                )
                trip_pass_outs.append(
                    {
                        "label": pass_spec["label"],
                        "schedule_after": pass_spec.get("schedule_after"),
                        "updated_after": pass_spec.get("updated_after"),
                        "filter_note": tstats.filter_note,
                        "fetched": tstats.fetched,
                        "created": tstats.created,
                        "updated": tstats.updated,
                        "api_count": tstats.api_count,
                    }
                )
                trips_fetched += tstats.fetched
                trips_created += tstats.created
                trips_updated += tstats.updated
            company_out["trips"] = {
                "mode": plan["mode"],
                "fetched": trips_fetched,
                "created": trips_created,
                "updated": trips_updated,
            }
            company_out["trip_passes"] = trip_pass_outs
            result["totals"]["trips_fetched"] += trips_fetched
            result["totals"]["trips_created"] += trips_created
            result["totals"]["trips_updated"] += trips_updated
        except Exception as exc:  # noqa: BLE001
            msg = f"{seed.slug}/trips: {type(exc).__name__}: {exc}"
            company_out["errors"].append(msg)
            result["errors"].append(msg)
            result["ok"] = False

        try:
            link = link_trips_to_users(company)
            company_out["linked"] = link.get("linked", 0)
            result["totals"]["linked"] += link.get("linked", 0)
        except Exception as exc:  # noqa: BLE001
            msg = f"{seed.slug}/link: {type(exc).__name__}: {exc}"
            company_out["errors"].append(msg)
            result["errors"].append(msg)
            result["ok"] = False

        result["companies"][seed.slug] = company_out

    result["finished_at"] = timezone.now().isoformat()
    result["duration_sec"] = round(
        (timezone.now() - started).total_seconds(), 1
    )
    return result


def format_sync_flash(result: dict[str, Any]) -> str:
    """One-line flash summary (no secrets)."""
    t = result["totals"]
    modes = set(result.get("mode_trips", {}).values()) or {"?"}
    mode_label = "+".join(sorted(modes))
    base = (
        f"Sync done ({mode_label}, {result.get('duration_sec', '?')}s): "
        f"trips fetched={t['trips_fetched']} "
        f"(+{t['trips_created']} / ~{t['trips_updated']}), "
        f"entities fetched={t['entities_fetched']} "
        f"(+{t['entities_created']} / ~{t['entities_updated']}), "
        f"linked={t['linked']}"
    )
    if result.get("errors"):
        return base + f" — errors: {len(result['errors'])}"
    return base
