"""Run the same unified QuickManage sync as the Sync button."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from quickmanage.sync_run import format_sync_flash, run_quickmanage_sync


class Command(BaseCommand):
    help = (
        "Unified QuickManage sync for all seeded companies (entities + trips). "
        "Empty DB / no SyncState bookmark: full trip import from 2025-01-01. "
        "Later runs: incremental updated_at + recent schedule_date. "
        "Same logic as the in-app Sync button."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--page-size", type=int, default=100)
        parser.add_argument(
            "--no-raw",
            action="store_true",
            help="Do not store raw JSON on Trip.raw.",
        )

    def handle(self, *args, **options) -> None:
        result = run_quickmanage_sync(
            page_size=options["page_size"],
            store_raw=not options["no_raw"],
        )
        summary = format_sync_flash(result)
        modes = result.get("mode_trips") or {}
        if modes:
            mode_bits = " ".join(f"{slug}={mode}" for slug, mode in sorted(modes.items()))
            self.stdout.write(f"trip_modes: {mode_bits}")
        if result.get("ok"):
            self.stdout.write(self.style.SUCCESS(summary))
            return
        self.stderr.write(self.style.ERROR(summary))
        for err in (result.get("errors") or [])[:10]:
            self.stderr.write(self.style.ERROR(f"  {err}"))
        raise CommandError("QuickManage sync finished with errors.")
