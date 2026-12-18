"""Production settings (DJANGO_ENV=prod). Requires real secrets in env."""

from .base import *  # noqa: F401,F403
from .base import env

# Production never runs with DEBUG, even if .env still has DEBUG=True.
DEBUG = False

# Fail closed if someone leaves the placeholder secret in prod.
if not SECRET_KEY or SECRET_KEY.startswith("django-insecure-"):  # noqa: F405
    raise ValueError(
        "SECRET_KEY must be set to a non-placeholder value when DJANGO_ENV=prod."
    )

_PROD_HOST = "ifta.rs.itbranch.rs"
if not ALLOWED_HOSTS:  # noqa: F405
    ALLOWED_HOSTS = [_PROD_HOST]
elif _PROD_HOST not in ALLOWED_HOSTS:  # noqa: F405
    ALLOWED_HOSTS = list(ALLOWED_HOSTS) + [_PROD_HOST]  # noqa: F405

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_TRUSTED_ORIGINS = env.list(
    "CSRF_TRUSTED_ORIGINS",
    default=[f"https://{_PROD_HOST}"],
)
if f"https://{_PROD_HOST}" not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS = list(CSRF_TRUSTED_ORIGINS) + [f"https://{_PROD_HOST}"]
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=False)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
