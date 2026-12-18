"""Print per-dispatcher trip aggregations (unified across companies by default)."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from quickmanage.companies import normalize_company_slug
from quickmanage.import_entities import DISPATCHER_MATCH_RULE, dispatcher_stats


class Command(BaseCommand):
    help = (
        "Aggregate trips by merged dispatcher identity: count, gross, miles, rpm. "
        "Default = all companies."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--company",
            default="",
            help="Optional company slug filter (default: all companies).",
        )
        parser.add_argument("--limit", type=int, default=25)
        parser.add_argument(
            "--breakdown",
            action="store_true",
            help="Print per-company lines under each dispatcher.",
        )

    def handle(self, *args, **options) -> None:
        raw = (options["company"] or "").strip()
        try:
            if not raw or raw.upper() in {"ALL", "*"}:
                company, rows = dispatcher_stats(None)
                label = "ALL companies"
            else:
                slug = normalize_company_slug(raw)
                company, rows = dispatcher_stats(slug)
                label = company.slug
        except Exception as exc:  # noqa: BLE001
            raise CommandError(str(exc)) from exc

        self.stdout.write(self.style.NOTICE(f"Dispatcher stats — {label}"))
        self.stdout.write(DISPATCHER_MATCH_RULE)
        self.stdout.write(
            f"{'name':28} {'match':11} {'cos':>3} {'trips':>6} "
            f"{'gross':>12} {'miles':>10} {'rpm':>8}"
        )
        for row in rows[: options["limit"]]:
            name = (row["name"] or row["booked_by_id"][:8] + "…")[:28]
            rpm = f"{row['rpm']:.2f}" if row["rpm"] is not None else "—"
            self.stdout.write(
                f"{name:28} {row['match']:11} {len(row['companies']):3d} "
                f"{row['trip_count']:6d} "
                f"{float(row['gross']):12.2f} {float(row['miles']):10.2f} {rpm:>8}"
            )
            if options["breakdown"] and len(row["by_company"]) > 1:
                for c in row["by_company"]:
                    crpm = f"{c['rpm']:.2f}" if c["rpm"] is not None else "—"
                    self.stdout.write(
                        f"  ↳ {c['company']:24} {'':11} {'':>3} "
                        f"{c['trip_count']:6d} "
                        f"{float(c['gross']):12.2f} {float(c['miles']):10.2f} {crpm:>8}"
                    )
        self.stdout.write(f"Total dispatchers: {len(rows)}")
