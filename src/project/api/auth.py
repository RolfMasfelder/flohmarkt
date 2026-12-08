"""Auth für die Jobs-API (REST v1) — Bearer-Token per Shared Secret (Env).

Vertrag: ``docs/API-JOBS.md`` §5 + Q1-Q8 (2026-11-29).

- Token kommt aus ``settings.FLOHMARKT_API_TOKEN`` (Env: ``FLOHMARKT_API_TOKEN``).
- Vergleich mit ``hmac.compare_digest`` (timing-safe).
- Fehlendes/ungültiges Token → ``401 Unauthorized``.
- Token-Rotation: Management-Command ``generiere_api_token`` (Q7).
"""

import hmac

from django.conf import settings
from django.utils.functional import SimpleLazyObject
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework import authentication, exceptions, permissions


def _erwartetes_token() -> str:
    return getattr(settings, "FLOHMARKT_API_TOKEN", "") or ""


def token_ist_gueltig(request) -> bool:
    """Wahr, wenn der Request ein gültiges Shared-Secret-Bearer-Token trägt."""
    auth_header = request.META.get("HTTP_AUTHORIZATION", "")
    prefix, _, token = auth_header.partition(" ")
    if prefix.lower() != "bearer" or not token.strip():
        return False
    erwartet = _erwartetes_token()
    if not erwartet:
        return False  # kein Token konfiguriert → keine Auth möglich
    return hmac.compare_digest(token.strip(), erwartet)


class ApiTokenAuthentication(authentication.BaseAuthentication):
    """Identifiziert den Request über ``Authorization: Bearer <token>``.

    Liefert kein Django-User (Shared Secret, keine Konten) — die Identität ist
    die API selbst; Berechtigung übernimmt ``HatApiToken``.
    """

    def authenticate(self, request):
        token = self._auslesen(request)
        if token is None:
            return None  # kein Bearer-Header → nächste Auth-Klasse
        if not token_ist_gueltig(request):
            raise exceptions.AuthenticationFailed("Ungültiges API-Token.")
        # Shared-Secret = keine Konten: wir liefern *keinen* Django-User (None),
        # sondern setzen die Identität auf ``request.auth``. Berechtigung
        # übernehmen die v1-Views über ``HatApiToken``. (User=str würde
        # ``IsAuthenticated`` in ``user.is_authenticated`` abcrashen lassen.)
        return (None, SimpleLazyObject(_erwartetes_token))

    def authenticate_header(self, request):
        # Sorgt dafür, dass DRF 401 (statt 403) liefert und den
        # WWW-Authenticate-Header setzt — wichtig fürs HTTP-Client-Verhalten.
        return 'Bearer realm="flohmarkt-api"'

    @staticmethod
    def _auslesen(request) -> str | None:
        # Django normalisiert den Header-Name; Fallback auf die
        # ASGI/WSGI-Variante für Proxies mit kleingeschriebenen Header-Namen.
        raw = request.META.get("HTTP_AUTHORIZATION") or request.META.get("authorization") or ""
        if raw.lower().startswith("bearer "):
            return raw.split(" ", 1)[1].strip()
        return None


class HatApiToken(permissions.BasePermission):
    """Berechtigung für die Jobs-/Artikel-REST-Endpunkte (Token = Pflicht)."""

    message = "API-Token erforderlich."

    def has_permission(self, request, view):
        # ``request.auth`` ist gesetzt, wenn ``ApiTokenAuthentication``
        # erfolgreich lief (Shared Secret, kein Django-User).
        if request.auth is not None:
            return True
        # Fallback: Bearer-Header direkt prüfen (z. B. wenn die Auth-Klasse
        # in der Kette gar nicht lief).
        return token_ist_gueltig(request)


class ApiTokenOpenAPIExtension(OpenApiAuthenticationExtension):
    """Schema-Hinweis für drf-spectacular: API-Typ ``bearerAuth`` statt
    „unresolved authenticator"-Warnungen (SPECTACULAR-Settings registrieren
    die Extension). T7 (2026-12-07)."""

    target_class = "project.api.auth.ApiTokenAuthentication"
    name = "ApiToken"

    def get_security_definition(self, auto_schema):
        return {
            "type": "http",
            "scheme": "bearer",
            "description": "Shared-Secret-API-Token (Env: FLOHMARKT_API_TOKEN).",
        }
