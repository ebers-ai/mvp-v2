"""Django settings for the backend project."""

from __future__ import annotations

import os
import sys
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BASE_DIR.parent

if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-backend-secret")
DEBUG = os.getenv("DJANGO_DEBUG", "true").strip().lower() in {"1", "true", "yes", "on"}
ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]
if "testserver" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append("testserver")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "workflow",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "core.urls"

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
            ],
        },
    },
]

WSGI_APPLICATION = "core.wsgi.application"

# DB_LIVE=true usa o Postgres já provisionado (DATABASE_URL_PIPELINE) como
# banco do Django - auth_user, PromptTemplate, PipelineRun etc. DB_LIVE=false
# (default) usa SQLite local, para dev sem depender de rede. Esse SQLite não
# é persistido em deploy (sem volume, arquivo vem do build da imagem) - por
# isso produção precisa de DB_LIVE=true, nunca do SQLite.
_DB_LIVE = os.getenv("DB_LIVE", "false").strip().lower() in {"1", "true", "yes", "on"}
_DATABASE_URL_PIPELINE = os.getenv("DATABASE_URL_PIPELINE", "").strip()

if _DB_LIVE and _DATABASE_URL_PIPELINE:
    from urllib.parse import urlparse

    _pg = urlparse(_DATABASE_URL_PIPELINE)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": _pg.path.lstrip("/"),
            "USER": _pg.username,
            "PASSWORD": _pg.password,
            "HOST": _pg.hostname,
            "PORT": _pg.port or 5432,
            "OPTIONS": {"sslmode": os.getenv("DB_SSLMODE", "prefer")},
            "CONN_MAX_AGE": int(os.getenv("PIPELINE_DB_CONN_MAX_AGE", "60")),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.getenv("DJANGO_SQLITE_PATH", str(BASE_DIR / "db.sqlite3")),
        }
    }

LANGUAGE_CODE = "en-us"
TIME_ZONE = os.getenv("DJANGO_TIME_ZONE", "UTC")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
