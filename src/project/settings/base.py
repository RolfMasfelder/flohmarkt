"""Basis-Settings für alle Profile (dev/prod/test).

Alle secrets/variablen Werte kommen aus der Umgebung (env);
kein Wert ist hartkodiert.
"""

import os
from pathlib import Path

import environ

env = environ.Env()
# .env laden, wenn vorhanden (in production wird er ignoriert)
BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
env_file = BASE_DIR / ".env"
if env_file.exists() and os.environ.get("FLOHMARKT_PROFILE", "development") != "production":
    env.read_env(str(env_file))

# --- Core -------------------------------------------------------------------
_DEV_SENTINEL = "insecure-dev-only-key-set-via-env"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or _DEV_SENTINEL
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
LANGUAGE_CODE = "de"
TIME_ZONE = "Europe/Berlin"
USE_I18N = True
USE_TZ = True

# --- Jobs-API-Auth (REST v1) ------------------------------------------------
# Shared-Secret-Bearer-Token für den API-Client. Leer = Token-Prüfung lehnt
# alle Anfragen mit `HatApiToken` ab (401). Rotation: Management-Command
# ``generiere_api_token`` (Q7). Der Wert kommt aus der Umgebung (.env),
# nie aus dem Code.
FLOHMARKT_API_TOKEN = os.environ.get("FLOHMARKT_API_TOKEN", "")

# --- RFC 9457 type-Basis (A6) ------------------------------------------------
# Absolute Basis-URL für das ``type``-Mitglied in problem+json-Antworten.
# Deployment-spezifisch → Env (.env); Fallback: Host der Anfrage.
FLOHMARKT_TYPE_BASE = os.environ.get("FLOHMARKT_TYPE_BASE", "")

# --- Apps -------------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "rest_framework",
    "drf_spectacular",
    # Local (src-layout: project.<app>)
    "project.core",
    "project.api",
    "project.adapters",  # P1: plugbare Marktplatz-Module
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "project.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "src" / "project" / "templates"],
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

WSGI_APPLICATION = "project.wsgi.application"
ASGI_APPLICATION = "project.asgi.application"

# --- Database (PostgreSQL; Defaults sind DEV-only, Production override) -----
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env.str("POSTGRES_DB", "flohmarkt"),
        "USER": env.str("POSTGRES_USER", "flohmarkt"),
        "PASSWORD": env.str("POSTGRES_PASSWORD", ""),
        "HOST": env.str("POSTGRES_HOST", "localhost"),
        "PORT": env.str("POSTGRES_PORT", "5432"),
    }
}

# --- Auth -------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- DRF + OpenAPI ------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
        # Jobs-API v1: Shared-Secret-Bearer-Token (project.api.auth, Q1-Q8 2026-11-29)
        "project.api.auth.ApiTokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.LimitOffsetPagination",
    "PAGE_SIZE": 50,
    # RFC 9457 problem+json-Fehlerformat (T4, 2026-11-29)
    "EXCEPTION_HANDLER": "project.api.problem_details.exception_handler",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Flohmarkt API",
    "DESCRIPTION": "REST-API der zentralen Artikelverwaltung (Multi-Plattform).",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    # OAS 3.1 (Rolf-Entscheidung 2026-12-09): drf-spectacular 0.30 unterstützt
    # 3.1.0 als Header-Version ("same features and a few mandatory, but minor changes").
    "OAS_VERSION": "3.1.0",
    # Bearer-Secret-Auth für /api/v1 sauber als securityScheme im Schema
    # (sonst „unresolved authenticator"-Warnungen). T7 (2026-12-07).
    "EXTENSIONS": ["project.api.auth.ApiTokenOpenAPIExtension"],
}

# --- Static / Media ----------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

MEDIA_URL = "media/"
MEDIA_ROOT = env.path("FLOHMARKT_MEDIA_ROOT", default=BASE_DIR / "media")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Projekt-spezifisch -------------------------------------------------------
# Uploads & Symbolbilder landen in diesem Ordner (relativ zu MEDIA_ROOT)
FLOHMARKT_IMAGE_ROOT = "bilder"
FLOHMARKT_SYMBOL_ROOT = "symbole"

# --- Kleinanzeigen-Adapter ---------------------------------------------------------
# P1-Adapter (private Mobile-API via kleinanzeigen-api). Account-Login einmalig
# interaktiv; Tokens landen in KLEINANZEIGEN_TOKEN_PATH (Default ~/.kleinanzeigen_api/).
# env.path()expandiert ~ NICHT — expanduser ist hier Pflicht.
KLEINANZEIGEN_TOKEN_PATH = Path(
    env.str("KLEINANZEIGEN_TOKEN_PATH", default="~/.kleinanzeigen_api/token.json")
).expanduser()
KLEINANZEIGEN_LOCATION_ID = env("KLEINANZEIGEN_LOCATION_ID", default=None)
KLEINANZEIGEN_CATEGORY_ID = env("KLEINANZEIGEN_CATEGORY_ID", default=None)
