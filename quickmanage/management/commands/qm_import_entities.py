"""Import users/drivers/customers/trucks/trailers from QM search APIs."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from quickmanage.companies import COMPANY_SEEDS, normalize_company_slug
from quickmanage.import_entities import ENTITY_SPECS, import_entity, link_trips_to_users
from quickmanage.models import QuickManageCompany


class Command(BaseCommand):
    help = "Import QM entities via /x/<entity>/search (paginated)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--type",
            dest="entity",
            default="",
            help=f"One of: {', '.join(sorted(ENTITY_SPECS))} (or omit with --all-types).",
        )
        parser.add_argument(
            "--all-types",
            action="store_true",
            help="Import all entity types.",
        )
        parser.add_argument("--company", default="", help="Single company slug.")
        parser.add_argument("--all-companies", action="store_true")
        parser.add_argument("--page-size", type=int, default=100)
        parser.add_argument("--max-pages", type=int, default=20)
        parser.add_argument("--no-raw", action="store_true")
        parser.add_argument(
            "--link-trips",
            action="store_true",
            help="After users import, link Trip.booked_by_user FKs.",
        )

    def handle(self, *args, **options) -> None:
        companies = self._companies(options)
        entities = self._entities(options)
        for slug in companies:
            company = QuickManageCompany.get_active(slug)
            self.stdout.write(self.style.NOTICE(f"=== {slug} ==="))
            for entity in entities:
                try:
                    stats = import_entity(
                        company,
                        entity,
                        page_size=options["page_size"],
                        max_pages=None if options["max_pages"] == 0 else options["max_pages"],
                        store_raw=not options["no_raw"],
                    )
                except Exception as exc:  # noqa: BLE001
                    self.stderr.write(self.style.ERROR(f"  {entity} FAILED: {exc}"))
                    continue
                self.stdout.write(
                    f"  {entity}: api_count={stats.api_count} pages={stats.pages} "
                    f"fetched={stats.fetched} created={stats.created} "
                    f"updated={stats.updated} skipped={stats.skipped}"
                )
                for sample in stats.samples:
                    self.stdout.write(f"    sample: {sample}")
            if options["link_trips"] or "users" in entities:
                link = link_trips_to_users(company)
                self.stdout.write(
                    f"  trip→user links: linked={link['linked']} "
                    f"still_unlinked={link['still_unlinked']}"
                )

    def _companies(self, options) -> list[str]:
        if options["all_companies"]:
            return [c.slug for c in COMPANY_SEEDS]
        slug = normalize_company_slug(options["company"] or "")
        if not slug:
            raise CommandError("Pass --company SLUG or --all-companies.")
        return [slug]

    def _entities(self, options) -> list[str]:
        if options["all_types"]:
            return list(ENTITY_SPECS.keys())
        entity = (options["entity"] or "").lower().strip()
        if not entity:
            raise CommandError("Pass --type NAME or --all-types.")
        if entity not in ENTITY_SPECS:
            raise CommandError(f"Unknown type {entity}. Choose: {sorted(ENTITY_SPECS)}")
        return [entity]
