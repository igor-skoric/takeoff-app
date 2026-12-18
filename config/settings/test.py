"""Local / test settings (default when DJANGO_ENV=test)."""

from .base import *  # noqa: F401,F403

DEBUG = True

if not ALLOWED_HOSTS:  # noqa: F405
    ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

# Friendly insecure default only for local smoke tests; override via .env.
if SECRET_KEY.startswith("django-insecure-"):  # noqa: F405
    pass
