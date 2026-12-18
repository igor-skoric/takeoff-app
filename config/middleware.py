"""Access middleware: authenticated non-superusers cannot use the app."""

from __future__ import annotations

from django.contrib.auth import logout
from django.shortcuts import redirect
from django.urls import reverse


class SuperuserOnlyMiddleware:
    """Log out any authenticated non-superuser and send them to login."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (
            user is not None
            and user.is_authenticated
            and not (user.is_active and user.is_superuser)
        ):
            logout(request)
            login_path = reverse("login")
            if request.path != login_path:
                return redirect(login_path)
        return self.get_response(request)
