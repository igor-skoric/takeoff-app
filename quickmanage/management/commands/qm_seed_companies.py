"""Register the six known QuickManage companies (metadata only)."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from quickmanage.companies import COMPANY_SEEDS
from quickmanage.models import QuickManageCompany


class Command(BaseCommand):
    help = (
        "Upsert the canonical QuickManage companies (DRIVEGNS, TRIUMPH, …). "
        "Does not touch secrets — those belong in .env."
    )

    def handle(self, *args, **options) -> None:
        created_n = 0
        updated_n = 0
        for seed in COMPANY_SEEDS:
            company, created = QuickManageCompany.objects.update_or_create(
                slug=seed.slug,
                defaults={
                    "name": seed.name,
                    "is_active": True,
                },
            )
            if created:
                created_n += 1
            else:
                updated_n += 1
            oauth = "yes" if company.has_oauth_credentials else "no"
            self.stdout.write(
                f"  {company.slug:12}  oauth_in_env={oauth:3}  "
                f"{company.env_client_id_key} / {company.env_client_secret_key}"
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Done. created={created_n} updated={updated_n}. "
                "Paste secrets into .env only (never into chat/DB)."
            )
        )
