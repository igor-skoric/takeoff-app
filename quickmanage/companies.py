"""Canonical QuickManage company codes and .env key helpers.

Slugs in the DB are UPPERCASE (DRIVEGNS, …). Secrets live only in .env:

    QM_<SLUG>_CLIENT_ID
    QM_<SLUG>_CLIENT_SECRET

Never put real secrets in the database, chat, or git.
"""

from __future__ import annotations

import os
from typing import NamedTuple


class CompanySeed(NamedTuple):
    slug: str
    name: str


# Canonical registry — keep in sync with .env.example / seed command.
COMPANY_SEEDS: tuple[CompanySeed, ...] = (
    CompanySeed("DRIVEGNS", "DriveGNS"),
    CompanySeed("TRIUMPH", "Triumph"),
    CompanySeed("OCEAN7", "Ocean7"),
    CompanySeed("MODE", "Mode"),
    CompanySeed("ILIM", "Ilim"),
    CompanySeed("FERRUM", "Ferrum"),
)

KNOWN_SLUGS: frozenset[str] = frozenset(c.slug for c in COMPANY_SEEDS)


def normalize_company_slug(slug: str) -> str:
    """Normalize user/CLI input to the canonical UPPERCASE slug."""
    return (slug or "").strip().upper()


def env_client_id_key(slug: str) -> str:
    return f"QM_{normalize_company_slug(slug)}_CLIENT_ID"


def env_client_secret_key(slug: str) -> str:
    return f"QM_{normalize_company_slug(slug)}_CLIENT_SECRET"


def read_company_env_credentials(slug: str) -> tuple[str, str]:
    """Return (client_id, client_secret) from process env / .env (already loaded)."""
    code = normalize_company_slug(slug)
    client_id = (os.environ.get(env_client_id_key(code), "") or "").strip()
    client_secret = (os.environ.get(env_client_secret_key(code), "") or "").strip()
    return client_id, client_secret
