"""cPanel Passenger entrypoint.

On shared hosting, point the Python app to this file (or config.wsgi).
Ensure DJANGO_ENV=prod and secrets are set in the host environment / .env.
"""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_ENV", "prod")

from config.wsgi import application  # noqa: E402
