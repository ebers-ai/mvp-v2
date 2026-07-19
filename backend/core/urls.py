"""URL routing for the backend project."""

from __future__ import annotations

from django.contrib import admin
from django.urls import include, path

from workflow import auth_views


urlpatterns = [
    path("admin/", admin.site.urls),
    path("auth/register/", auth_views.register, name="auth-register"),
    path("auth/jwt/", auth_views.jwt_login, name="auth-jwt-login"),
    path("auth/jwt/refresh/", auth_views.jwt_refresh, name="auth-jwt-refresh"),
    path("auth/me/", auth_views.me, name="auth-me"),
    path("workflow/", include("workflow.urls")),
]
