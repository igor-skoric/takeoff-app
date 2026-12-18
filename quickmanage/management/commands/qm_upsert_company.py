"""Upsert a QuickManage company metadata row (no secrets)."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from quickmanage.companies import normalize_company_slug
from quickmanage.models import QuickManageCompany


class Command(BaseCommand):
    help = (
        "Upsert QuickManageCompany metadata by slug. "
        "Secrets stay in .env (QM_<SLUG>_CLIENT_ID / _CLIENT_SECRET)."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--name", required=True, help="Display name.")
        parser.add_argument(
            "--slug",
            required=True,
            help="UPPERCASE company code (e.g. DRIVEGNS).",
        )
        parser.add_argument(
            "--base-url",
            default="",
            help="Optional per-company API base URL override.",
        )
        parser.add_argument(
            "--inactive",
            action="store_true",
            help="Mark the company inactive.",
        )

    def handle(self, *args, **options) -> None:
        name = options["name"].strip()
        slug = normalize_company_slug(options["slug"])
        if not slug:
            raise CommandError("Pass --slug UPPERCASE company code.")

        company, created = QuickManageCompany.objects.get_or_create(
            slug=slug,
            defaults={"name": name},
        )
        company.name = name
        company.is_active = not options["inactive"]
        if options["base_url"]:
            company.base_url = options["base_url"].strip()

        company.full_clean()
        company.save()

        action = "Created" if created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(
                f"{action} QuickManageCompany slug={company.slug!r}. "
                f"oauth_in_env={'yes' if company.has_oauth_credentials else 'no'}."
            )
        )
        self.stdout.write(
            f"Put secrets in .env:\n"
            f"  {company.env_client_id_key}=\n"
            f"  {company.env_client_secret_key}="
        )
