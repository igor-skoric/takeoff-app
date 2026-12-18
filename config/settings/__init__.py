"""Select settings module via DJANGO_ENV (test | prod). Default: test."""

from __future__ import annotations

import os

_env = os.environ.get("DJANGO_ENV", "test").strip().lower()

if _env in {"prod", "production"}:
    from .prod import *  # noqa: F401,F403
elif _env in {"test", "local", "dev", "development"}:
    from .test import *  # noqa: F401,F403
else:
    raise ValueError(
        f"Unknown DJANGO_ENV={_env!r}. Use 'test' (local) or 'prod'."
    )
