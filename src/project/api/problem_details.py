"""RFC 9457 — Problem Details for HTTP APIs (obsoletiert RFC 7807, Juli 2023).

Ersetzt das DRF-Default-Fehlerformat (``{"detail": ...}``) durch die aktuelle
RFC:

.. code-block:: json

    {
      "type":       "https://…/api/errors/job_bereits_angemeldet.html",
      "title":      "Konflikt",
      "status":     409,
      "detail":     "Job ist bereits angemeldet oder nicht mehr verfügbar.",
      "instance":   "/api/v1/jobs/42/claim/",
      "fehler_code":"job_bereits_angemeldet"
    }

Regeln (RFC 9457 §3):
- ``type`` — URI-Referenz, hier absolut (default: generisch, pro Fehlercode
  ein eigenes Dokument).
- ``title`` — kurz, menschenlesbar (hier Deutsch).
- ``status`` — HTTP-Status als Zahl.
- ``detail`` / ``instance`` — optional, wir liefern beide.
- ``fehler_code`` — stabile deutsche Erweiterung für den socialmedia-Client
  (z. B. für Retry/Logik-Entscheidungen).

Beim Upgrade zu einer neueren DRF/9457-Entwicklung ändern sich keine
Wire-Formate: 9457 ist abwärtskompatibel mit 7807 (gleiche 4 Pflichtfelder),
neue Features (mehrere Fehler in einer Antwort, IRI-basierte ``type``,
``Accept-Language``-Lokalisierung — RFC 9457 erlaubt sie, verlangt sie nicht)
bleiben für uns v1 irrelevant.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings as django_settings
from rest_framework import exceptions
from rest_framework.request import Request

#: Titel pro HTTP-Status — Deutsch, stabil, wird in Doku/OpenAPI zitiert.
_STATUS_TITEL: dict[int, str] = {
    400: "Ungültige Anfrage",
    401: "Nicht authentifiziert",
    403: "Nicht erlaubt",
    404: "Nicht gefunden",
    405: "Methode nicht erlaubt",
    409: "Konflikt",
    413: "Anfrage zu groß",
    415: "Content-Type nicht unterstützt",
    422: "Anfrage nicht verarbeitbar",
    429: "Zu viele Anfragen",
    500: "Interner Serverfehler",
    503: "Service nicht verfügbar",
}


def _typ_bauen(request: Request | None, fehler_code: str | None) -> str:
    """Absolutes ``type``-Member (RFC 9457 §3.1: URI-Referenz).

    Basis: ``settings.FLOHMARKT_TYPE_BASE`` (Env, A6 2026-12-11) — nie
    deploymentspezifisch hartcodiert. Ohne Konfiguration: Host der Anfrage.
    """
    configured = getattr(django_settings, "FLOHMARKT_TYPE_BASE", "")
    if configured:
        basis = str(configured).rstrip("/") + "/"
    elif request is not None:
        try:
            basis = request.build_absolute_uri("/")
        except Exception:  # pragma: no cover — RequestFactory-Edge
            basis = "http://localhost/"
    else:
        basis = "http://localhost/"
    return (
        f"{basis.rstrip('/')}/api/errors/{fehler_code}.html"
        if fehler_code
        else f"{basis.rstrip('/')}/api/errors.html"
    )


def problem_details_dict(
    *,
    http_status: int,
    detail: str | None = None,
    request: Request | None = None,
    fehler_code: str | None = None,
    typ: str | None = None,
) -> dict[str, Any]:
    """Baut das RFC 9457-Problem-Dict. Reine Funktion — trivial unit-testbar."""
    daten: dict[str, Any] = {
        "type": typ or _typ_bauen(request, fehler_code),
        "title": _STATUS_TITEL.get(http_status, "Fehler"),
        "status": http_status,
    }
    if detail:
        daten["detail"] = detail
    if request is not None and getattr(request, "path", None):
        daten["instance"] = request.path
    if fehler_code:
        daten["fehler_code"] = fehler_code
    return daten


def _detail_bauen(exc: exceptions.APIException) -> str:
    """DRF-Exception-``detail`` (str/bytes/list/dict) auf einen Fließtext."""
    detail = exc.detail
    if isinstance(detail, bytes):
        return detail.decode("utf-8", errors="replace")
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        return "; ".join(str(x) for x in detail)
    if isinstance(detail, dict):
        teile: list[str] = []
        for key, wert in detail.items():
            if key == "non_field_errors" or isinstance(wert, (list, tuple)):
                teile.extend(str(x) for x in wert)
            else:
                teile.append(f"{key}: {wert}")
        return "; ".join(teile)
    return str(detail)


def exception_handler(exc: Exception, context: dict[str, Any]):
    """DRF-``EXCEPTION_HANDLER``: known DRF-Errors → RFC 9457 problem+json.

    Unbekannte Exceptionen → ``None`` (DRF macht den 500-Default, den wir
    nachher in ``_problem_500_handler`` auch noch umformatieren — s.u.).
    """
    from rest_framework.views import exception_handler as _fallback  # noqa: F401 (Dokumentation)

    if not isinstance(exc, exceptions.APIException):
        return None

    # JSON wird per Django JsonResponse (safe=False) mit problem+json-MIME
    # ausgeliefert — die Exception-Handler-Dokü DRF erlaubt beliebige
    # HttpResponse-Objekte; das umgeht die Content-Negotiation komplett.
    request: Request | None = context.get("request")
    http_status: int = exc.status_code
    if http_status >= 500:
        return None  # Serverfehler → wird im Server-Handler behandelt (s.u.)

    if isinstance(exc, exceptions.ValidationError):
        http_status = 400
    detail = _detail_bauen(exc)
    fehler_code: str | None = None

    # Stabile deutsche Fehlercodes für bekannte Fälle (aus API-JOBS.md §6):
    if isinstance(exc, exceptions.NotAuthenticated):
        fehler_code = "api_token_fehlend"
    elif isinstance(exc, exceptions.AuthenticationFailed):
        fehler_code = "api_token_ungueltig"
    elif isinstance(exc, exceptions.ValidationError):
        fehler_code = "ungueltige_anfrage"

    daten = problem_details_dict(
        http_status=http_status,
        detail=detail,
        request=request,
        fehler_code=fehler_code,
    )
    import json

    from django.http import HttpResponse

    response = HttpResponse(
        json.dumps(daten, ensure_ascii=False),
        status=http_status,
        content_type="application/problem+json",
    )
    # DRF setzt ``exc.auth_header`` vor dem Exception-Handler (aus
    # ``get_authenticate_header``) — in 401-Antworten als
    # ``WWW-Authenticate`` weiterreichen (RFC 9110 §12.5.1).
    auth_header = getattr(exc, "auth_header", None)
    if auth_header:
        response["WWW-Authenticate"] = auth_header
    return response
