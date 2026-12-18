"""Generic paginated QuickManage search → local upsert helper."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from django.db import transaction
from django.utils import timezone

from .client import QuickManageClient
from .models import EntitySyncState, QuickManageCompany


@dataclass
class SearchImportStats:
    company: str
    entity: str
    fetched: int = 0
    created: int = 0
    updated: int = 0
    skipped: int = 0
    pages: int = 0
    api_count: int | None = None
    missing_id: int = 0
    filter_note: str = ""
    error: str | None = None
    samples: list[dict[str, Any]] = field(default_factory=list)


def empty_search_payload(*, page: int, page_size: int) -> dict[str, Any]:
    return {"query": "", "filters": [], "page": page, "page_size": page_size}


def import_search_entity(
    *,
    company: QuickManageCompany,
    entity: str,
    path: str,
    defaults_from_item: Callable[[dict[str, Any]], dict[str, Any]],
    model,
    id_field: str = "qm_id",
    page_size: int = 100,
    max_pages: int | None = 20,
    store_raw: bool = False,
    client: QuickManageClient | None = None,
    sample_keys: tuple[str, ...] = (),
) -> SearchImportStats:
    """Paginate POST path and upsert model rows unique on (company, id_field)."""
    stats = SearchImportStats(company=company.slug, entity=entity)
    note = f"{path} empty filters; max_pages={max_pages}"
    stats.filter_note = note

    sync, _ = EntitySyncState.objects.get_or_create(
        company=company, entity=entity
    )
    sync.last_attempt_at = timezone.now()
    sync.last_filter_note = note
    sync.save(update_fields=["last_attempt_at", "last_filter_note", "updated_at"])

    qm = client or QuickManageClient.for_company(company)
    try:
        page = 0
        while True:
            if max_pages is not None and page >= max_pages:
                break
            body = qm.post(path, json=empty_search_payload(page=page, page_size=page_size))
            data = body.get("data") if isinstance(body, dict) else None
            if not isinstance(data, dict):
                raise ValueError(f"Unexpected {entity} search shape")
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
                    defaults = defaults_from_item(item)
                    if store_raw:
                        defaults["raw"] = item
                    lookup = {"company": company, id_field: qm_id}
                    _obj, created = model.objects.update_or_create(
                        **lookup, defaults=defaults
                    )
                    stats.fetched += 1
                    if created:
                        stats.created += 1
                    else:
                        stats.updated += 1
                    if len(stats.samples) < 2 and sample_keys:
                        sample = {k: defaults.get(k) for k in sample_keys}
                        sample["qm_id"] = _mask(qm_id)
                        stats.samples.append(sample)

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
    except Exception as exc:  # noqa: BLE001
        sync.last_error = f"{type(exc).__name__}: {exc}"[:2000]
        sync.save(update_fields=["last_error", "updated_at"])
        stats.error = sync.last_error
        raise

    return stats


def _mask(value: str) -> str:
    value = value or ""
    if len(value) <= 8:
        return "****"
    return f"{value[:4]}…{value[-4:]}"
