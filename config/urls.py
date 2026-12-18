"""URL configuration for Takeoff."""

from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_not_required
from django.urls import include, path

from config.auth import SuperuserAuthenticationForm, SuperuserLoginView
from quickmanage.browse_views import (
    dispatcher_analytics,
    dispatcher_analytics_tv,
    dispatcher_analytics_tv_table,
    entity_list,
)
from quickmanage.trip_views import home, trip_list

admin.site.has_permission = lambda request: bool(
    request.user.is_active and request.user.is_superuser
)
admin.site.login_form = SuperuserAuthenticationForm

urlpatterns = [
    path("", home, name="home"),
    path("trips/", trip_list, name="trip-list"),
    path(
        "analytics/dispatchers/tv/",
        dispatcher_analytics_tv,
        name="dispatcher-analytics-tv",
    ),
    path(
        "analytics/dispatchers/tv/table/",
        dispatcher_analytics_tv_table,
        name="dispatcher-analytics-tv-table",
    ),
    path("analytics/dispatchers/", dispatcher_analytics, name="dispatcher-analytics"),
    path("browse/<str:entity>/", entity_list, name="entity-list"),
    path(
        "accounts/login/",
        login_not_required(SuperuserLoginView.as_view()),
        name="login",
    ),
    path(
        "accounts/logout/",
        auth_views.LogoutView.as_view(),
        name="logout",
    ),
    path("admin/", admin.site.urls),
    path("quickmanage/", include("quickmanage.urls")),
]
