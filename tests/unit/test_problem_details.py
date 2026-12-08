"""Unit-Tests: RFC 9457 problem+json-Handler (``project.api.problem_details``).

Abgedeckt:
- Form-Mandate: type/title/status immer vorhanden; detail/instance/fehler_code kontextabhängig.
- Fehlercodes (``api_token_fehlend`` / ``api_token_ungueltig`` / ``ungueltige_anfrage``).
- Content-Type ``application/problem+json``.
- Status-Mapping über alle definierten Titel.
- 500-Exceptionen → ``None`` (Server-Handler übernimmt).
"""

from __future__ import annotations

from rest_framework import exceptions
from rest_framework.test import APIRequestFactory

from project.api.problem_details import (
    _STATUS_TITEL,
    exception_handler,
    problem_details_dict,
)

factory = APIRequestFactory()


def _ctx(path: str = "/api/v1/jobs/"):
    return {"request": factory.get(path), "view": None}


def _body(response) -> dict:
    import json as _json

    return _json.loads(response.content)


# ---------------------------------------------------------------------------
# _detail_bauen — DRF-``detail`` (str/bytes/list/dict) → Fließtext
# ---------------------------------------------------------------------------


def test_detail_bauen_Bytes_dekodiert():
    exc = exceptions.APIException(b"hallo-bytes-detail")
    exc.status_code = 400
    resp = exception_handler(exc, _ctx("/"))
    assert "hallo-bytes-detail" in _body(resp)["detail"]


def test_detail_bauen_Liste_wird_gesammelt():
    exc = exceptions.ValidationError(["Feld A fehlt", "Feld B ungültig"])
    resp = exception_handler(exc, _ctx("/"))
    detail = _body(resp)["detail"]
    assert "Feld A fehlt" in detail and "Feld B ungültig" in detail and "; " in detail


def test_detail_bauen_dict_mit_listen_wird_auseinandergebrochen():
    exc = exceptions.ValidationError({"name": ["darf nicht leer sein"], "sku": "unbekannt"})
    resp = exception_handler(exc, _ctx("/"))
    detail = _body(resp)["detail"]
    # list-werte werden einzeln aufgesammelt, Scalar-Felder als "key: wert"
    assert "darf nicht leer sein" in detail and "sku: unbekannt" in detail


def test_detail_bauen_dict_nur_scalar():
    exc = exceptions.ValidationError({"name": "leer", "preis": "negativ"})
    resp = exception_handler(exc, _ctx("/"))
    detail = _body(resp)["detail"]
    assert "name: leer" in detail and "preis: negativ" in detail


# ---------------------------------------------------------------------------
# problem_details_dict — reine Funktion
# ---------------------------------------------------------------------------


def test_dict_hat_die_vier_pflichtfelder():
    d = problem_details_dict(http_status=409, detail="x", fehler_code="test")
    assert d["type"]
    assert d["title"]
    assert d["status"] == 409
    assert d["detail"] == "x"
    assert d["fehler_code"] == "test"


def test_dict_bei_500_ist_title_stabil():
    d = problem_details_dict(http_status=500)
    assert d["title"] == "Interner Serverfehler"
    assert d["status"] == 500


def test_dict_unbekannter_status_fällt_rückständig():
    d = problem_details_dict(http_status=418)
    assert d["status"] == 418
    assert d["title"]  # nicht leer — "Fehler" Default


# ---------------------------------------------------------------------------
# exception_handler — DRF-Exception → problem+json Response
# ---------------------------------------------------------------------------


def test_bearer_token_fehlt_gibt_401_mit_fehler_code():
    exc = exceptions.NotAuthenticated("API-Token erforderlich.")
    resp = exception_handler(exc, _ctx("/api/v1/artikel/"))
    assert resp is not None
    assert resp.status_code == 401
    body = _body(resp)
    assert body["status"] == 401
    assert body["title"] == "Nicht authentifiziert"
    assert body["fehler_code"] == "api_token_fehlend"
    assert body["type"]  # URI-Referenz
    assert body["instance"] == "/api/v1/artikel/"
    assert resp["Content-Type"] == "application/problem+json"


def test_falsches_token_gibt_401_mit_anderem_code():
    exc = exceptions.AuthenticationFailed("Ungültiges API-Token.")
    resp = exception_handler(exc, _ctx("/api/v1/jobs/42/claim/"))
    body = _body(resp)
    assert body["status"] == 401
    assert body["fehler_code"] == "api_token_ungueltig"


def test_validierung_gibt_400_mit_code():
    exc = exceptions.ValidationError("Das Feld Artikel ist nicht zulässig.")
    resp = exception_handler(exc, _ctx("/api/v1/jobs/"))
    body = _body(resp)
    assert body["status"] == 400
    assert body["fehler_code"] == "ungueltige_anfrage"
    assert "Artikel" in body.get("detail", "")


def test_konflikt_gibt_409_status():
    exc = exceptions.APIException("Konflikt")
    exc.status_code = 409
    resp = exception_handler(exc, _ctx("/api/v1/jobs/7/claim/"))
    assert resp is not None
    body = _body(resp)
    assert body["status"] == 409
    assert body["title"] == "Konflikt"
    # kein fehler_code — generische APIException mit 409
    assert "fehler_code" not in body


def test_nicht_404_gibt_instanz():
    exc = exceptions.NotFound("Artikel nicht gefunden.")
    resp = exception_handler(exc, _ctx("/api/artikel/99/"))
    body = _body(resp)
    assert body["status"] == 404
    assert body["instance"] == "/api/artikel/99/"


def test_alle_definierten_status_titel_existieren():
    """Sicher: jede Status-Code-Menge in ``_STATUS_TITEL`` ist ein gültiger HTTP-Status."""
    for code, title in _STATUS_TITEL.items():
        assert isinstance(code, int) and 400 <= code <= 599, code
        assert isinstance(title, str) and title, title


def test_401_fuehrt_exc_auth_header_well_authenticate_fort():
    """DRF setzt ``exc.auth_header`` (via ``get_authenticate_header``);
    der Handler muss es als ``WWW-Authenticate`` weiterreichen (RFC 9110)."""
    exc = exceptions.NotAuthenticated("API-Token erforderlich.")
    exc.auth_header = 'Bearer realm="flohmarkt-api"'
    resp = exception_handler(exc, _ctx("/api/v1/jobs/"))
    assert resp is not None
    assert resp.status_code == 401
    assert resp["WWW-Authenticate"] == 'Bearer realm="flohmarkt-api"'


def test_401_ohne_exc_auth_header_liefert_kein_well_authenticate():
    exc = exceptions.NotAuthenticated("API-Token erforderlich.")
    resp = exception_handler(exc, _ctx("/api/v1/jobs/"))
    assert resp is not None
    assert resp.status_code == 401
    assert "WWW-Authenticate" not in resp


def test_5xx_exceptionen_gehen_an_server_handler():
    """Exception >= 500 → ``None`` (DRF/Django-Server-Handler übernimmt)."""
    exc = exceptions.APIException("Boom")
    exc.status_code = 500
    assert exception_handler(exc, _ctx("/api/v1/jobs/")) is None


def test_unbekannte_exception_gibt_nich_drF_response():
    """Non-APIException → ``None`` (Server-500-Handler übernimmt)."""
    assert exception_handler(ValueError("boom"), _ctx("/api/v1/jobs/")) is None
