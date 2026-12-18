"""Superuser-only auth helpers for Takeoff."""

from __future__ import annotations

from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.core.exceptions import ValidationError
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect


def is_superuser(user) -> bool:
    return bool(user.is_authenticated and user.is_active and user.is_superuser)


def superuser_required(view):
    """Require an active superuser; others are sent to LOGIN_URL."""
    return user_passes_test(is_superuser)(view)


class SuperuserAuthenticationForm(AuthenticationForm):
    """Reject valid passwords for accounts that are not superusers."""

    error_messages = {
        **AuthenticationForm.error_messages,
        "not_superuser": "Please enter a correct username and password.",
    }

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_superuser:
            raise ValidationError(
                self.error_messages["not_superuser"],
                code="not_superuser",
            )


@method_decorator(csrf_protect, name="dispatch")
class SuperuserLoginView(LoginView):
    template_name = "registration/login.html"
    authentication_form = SuperuserAuthenticationForm
    redirect_authenticated_user = True
