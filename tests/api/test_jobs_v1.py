"""End-to-End-Tests für die v1-Jobs-API (``/api/v1/jobs/…``) — T5.

Abgedeckte Endpoints (geteilte URLs, DRF-Dispatch pro Methode):
- ``POST /api/v1/jobs/``              — Job anstellen (201 / 400 / 422 / 409)
- ``GET  /api/v1/jobs/``              — Warteschlange, optional ``?status=``
- ``GET  /api/v1/jobs/{id}/``         — Job-Detail (404, lazy-Lease-Reset)
- ``POST /api/v1/jobs/{id}/claim/``   — atomares Claim (200 / 404 / 409)
- ``PATCH /api/v1/jobs/{id}/``        — Ergebnis melden (200 / 400 / 409)
  inkl. Post-Persistenz, Fehlgeschlagen ⇒ ``fehlermeldung`` Pflicht,
  abgelaufene Lease ⇒ 409 + Reset auf ``wartend``.

Auth: Shared-Secret-Bearer (``FLOHMARKT_API_TOKEN``) pro Test via
``override_settings``; Token wird in-Process per ``secrets.token_urlsafe()``
erzeugt (MEMORY.md §Scrubber: nie als Shell-Literal).
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from decimal import Decimal

import pytest
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from project.core.models import Artikel, Job, JobStatus, PPOption

_TOKEN_KEY = "FLOHMARKT_API_TOKEN"
_JOBS = "/api/v1/jobs/"

#: Einziges Token für die ganze Datei (in-Process erzeugt, keine Shell-Literal).
_TOKEN = secrets.token_urlsafe(24)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _api_token() -> Iterator[None]:
    """Jeder Test in dieser Datei bekommt den Modul-Token in die Settings."""
    with override_settings(**{_TOKEN_KEY: _TOKEN}):
        yield


def _job_aufs_angemeldet_setzen(job: Job, ablauf_zeit) -> None:
    """Claim-Zustand direkt im Modell simulieren (für Lease-/409-Tests)."""
    job.status = JobStatus.ANGEMELDET
    job.angemeldet_am = timezone.now()
    job.ablauf_zeit = ablauf_zeit
    job.save(update_fields=["status", "angemeldet_am", "ablauf_zeit"])


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def client() -> APIClient:
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {_TOKEN}")
    return c


@pytest.fixture
def artikel(db) -> Artikel:
    PPOption.objects.update(is_default=False)
    art = Artikel.objects.create(
        titel="Job-API-Test-Artikel",
        beschreibung="Für die v1-Jobs-Tests.",
        preis=Decimal("19.90"),
        anzahl_verfügbar=1,
    )
    art.refresh_from_db()  # auto-generierte SKU holen
    assert art.sku
    return art


# ---------------------------------------------------------------------------
# POST /api/v1/jobs/ — Job anstellen
# ---------------------------------------------------------------------------


def test_anstellen_gibt_201_mit_job(client, artikel):
    resp = client.post(_JOBS, {"aufgabe": "promote", "artikel_sku": artikel.sku}, format="json")
    assert resp.status_code == 201, resp.content
    body = resp.json()
    assert body["count"] == 1
    job = body["results"][0]
    assert job["status"] == JobStatus.WARTEND
    assert job["artikel"]["sku"] == artikel.sku
    # Q8: Idempotenz-Schlüssel wird nie zurückgegeben.
    assert "idempotenz_schluessel" not in body["results"][0]


def test_anstellen_braucht_token(artikel):
    resp = APIClient().post(_JOBS, {"aufgabe": "promote", "artikel_sku": artikel.sku}, format="json")
    assert resp.status_code == 401


def test_anstellen_unbekannte_sku_gibt_422(client):
    resp = client.post(_JOBS, {"aufgabe": "promote", "artikel_sku": "FLOH-COM"}, format="json")
    assert resp.status_code == 422, resp.content
    assert resp["Content-Type"] == "application/problem+json"


def test_anstellen_mangelhaftes_body_gibt_400(client, artikel):
    resp = client.post(_JOBS, {"aufgabe": "boomerang", "artikel_sku": artikel.sku}, format="json")
    assert resp.status_code == 400, resp.content
    resp2 = client.post(_JOBS, {"aufgabe": "promote", "artikel_sku": "   "}, format="json")
    assert resp2.status_code == 400, resp2.content


def test_anstellen_idempotenz_kollision_gibt_409(client, artikel):
    schlüssel = "client-lauf-123"
    r1 = client.post(
        _JOBS,
        {"aufgabe": "promote", "artikel_sku": artikel.sku, "idempotenz_schluessel": schlüssel},
        format="json",
    )
    assert r1.status_code == 201, r1.content
    r2 = client.post(
        _JOBS,
        {"aufgabe": "promote", "artikel_sku": artikel.sku, "idempotenz_schluessel": schlüssel},
        format="json",
    )
    assert r2.status_code == 409, r2.content
    assert Job.objects.filter(idempotenz_schluessel=schlüssel).count() == 1


def test_anstellen_schluessellose_jobs_kollidieren_nicht(client, artikel):
    # Regression: get_or_create(idempotenz_schluessel=None) matcht jede
    # bestehende NULL-Zeile → vorher flog der zweite POST zu Unrecht mit 409.
    r1 = client.post(_JOBS, {"aufgabe": "promote", "artikel_sku": artikel.sku}, format="json")
    r2 = client.post(_JOBS, {"aufgabe": "promote", "artikel_sku": artikel.sku}, format="json")
    assert r1.status_code == 201, r1.content
    assert r2.status_code == 201, r2.content
    assert r1.json()["results"][0]["job_id"] != r2.json()["results"][0]["job_id"]
    assert Job.objects.filter(idempotenz_schluessel__isnull=True).count() == 2


# ---------------------------------------------------------------------------
# GET /api/v1/jobs/ — Warteschlange (+ status-Filter, lazy-Lease-Sauberung)
# ---------------------------------------------------------------------------


def test_liste_zählt_nur_dieser_tests_jobs(client, artikel):
    Job.objects.create(aufgabe="promote", artikel=artikel)
    resp = client.get(_JOBS)
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert body["count"] == 1
    assert body["results"][0]["status"] == JobStatus.WARTEND


def test_liste_status_filter(client, artikel):
    wartend = Job.objects.create(aufgabe="promote", artikel=artikel)
    Job.objects.create(aufgabe="unpromote", artikel=artikel, status=JobStatus.VOLLZOGEN)
    resp = client.get(_JOBS, {"status": "wartend"})
    body = resp.json()
    assert body["count"] == 1
    assert body["results"][0]["job_id"] == wartend.id

    resp400 = client.get(_JOBS, {"status": "verspukt"})
    assert resp400.status_code == 400, resp400.content


def test_liste_räumt_abgelaufene_leases_vor_dem_filter_auf(client, artikel):
    aktiv_geclamt = Job.objects.create(aufgabe="promote", artikel=artikel)
    # Bewusst +5 min in der Zukunft: ``ablauf_zeit == jetzt`` wäre im
    # Request-Moment bereits abgelaufen (Boundary).
    _job_aufs_angemeldet_setzen(aktiv_geclamt, timezone.now() + timezone.timedelta(minutes=5))
    verfallen = Job.objects.create(aufgabe="promote", artikel=artikel)
    _job_aufs_angemeldet_setzen(verfallen, timezone.now() - timezone.timedelta(minutes=30))

    resp = client.get(_JOBS, {"status": "angemeldet"})
    body = resp.json()
    # Nur der aktive Claim bleibt sichtbar; der verfallene ist zurück auf wartend.
    assert body["count"] == 1
    assert body["results"][0]["job_id"] == aktiv_geclamt.id
    verfallen.refresh_from_db()
    assert verfallen.status == JobStatus.WARTEND
    assert verfallen.ablauf_zeit is None


# ---------------------------------------------------------------------------
# GET /api/v1/jobs/{id}/ — Detail
# ---------------------------------------------------------------------------


def test_detail_unbekannte_id_gibt_404(client, artikel):
    resp = client.get(f"{_JOBS}999999/")
    assert resp.status_code == 404, resp.content
    assert resp["Content-Type"] == "application/problem+json"


def test_detail_zeigt_job_mit_artikel_und_posts(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    resp = client.get(f"{_JOBS}{job.id}/")
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert body["job_id"] == job.id
    assert body["status"] == JobStatus.WARTEND
    assert body["artikel"]["sku"] == artikel.sku
    assert body["posts"] == []
    assert body["fehlermeldung"] is None


def test_detail_räumt_abgelaufene_lease_auf(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    _job_aufs_angemeldet_setzen(job, timezone.now() - timezone.timedelta(hours=1))
    resp = client.get(f"{_JOBS}{job.id}/")
    assert resp.status_code == 200, resp.content
    assert resp.json()["status"] == JobStatus.WARTEND
    job.refresh_from_db()
    assert job.ablauf_zeit is None


# ---------------------------------------------------------------------------
# POST /api/v1/jobs/{id}/claim/
# ---------------------------------------------------------------------------


def test_claim_200_setzt_angemeldet_und_lease(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    resp = client.post(f"{_JOBS}{job.id}/claim/")
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert body["status"] == JobStatus.ANGEMELDET
    assert body["angemeldet_am"] is not None
    assert body["ablauf_zeit"] is not None
    job.refresh_from_db()
    assert job.status == JobStatus.ANGEMELDET
    assert job.ablauf_zeit > timezone.now()


def test_claim_404_bei_unbekannter_id(client, artikel):
    resp = client.post(f"{_JOBS}999999/claim/")
    assert resp.status_code == 404


def test_claim_bereits_gemeldeter_job_gibt_409(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel, status=JobStatus.VOLLZOGEN)
    resp = client.post(f"{_JOBS}{job.id}/claim/")
    assert resp.status_code == 409, resp.content
    assert job.status == JobStatus.VOLLZOGEN  # unverändert


def test_claim_nicht_mehr_vorhandener_artikel_gibt_409(client, artikel):
    artikel.anzahl_verfügbar = 0
    artikel.save(update_fields=["anzahl_verfügbar"])
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    resp = client.post(f"{_JOBS}{job.id}/claim/")
    assert resp.status_code == 409, resp.content


def test_claim_verkaufter_artikel_gibt_409(client, artikel):
    artikel.verkauft = True
    artikel.save(update_fields=["verkauft"])
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    resp = client.post(f"{_JOBS}{job.id}/claim/")
    assert resp.status_code == 409, resp.content


def test_claim_nach_abgelaufener_lease_ist_möglich(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    _job_aufs_angemeldet_setzen(job, timezone.now() - timezone.timedelta(minutes=15))
    resp = client.post(f"{_JOBS}{job.id}/claim/")
    assert resp.status_code == 200, resp.content
    assert resp.json()["status"] == JobStatus.ANGEMELDET
    job.refresh_from_db()
    assert job.ablauf_zeit > timezone.now()  # frisch


def test_claim_doppelclaim_gibt_409(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    _job_aufs_angemeldet_setzen(job, timezone.now() + timezone.timedelta(minutes=5))
    resp = client.post(f"{_JOBS}{job.id}/claim/")
    assert resp.status_code == 409, resp.content


# ---------------------------------------------------------------------------
# PATCH /api/v1/jobs/{id}/ — Ergebnis melden
# ---------------------------------------------------------------------------


def test_patch_vollzogen_mit_posts_gibt_200(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    _job_aufs_angemeldet_setzen(job, timezone.now() + timezone.timedelta(minutes=5))
    payload = {
        "status": "vollzogen",
        "posts": [
            {
                "plattform": "Kleinanzeigen",
                "account_handle": "rolf",
                "post_id": "p-1",
                "url": "https://kleinanzeigen.de/p/1",
            },
            {
                "plattform": "Kleinanzeigen",
                "account_handle": "rolf",
                "post_id": "p-2",
                "url": "https://kleinanzeigen.de/p/2",
                "status": "entfernt",
            },
        ],
    }
    resp = client.patch(f"{_JOBS}{job.id}/", payload, format="json")
    assert resp.status_code == 200, resp.content
    body = resp.json()
    assert body["status"] == JobStatus.VOLLZOGEN
    assert [p["post_id"] for p in body["posts"]] == ["p-1", "p-2"]
    assert len(job.posts.all()) == 2
    assert job.posts.get(post_id="p-2").status == "entfernt"
    assert job.posts.get(post_id="p-1").status == "ok"  # Default


def test_patch_fehlgeschlagen_verlangt_fehlermeldung(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    _job_aufs_angemeldet_setzen(job, timezone.now() + timezone.timedelta(minutes=5))
    resp = client.patch(f"{_JOBS}{job.id}/", {"status": "fehlgeschlagen"}, format="json")
    assert resp.status_code == 400, resp.content

    resp2 = client.patch(
        f"{_JOBS}{job.id}/",
        {"status": "fehlgeschlagen", "fehlermeldung": "API-Fehler 503"},
        format="json",
    )
    assert resp2.status_code == 200, resp2.content
    assert resp2.json()["fehlermeldung"] == "API-Fehler 503"
    job.refresh_from_db()
    assert job.status == JobStatus.FEHLGESCHLAGEN


def test_patch_unangemeldetener_job_gibt_409(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel)  # wartend
    resp = client.patch(f"{_JOBS}{job.id}/", {"status": "vollzogen"}, format="json")
    assert resp.status_code == 409, resp.content
    job.refresh_from_db()
    assert job.status == JobStatus.WARTEND  # unverändert


def test_patch_nach_abgelaufener_lease_gibt_409_und_reset(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    _job_aufs_angemeldet_setzen(job, timezone.now() - timezone.timedelta(hours=2))
    resp = client.patch(f"{_JOBS}{job.id}/", {"status": "vollzogen"}, format="json")
    assert resp.status_code == 409, resp.content
    job.refresh_from_db()
    assert job.status == JobStatus.WARTEND  # zurückgesetzt, wieder claimbar
    assert job.ablauf_zeit is None


def test_patch_ungültiger_status_wert_gibt_400(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    _job_aufs_angemeldet_setzen(job, timezone.now() + timezone.timedelta(minutes=5))
    resp = client.patch(f"{_JOBS}{job.id}/", {"status": "verspukt"}, format="json")
    assert resp.status_code == 400, resp.content


def test_patch_fehlende_post_felder_gibt_400(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    _job_aufs_angemeldet_setzen(job, timezone.now() + timezone.timedelta(minutes=5))
    resp = client.patch(
        f"{_JOBS}{job.id}/",
        {"status": "vollzogen", "posts": [{"plattform": "Kleinanzeigen"}]},
        format="json",
    )
    assert resp.status_code == 400, resp.content


def test_patch_duplizierte_posts_gibt_409(client, artikel):
    job = Job.objects.create(aufgabe="promote", artikel=artikel)
    _job_aufs_angemeldet_setzen(job, timezone.now() + timezone.timedelta(minutes=5))
    dupes = {
        "plattform": "Kleinanzeigen",
        "account_handle": "rolf",
        "post_id": "p-1",
        "url": "https://kleinanzeigen.de/p/1",
    }
    resp = client.patch(
        f"{_JOBS}{job.id}/",
        {"status": "vollzogen", "posts": [dict(dupes), dict(dupes)]},
        format="json",
    )
    assert resp.status_code == 409, resp.content
    assert job.posts.count() == 0  # transaktional abgebrochen


def test_patch_unbekannte_job_id_gibt_404(client, artikel):
    resp = client.patch(f"{_JOBS}999999/", {"status": "vollzogen"}, format="json")
    assert resp.status_code == 404
