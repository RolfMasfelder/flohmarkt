"""Bearer-Token-Auth-Tests (``project.api.auth``) — T3-nachlieferung.

Gegen einen echten v1-Bearer-View (``/api/v1/jobs/``):
- Fehlendes Token → 401, problem+json, ``fehler_code=api_token_fehlend``,
  ``WWW-Authenticate`` mit Bearer-Realm gesetzt.
- Falsches Token → 401, ``fehler_code=api_token_ungueltig``.
- Richtiges Token → 200.
- Timing-safe ``hmac.compare_digest``.

Alle Tests laufen mit **fiktiven** Platzhalter-Token (``"falsches-test-token"``
und `"total_falscher_wert"`), **niemals** der Scrubber-Phrase (MEMORY.md
§Chat-Scrubber): ein Literal ``***``-Muster in Exec/Python-Commands würde
durch das echte Secret ersetzt → „200er-Phantom" (Rolf, 2026-11-29).

Session-Auth-Kette: die v1-Views setzen ``api_token`` zuerst und lassen
``HatApiToken`` explizit entscheiden — das umgeht den klassischen DRF-401-vs-403-
Session-Auth-Konflikt (bekanntes DRF-Verhalten, s. `hat_permission()`).
"""

from __future__ import annotations

import inspect

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from project.api.auth import token_ist_gueltig
from project.core.models import Artikel, Job, PPOption

#: Platzhalter-Token — NICHT die Scrubber-Phrase (MEMORY.md, T3).
_PLATZHALTER = "falsches-test-token"


@pytest.fixture
def artikel(db) -> Artikel:
    from decimal import Decimal

    PPOption.objects.update(is_default=False)
    return Artikel.objects.create(
        titel="Auth-Test-Artikel",
        beschreibung="Für Bearer-Tests.",
        preis=Decimal("19.90"),
        anzahl_verfügbar=1,
    )


@pytest.fixture
def job(artikel) -> Job:
    return Job.objects.create(aufgabe="promote", artikel=artikel)


def _bearer_client(token: str) -> APIClient:
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return c


def _v1_jobs_path() -> str:
    return "/api/v1/jobs/"


# ---------------------------------------------------------------------------
# Fehlendes Token → 401
# ---------------------------------------------------------------------------


def test_ohne_token_gibt_401(artikel, job):
    client = APIClient()  # bewusst kein force_authenticate
    resp = client.get(_v1_jobs_path())
    assert resp.status_code == 401, resp.content
    body = resp.json()
    assert body["status"] == 401
    assert body["fehler_code"] == "api_token_fehlend"
    assert body["type"]  # RFC 9457 ``type``-Mitglied
    assert resp["Content-Type"] == "application/problem+json"
    assert "Bearer" in resp.get("WWW-Authenticate", ""), "401 muss WWW-Authenticate mit Bearer-Realm tragen"


# ---------------------------------------------------------------------------
# Falsches Token → 401
# ---------------------------------------------------------------------------


@override_settings(FLOHMARKT_API_TOKEN=_PLATZHALTER)
def test_falsches_token_gibt_401(artikel, job):
    client = _bearer_client("total_falscher_wert")
    resp = client.get(_v1_jobs_path())
    assert resp.status_code == 401, resp.content
    body = resp.json()
    assert body["status"] == 401
    assert body["fehler_code"] == "api_token_ungueltig"
    assert resp["Content-Type"] == "application/problem+json"


# ---------------------------------------------------------------------------
# Richtiges Token → 200
# ---------------------------------------------------------------------------


@override_settings(FLOHMARKT_API_TOKEN=_PLATZHALTER)
def test_richtiges_token_gibt_200(artikel, job):
    client = _bearer_client(_PLATZHALTER)
    resp = client.get(_v1_jobs_path())
    assert resp.status_code == 200, resp.content
    body = resp.json()
    # v1-Jobs-Liste: mindestens der frisch gewartete Job muss drin stehen.
    # (Vertrag §4: Job trägt „job_id" — nicht „id" wie Artikel.)
    assert job.id in [j["job_id"] for j in body["results"]]
    assert body["count"] == 1


# ---------------------------------------------------------------------------
# Timing-safe-Vergleich (hmac.compare_digest) — Quelle-Check
# ---------------------------------------------------------------------------


def test_timing_safe_vergleich_benutzt_hmac():
    """``token_ist_gueltig`` nutzt ``hmac.compare_digest`` statt ``==``."""
    src = inspect.getsource(token_ist_gueltig)
    assert "compare_digest" in src, "token-Vergleich muss timing-safe (``hmac.compare_digest``) sein"


def test_kein_token_konfiguriert_gibt_401_auch_mit_header(artikel, job):
    """Kein Token in settings konfiguriert → 401, egal ob Bearer-Header gesetzt."""
    client = _bearer_client(_PLATZHALTER)
    resp = client.get(_v1_jobs_path())
    assert resp.status_code == 401
    assert resp.json()["fehler_code"] in {"api_token_fehlend", "api_token_ungueltig"}
