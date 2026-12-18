"""Probe QuickManage connectivity; fail gracefully without credentials."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from quickmanage.client import (
    QuickManageAPIError,
    QuickManageClient,
    QuickManageConfigError,
    _mask,
)
from quickmanage.companies import normalize_company_slug
from quickmanage.models import QuickManageCompany


class Command(BaseCommand):
    help = (
        "Check QuickManage welcome + optional token exchange. "
        "Use --company DRIVEGNS and --token once QM_<SLUG>_* are set."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--company",
            default="",
            help="Company slug (UPPERCASE), e.g. DRIVEGNS.",
        )
        parser.add_argument(
            "--list-companies",
            action="store_true",
            help="List companies and whether .env oauth keys are set (no secrets).",
        )
        parser.add_argument(
            "--require-auth",
            action="store_true",
            help="Exit non-zero if OAuth credentials are missing in .env.",
        )
        parser.add_argument(
            "--token",
            action="store_true",
            help="Call POST /auth/token and report success (masks token).",
        )
        parser.add_argument(
            "--search-trips",
            action="store_true",
            help="After token, POST /x/trips/search {} as authenticated smoke.",
        )

    def handle(self, *args, **options) -> None:
        if options["list_companies"]:
            qs = QuickManageCompany.objects.order_by("slug")
            if not qs.exists():
                self.stdout.write(
                    "No QuickManageCompany rows yet. Run: python manage.py qm_seed_companies"
                )
                return
            for company in qs:
                flag = "active" if company.is_active else "inactive"
                oauth = "oauth=yes" if company.has_oauth_credentials else "oauth=no"
                self.stdout.write(
                    f"  {company.slug:12}  {flag:8}  {oauth:9}  "
                    f"{company.env_client_id_key} / {company.env_client_secret_key}  "
                    f"{company.name}"
                )
            return

        slug = normalize_company_slug(options["company"] or "")
        try:
            if slug:
                client = QuickManageClient.for_company(slug)
                self.stdout.write(
                    f"Company: {client.credentials.company_name} ({slug})"
                )
            else:
                client = QuickManageClient()
                self.stdout.write(
                    "Company: (none — using optional QUICKMANAGE_CLIENT_* defaults)"
                )
        except QuickManageConfigError as exc:
            self.stderr.write(self.style.ERROR(str(exc)))
            raise SystemExit(2) from exc

        creds = client.credentials
        self.stdout.write(f"Source: {creds.source}")
        self.stdout.write(f"Base URL: {creds.base_url or '(empty)'}")
        self.stdout.write(f"Token URL: {creds.token_url}")
        if creds.client_id_env_key:
            self.stdout.write(
                f"Env keys: {creds.client_id_env_key} / {creds.client_secret_env_key}"
            )
        self.stdout.write(
            f"OAuth client_id/secret: "
            f"{'configured' if creds.has_oauth_credentials else 'MISSING'}"
        )

        try:
            welcome = client.get_welcome()
            self.stdout.write(self.style.SUCCESS(f"Welcome OK: {welcome}"))
        except (QuickManageConfigError, QuickManageAPIError) as exc:
            self.stderr.write(self.style.ERROR(f"Welcome failed: {exc}"))
            raise SystemExit(1) from exc

        if options["require_auth"] or options["token"] or options["search_trips"]:
            try:
                client.require_credentials()
            except QuickManageConfigError as exc:
                self.stderr.write(self.style.WARNING(str(exc)))
                raise SystemExit(2) from exc
            if options["require_auth"] and not options["token"] and not options["search_trips"]:
                self.stdout.write(self.style.SUCCESS("Credentials present in .env."))

        if options["token"] or options["search_trips"]:
            try:
                token = client.ensure_access_token(force=True)
                expire = client._token_expire
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Token OK: {_mask(token)} expire={expire or '(none)'}"
                    )
                )
            except (QuickManageConfigError, QuickManageAPIError) as exc:
                self.stderr.write(self.style.ERROR(f"Token failed: {exc}"))
                raise SystemExit(3) from exc

        if options["search_trips"]:
            try:
                body = client.search_trips({})
                # Summarize without dumping PII/loads
                summary = _summarize_search(body)
                self.stdout.write(self.style.SUCCESS(f"Trips search OK: {summary}"))
            except (QuickManageConfigError, QuickManageAPIError) as exc:
                self.stderr.write(self.style.ERROR(f"Trips search failed: {exc}"))
                raise SystemExit(4) from exc

        if not creds.has_any_auth and not options["token"]:
            if creds.company_slug:
                self.stdout.write(
                    self.style.WARNING(
                        f"Fill {creds.client_id_env_key} and "
                        f"{creds.client_secret_env_key} in .env (see .env.example)."
                    )
                )
            else:
                self.stdout.write(
                    self.style.WARNING(
                        "Pass --company DRIVEGNS (etc.) after filling QM_<SLUG>_* in .env."
                    )
                )


def _summarize_search(body: object) -> str:
    if not isinstance(body, dict):
        return f"type={type(body).__name__}"
    data = body.get("data")
    message = body.get("message")
    if isinstance(data, list):
        return f"message={message!r} rows={len(data)}"
    if isinstance(data, dict):
        keys = sorted(data.keys())
        count = data.get("total") or data.get("count") or data.get("size")
        return f"message={message!r} data_keys={keys} countish={count}"
    return f"message={message!r} data_type={type(data).__name__}"
