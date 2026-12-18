"""HTTP client for QuickManage TMS API.

Auth (from Apidog Access Token docs):

- ``POST {base}/auth/token``
- JSON body: ``client_id``, ``client_secret``
- Response: ``data.access_token``, ``data.expire``
- Subsequent calls: ``Authorization: Bearer <access_token>``

Per-company secrets live in ``.env`` as ``QM_<SLUG>_CLIENT_ID`` / ``_CLIENT_SECRET``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import requests
from django.conf import settings
from django.utils.dateparse import parse_datetime

from .companies import (
    env_client_id_key,
    env_client_secret_key,
    normalize_company_slug,
    read_company_env_credentials,
)
from .models import QuickManageCompany


class QuickManageError(Exception):
    """Base error for QuickManage client failures."""


class QuickManageConfigError(QuickManageError):
    """Missing or incomplete credentials / configuration."""


class QuickManageAPIError(QuickManageError):
    """Upstream API returned an error response."""

    def __init__(self, message: str, *, status_code: int | None = None, body: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


@dataclass(frozen=True)
class QuickManageCredentials:
    base_url: str
    client_id: str
    client_secret: str
    integration_key: str = ""
    company_slug: str = ""
    company_name: str = ""
    source: str = "settings"  # "company_env" | "settings"
    client_id_env_key: str = ""
    client_secret_env_key: str = ""

    @classmethod
    def from_settings(cls) -> QuickManageCredentials:
        """Optional single-company defaults from .env (dev fallback only)."""
        return cls(
            base_url=getattr(settings, "QUICKMANAGE_BASE_URL", "").rstrip("/"),
            client_id=(getattr(settings, "QUICKMANAGE_CLIENT_ID", "") or "").strip(),
            client_secret=(getattr(settings, "QUICKMANAGE_CLIENT_SECRET", "") or "").strip(),
            integration_key=(
                getattr(settings, "QUICKMANAGE_INTEGRATION_KEY", "") or ""
            ).strip(),
            source="settings",
            client_id_env_key="QUICKMANAGE_CLIENT_ID",
            client_secret_env_key="QUICKMANAGE_CLIENT_SECRET",
        )

    @classmethod
    def from_company(cls, company: QuickManageCompany) -> QuickManageCredentials:
        client_id, client_secret = company.read_env_credentials()
        return cls(
            base_url=company.effective_base_url,
            client_id=client_id,
            client_secret=client_secret,
            company_slug=company.slug,
            company_name=company.name,
            source="company_env",
            client_id_env_key=company.env_client_id_key,
            client_secret_env_key=company.env_client_secret_key,
        )

    @classmethod
    def for_company_slug(cls, slug: str) -> QuickManageCredentials:
        code = normalize_company_slug(slug)
        try:
            company = QuickManageCompany.get_active(code)
        except QuickManageCompany.DoesNotExist as exc:
            raise QuickManageConfigError(
                f"No active QuickManageCompany with slug={code!r}. "
                "Run: python manage.py qm_seed_companies"
            ) from exc
        return cls.from_company(company)

    @property
    def has_oauth_credentials(self) -> bool:
        return bool(self.client_id and self.client_secret)

    @property
    def has_integration_key(self) -> bool:
        return bool(self.integration_key)

    @property
    def has_any_auth(self) -> bool:
        return self.has_oauth_credentials or self.has_integration_key

    @property
    def token_url(self) -> str:
        override = (getattr(settings, "QUICKMANAGE_TOKEN_URL", "") or "").strip()
        if override:
            return override.rstrip("/")
        path = (getattr(settings, "QUICKMANAGE_TOKEN_PATH", "") or "/auth/token").strip()
        if not path.startswith("/"):
            path = f"/{path}"
        return f"{self.base_url.rstrip('/')}{path}"


def resolve_credentials(
    *,
    company: QuickManageCompany | None = None,
    company_slug: str | None = None,
    credentials: QuickManageCredentials | None = None,
) -> QuickManageCredentials:
    """Pick credentials: explicit → company → slug → .env single defaults."""
    if credentials is not None:
        return credentials
    if company is not None:
        return QuickManageCredentials.from_company(company)
    if company_slug:
        return QuickManageCredentials.for_company_slug(company_slug)
    return QuickManageCredentials.from_settings()


class QuickManageClient:
    """Thin wrapper around QuickManage HTTP endpoints."""

    def __init__(
        self,
        credentials: QuickManageCredentials | None = None,
        *,
        company: QuickManageCompany | None = None,
        company_slug: str | None = None,
        session: requests.Session | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.credentials = resolve_credentials(
            company=company,
            company_slug=company_slug,
            credentials=credentials,
        )
        self.session = session or requests.Session()
        self.timeout = timeout
        self._access_token: str | None = None
        self._token_expire: datetime | None = None

    @classmethod
    def for_company(cls, company: QuickManageCompany | str, **kwargs) -> QuickManageClient:
        """Build a client for a company model instance or slug string."""
        if isinstance(company, QuickManageCompany):
            return cls(company=company, **kwargs)
        return cls(company_slug=company, **kwargs)

    def require_credentials(self) -> None:
        """Raise a clear error when secrets are still empty in .env."""
        if not self.credentials.base_url:
            raise QuickManageConfigError(
                "QuickManage base URL is empty. Set company.base_url or "
                "QUICKMANAGE_BASE_URL in .env."
            )
        if not self.credentials.has_oauth_credentials:
            if self.credentials.company_slug:
                id_key = self.credentials.client_id_env_key or env_client_id_key(
                    self.credentials.company_slug
                )
                secret_key = self.credentials.client_secret_env_key or env_client_secret_key(
                    self.credentials.company_slug
                )
                raise QuickManageConfigError(
                    f"Missing .env credentials for {self.credentials.company_slug}. "
                    f"Set {id_key} and {secret_key} (see .env.example)."
                )
            raise QuickManageConfigError(
                "QuickManage credentials are not configured. "
                "Prefer QM_<SLUG>_CLIENT_ID / QM_<SLUG>_CLIENT_SECRET in .env."
            )

    def ensure_access_token(self, *, force: bool = False) -> str:
        """Obtain (or reuse) a bearer token via POST /auth/token.

        Apidog: JSON body with client_id + client_secret; response data.access_token.
        Not a standard OAuth2 form grant; no scopes documented.
        """
        self.require_credentials()
        if (
            not force
            and self._access_token
            and self._token_expire
            and self._token_expire > datetime.now(timezone.utc)
        ):
            return self._access_token

        url = self.credentials.token_url
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        payload = {
            "client_id": self.credentials.client_id,
            "client_secret": self.credentials.client_secret,
        }
        try:
            response = self.session.post(
                url, headers=headers, json=payload, timeout=self.timeout
            )
        except requests.RequestException as exc:
            raise QuickManageAPIError(f"Network error calling {url}: {exc}") from exc

        try:
            body: Any = response.json()
        except ValueError:
            body = response.text

        if response.status_code >= 400:
            message = body.get("message") if isinstance(body, dict) else str(body)
            raise QuickManageAPIError(
                f"Token request failed HTTP {response.status_code}: {message}",
                status_code=response.status_code,
                body=_redact_body(body),
            )

        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict) or not data.get("access_token"):
            raise QuickManageAPIError(
                "Token response missing data.access_token",
                status_code=response.status_code,
                body=_redact_body(body),
            )

        token = str(data["access_token"])
        expire_raw = data.get("expire")
        expire_dt = None
        if isinstance(expire_raw, str) and expire_raw:
            expire_dt = parse_datetime(expire_raw)
            if expire_dt is not None and expire_dt.tzinfo is None:
                expire_dt = expire_dt.replace(tzinfo=timezone.utc)
        self._access_token = token
        self._token_expire = expire_dt
        return token

    def _auth_headers(self, *, authenticated: bool = True) -> dict[str, str]:
        headers: dict[str, str] = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if authenticated:
            token = self.ensure_access_token()
            headers["Authorization"] = f"Bearer {token}"
        if self.credentials.has_integration_key:
            headers["X-TOKEN"] = self.credentials.integration_key
        return headers

    def get_welcome(self) -> dict[str, Any]:
        """Unauthenticated health/read stub: GET / on the API host."""
        if not self.credentials.base_url:
            raise QuickManageConfigError("QuickManage base URL is empty.")
        url = f"{self.credentials.base_url}/"
        try:
            response = self.session.get(url, timeout=self.timeout)
        except requests.RequestException as exc:
            raise QuickManageAPIError(f"Network error calling {url}: {exc}") from exc

        try:
            body: Any = response.json()
        except ValueError:
            body = response.text

        if response.status_code >= 400:
            raise QuickManageAPIError(
                f"Welcome endpoint failed with HTTP {response.status_code}",
                status_code=response.status_code,
                body=body,
            )
        if not isinstance(body, dict):
            return {"raw": body}
        return body

    def request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        authenticated: bool = True,
    ) -> Any:
        """Authenticated HTTP helper for Apidog paths (e.g. /x/trips/search)."""
        if authenticated:
            self.require_credentials()
        path = path if path.startswith("/") else f"/{path}"
        url = f"{self.credentials.base_url}{path}"
        headers = self._auth_headers(authenticated=authenticated)
        try:
            response = self.session.request(
                method.upper(),
                url,
                headers=headers,
                json=json,
                params=params,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise QuickManageAPIError(f"Network error calling {url}: {exc}") from exc

        try:
            body: Any = response.json()
        except ValueError:
            body = response.text

        if response.status_code >= 400:
            message = body.get("message") if isinstance(body, dict) else str(body)
            raise QuickManageAPIError(
                f"{method.upper()} {path} failed HTTP {response.status_code}: {message}",
                status_code=response.status_code,
                body=_redact_body(body),
            )
        return body

    def get(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        return self.request("GET", path, params=params)

    def post(self, path: str, *, json: dict[str, Any] | None = None) -> Any:
        return self.request("POST", path, json=json)

    def search_trips(self, payload: dict[str, Any] | None = None) -> Any:
        """POST /x/trips/search.

        Preferred body (Apidog)::

            {"query": "", "filters": [...], "page": 0, "page_size": 100}

        Empty ``{}`` also works for a default first page (observed).
        Date filters: ``schedule_date`` with ``date_is_after`` / ``date_is_before``
        / ``date_is_on`` / ``date_between`` (values ``yyyy-mm-dd``).
        """
        return self.post("/x/trips/search", json=payload if payload is not None else {})


def _redact_body(body: Any) -> Any:
    """Avoid retaining raw tokens in exception payloads when possible."""
    if not isinstance(body, dict):
        return body
    redacted = dict(body)
    data = redacted.get("data")
    if isinstance(data, dict) and "access_token" in data:
        data = dict(data)
        token = str(data.get("access_token") or "")
        data["access_token"] = _mask(token)
        redacted["data"] = data
    return redacted


def _mask(value: str) -> str:
    value = value or ""
    if len(value) <= 8:
        return "****"
    return f"{value[:4]}…{value[-4:]} (len={len(value)})"
