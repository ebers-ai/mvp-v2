"""URL routing for the backend project."""

from __future__ import annotations

from django.contrib import admin
from django.urls import include, path


urlpatterns = [
    path("admin/", admin.site.urls),
    path("control-review/", include("control_review.urls")),
]
