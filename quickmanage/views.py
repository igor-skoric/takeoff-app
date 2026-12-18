"""Status views that fail gracefully without credentials."""

from __future__ import annotations

from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET

from config.auth import superuser_required

from .client import (
    QuickManageAPIError,
    QuickManageClient,
    QuickManageConfigError,
    QuickManageCredentials,
)
from .companies import normalize_company_slug
from .context_processors import sync_stamp_value
from .models import QuickManageCompany


def _company_summary(company: QuickManageCompany) -> dict:
    return {
        "name": company.name,
        "slug": company.slug,
        "is_active": company.is_active,
        "oauth_credentials_configured": company.has_oauth_credentials,
        "base_url": company.effective_base_url,
        "env_client_id_key": company.env_client_id_key,
        "env_client_secret_key": company.env_client_secret_key,
    }


@superuser_required
@require_GET
def last_sync_stamp(request: HttpRequest) -> JsonResponse:
    """Tiny auth-only stamp so TV pages can reload when cron sync finishes."""
    return JsonResponse({"last_sync_at": sync_stamp_value()})


@superuser_required
@require_GET
def status(request: HttpRequest) -> JsonResponse:
    """Report QuickManage config; optional ``?company=DRIVEGNS`` selects a company."""
    slug = normalize_company_slug(request.GET.get("company") or "")
    companies = list(
        QuickManageCompany.objects.filter(is_active=True).order_by("slug")
    )
    payload: dict = {
        "service": "quickmanage",
        "companies_active": [_company_summary(c) for c in companies],
        "companies_active_count": len(companies),
        "credentials_note": (
            "Secrets live in .env as QM_<SLUG>_CLIENT_ID / QM_<SLUG>_CLIENT_SECRET. "
            "Never returned in this JSON."
        ),
    }

    if slug:
        try:
            creds = QuickManageCredentials.for_company_slug(slug)
        except QuickManageConfigError as exc:
            payload["error"] = str(exc)
            return JsonResponse(payload, status=404)
        payload["selected"] = {
            "source": creds.source,
            "slug": creds.company_slug,
            "name": creds.company_name,
            "base_url": creds.base_url,
            "oauth_credentials_configured": creds.has_oauth_credentials,
            "env_client_id_key": creds.client_id_env_key,
            "env_client_secret_key": creds.client_secret_env_key,
        }
    else:
        creds = QuickManageCredentials.from_settings()
        payload["selected"] = {
            "source": "settings",
            "note": (
                "No ?company= slug; using optional QUICKMANAGE_CLIENT_* defaults. "
                "Prefer ?company=DRIVEGNS (etc.) with QM_<SLUG>_* in .env."
            ),
            "base_url": creds.base_url,
            "oauth_credentials_configured": creds.has_oauth_credentials,
        }

    try:
        welcome = QuickManageClient(creds).get_welcome()
        payload["welcome"] = welcome
        payload["welcome_ok"] = True
    except (QuickManageConfigError, QuickManageAPIError) as exc:
        payload["welcome_ok"] = False
        payload["welcome_error"] = str(exc)

    if not creds.has_any_auth:
        if creds.company_slug:
            payload["auth_note"] = (
                f"Fill {creds.client_id_env_key} and {creds.client_secret_env_key} "
                "in .env (see .env.example). Authenticated reads are skipped."
            )
        else:
            payload["auth_note"] = (
                "No credentials for this selection. Fill QM_<SLUG>_* in .env "
                "or pass ?company=DRIVEGNS."
            )
        return JsonResponse(payload, status=200)

    try:
        QuickManageClient(creds).require_credentials()
        payload["auth_ready"] = True
        payload["auth_note"] = (
            "Credentials present in env; OAuth token exchange still TODO until "
            "Apidog docs confirm the token endpoint."
        )
    except QuickManageConfigError as exc:
        payload["auth_ready"] = False
        payload["auth_error"] = str(exc)

    return JsonResponse(payload)
