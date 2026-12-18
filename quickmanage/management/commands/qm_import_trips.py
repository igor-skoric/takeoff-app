"""Import QuickManage trips into local Trip rows (secure CLI; no web UI)."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from quickmanage.companies import COMPANY_SEEDS, normalize_company_slug
from quickmanage.import_trips import import_company_trips
from quickmanage.models import QuickManageCompany, Trip


class Command(BaseCommand):
    help = (
        "Import trips via POST /x/trips/search (paginated). "
        "Prefer --schedule-after YYYY-MM-DD for a bounded first sync."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--company",
            default="",
            help="Single slug (e.g. DRIVEGNS). Omit with --all for every seeded company.",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            help="Import for all active companies in COMPANY_SEEDS order.",
        )
        parser.add_argument(
            "--schedule-after",
            default="",
            help="Filter schedule_date date_is_after (YYYY-MM-DD).",
        )
        parser.add_argument(
            "--schedule-before",
            default="",
            help="Filter schedule_date date_is_before (YYYY-MM-DD).",
        )
        parser.add_argument("--page-size", type=int, default=100)
        parser.add_argument(
            "--max-pages",
            type=int,
            default=20,
            help="Safety cap (default 20). Use 0 for unlimited (careful).",
        )
        parser.add_argument(
            "--no-raw",
            action="store_true",
            help="Do not store raw JSON on Trip.raw.",
        )

    def handle(self, *args, **options) -> None:
        slugs = self._resolve_slugs(options)
        schedule_after = (options["schedule_after"] or "").strip() or None
        schedule_before = (options["schedule_before"] or "").strip() or None
        max_pages = options["max_pages"]
        if max_pages == 0:
            max_pages = None

        totals = {"fetched": 0, "created": 0, "updated": 0}
        for slug in slugs:
            self.stdout.write(self.style.NOTICE(f"=== {slug} ==="))
            try:
                company = QuickManageCompany.get_active(slug)
            except QuickManageCompany.DoesNotExist as exc:
                raise CommandError(
                    f"Missing active company {slug}. Run qm_seed_companies."
                ) from exc
            try:
                stats = import_company_trips(
                    company,
                    schedule_after=schedule_after,
                    schedule_before=schedule_before,
                    page_size=options["page_size"],
                    max_pages=max_pages,
                    store_raw=not options["no_raw"],
                )
            except Exception as exc:  # noqa: BLE001
                self.stderr.write(self.style.ERROR(f"{slug} FAILED: {exc}"))
                continue

            db_count = Trip.objects.filter(company=company).count()
            self.stdout.write(
                f"filter: {stats.filter_note}\n"
                f"api_count={stats.api_count} pages={stats.pages} "
                f"fetched={stats.fetched} created={stats.created} "
                f"updated={stats.updated} skipped={stats.skipped} "
                f"missing_id={stats.missing_id}\n"
                f"field coverage (of fetched): "
                f"hauling_rate={stats.with_hauling_rate} "
                f"miles={stats.with_miles} booked_by={stats.with_booked_by}\n"
                f"db_trips_for_company={db_count}"
            )
            for i, sample in enumerate(stats.samples, 1):
                self.stdout.write(f"  sample[{i}]: {sample}")
            totals["fetched"] += stats.fetched
            totals["created"] += stats.created
            totals["updated"] += stats.updated

        self.stdout.write(
            self.style.SUCCESS(
                f"Done. fetched={totals['fetched']} "
                f"created={totals['created']} updated={totals['updated']}"
            )
        )

    def _resolve_slugs(self, options) -> list[str]:
        if options["all"]:
            return [c.slug for c in COMPANY_SEEDS]
        slug = normalize_company_slug(options["company"] or "")
        if not slug:
            raise CommandError("Pass --company SLUG or --all.")
        return [slug]
