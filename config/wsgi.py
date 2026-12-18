"""WSGI config for Takeoff (cPanel Passenger / gunicorn / etc.)."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
# WSGI / Passenger is the deploy path; local runserver uses manage.py + DJANGO_ENV=test.
os.environ.setdefault("DJANGO_ENV", "prod")

application = get_wsgi_application()
