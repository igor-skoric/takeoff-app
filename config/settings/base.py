"""Shared settings for Takeoff (test and prod)."""

from __future__ import annotations

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, []),
    QUICKMANAGE_BASE_URL=(str, "https://api.quickmanage.com"),
    QUICKMANAGE_TOKEN_URL=(str, ""),
    QUICKMANAGE_TOKEN_PATH=(str, "/auth/token"),
    QUICKMANAGE_CLIENT_ID=(str, ""),
    QUICKMANAGE_CLIENT_SECRET=(str, ""),
    QUICKMANAGE_INTEGRATION_KEY=(str, ""),
)

# Load .env from project root when present (never commit real .env).
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY", default="django-insecure-change-me-in-env")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "quickmanage",
    "employees",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "config.middleware.SuperuserOnlyMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "quickmanage.context_processors.last_sync",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Prefer DATABASE_URL when set; otherwise SQLite under the project root.
if env("DATABASE_URL", default=""):
    DATABASES = {"default": env.db("DATABASE_URL")}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation.MinimumLengthValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation.CommonPasswordValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation.NumericPasswordValidator"
        ),
    },
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Europe/Belgrade"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# All app URLs require an authenticated superuser (login page is exempt).
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "/trips/"
LOGOUT_REDIRECT_URL = "/accounts/login/"


# QuickManage TMS API.
# Per-company secrets: QM_<SLUG>_CLIENT_ID / QM_<SLUG>_CLIENT_SECRET in .env
# (read via os.environ in quickmanage.companies — not Django settings fields).
# Token: POST {base}/auth/token with JSON {client_id, client_secret} → Bearer JWT.
QUICKMANAGE_BASE_URL = env("QUICKMANAGE_BASE_URL").rstrip("/")
QUICKMANAGE_TOKEN_URL = env("QUICKMANAGE_TOKEN_URL")
QUICKMANAGE_TOKEN_PATH = env("QUICKMANAGE_TOKEN_PATH")
# Optional single-company fallback (prefer QM_<SLUG>_* for the six companies).
QUICKMANAGE_CLIENT_ID = env("QUICKMANAGE_CLIENT_ID")
QUICKMANAGE_CLIENT_SECRET = env("QUICKMANAGE_CLIENT_SECRET")
QUICKMANAGE_INTEGRATION_KEY = env("QUICKMANAGE_INTEGRATION_KEY")
# Docs unlock only (never log): QUICKMANAGE_APIDOG_PASSWORD
