from django.urls import path

from . import views
from .sync_views import quickmanage_sync

urlpatterns = [
    path("status/", views.status, name="quickmanage-status"),
    path("last-sync/", views.last_sync_stamp, name="quickmanage-last-sync"),
    path("sync/", quickmanage_sync, name="quickmanage-sync"),
]
