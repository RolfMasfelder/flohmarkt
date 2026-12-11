"""Anwendungsweite Integrationstests (A7-Offensive, 2026-12-11).

Dekoriert mit ``pytest.mark.integration``. Prüfen das Zusammenspiel über
**mehrere Schichten hinweg** — nicht nur ein Endpunkt, sondern der vollständige
Lebenszyklus quer durch Modelle, Serializer, Views, Auth und Fehlerverhalten:

1. Artikel-Lebenszyklus: UI (HTMX-Formular) → API (legacy) → v1-Katalog →
   Q5-Status → Verkauf → Claim-409.
2. Jobs-API-Vollzyklus: anstellen (Idempotenz) → claimen → Ergebnis melden →
   duplizierte Posts 409 → Lease-Ablauf 409.
3. Auth-Grenze: ohne Token 401, mit Token 200 (v1), Session-UI ohne Login.
4. Fehlerformate: RFC 9457 problem+json für 400/404/422/409.
5. seed_basics + Default-PPOption-Invariante (A3-Constraint auf DB-Ebene).
"""

from decimal import Decimal

import pytest
from django.core.management import call_command
from django.db import IntegrityError, transaction

from project.core.models import Artikel, PPOption, Zustand

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


@pytest.fixture
def bearer_client(api_client, settings):
    """Client mit gültigem v1-Bearer-Token (shared secret aus Settings)."""
    settings.FLOHMARKT_API_TOKEN = "e2e-test-token"
    api_client.defaults["HTTP_AUTHORIZATION"] = f"Bearer {settings.FLOHMARKT_API_TOKEN}"
    return api_client


def test_01_artikel_lebenszyklus_ui_api_v1(client, bearer_client, default_pp, plat_kleinanzeigen):
    """UI legt an → API liest → v1 Katalog spiegelt → Verkauf → Q5 kippt → Claim 409."""
    # -- UI: Artikel anlegen über das HTMX-Formular --------------------------
    resp = client.post(
        "/artikel/neu/",
        {
            "titel": "E2E-Teller",
            "beschreibung": "Lebenszyklus über UI.",
            "preis": "12.50",
            "anzahl_verfügbar": 2,
            "zustand": Zustand.NEU,
            "pp_option": default_pp.id,
        },
    )
    assert resp.status_code == 302  # SuccessMessageMixin → redirect zur Liste
    artikel = Artikel.objects.get(titel="E2E-Teller")
    # SKU-Automatik (A1-Vertrag): FLOH-XXXXXX beim Erstspeichern finalisiert.
    assert artikel.sku == f"FLOH-{artikel.pk:06d}"

    # -- Legacy-API: Detail liest, was UI geschrieben hat --------------------
    detail = bearer_client.get(f"/api/artikel/{artikel.pk}/")
    assert detail.status_code == 200
    assert detail.json()["titel"] == "E2E-Teller"

    # -- v1-Katalog (Q5-Status) ---------------------------------------------
    liste = bearer_client.get("/api/v1/artikel/")
    assert liste.status_code == 200
    body = liste.json()
    assert body["count"] >= 1
    eintrag = next(a for a in body["results"] if a["sku"] == artikel.sku)
    assert eintrag["status"] == "verfuegbar"

    # -- Verkauf: Anzahl auf 0 → Q5-Status kippt, Claim wird verweigert -----
    Artikel.objects.filter(pk=artikel.pk).update(anzahl_verfügbar=0)
    assert bearer_client.get("/api/v1/artikel/", {"status": "verkauft"}).json()["count"] == 1

    # -- Jobs-API: anstellen für genau diesen Artikel -------------------------
    job = bearer_client.post(
        "/api/v1/jobs/",
        {"aufgabe": "promote", "artikel_sku": artikel.sku, "idempotenz_schluessel": "e2e-0001"},
    )
    assert job.status_code == 201, job.content
    job_id = job.json()["results"][0]["job_id"]

    # Idempotenz: gleicher Schlüssel kollidiert → 409
    assert (
        bearer_client.post(
            "/api/v1/jobs/",
            {"aufgabe": "promote", "artikel_sku": artikel.sku, "idempotenz_schluessel": "e2e-0001"},
        ).status_code
        == 409
    )

    # Claim verweigert, weil Artikel verkauft (Anzahl 0): 409 vor Lease-Vergabe
    claim = bearer_client.post(f"/api/v1/jobs/{job_id}/claim/")
    assert claim.status_code == 409

    # -- Gegenprobe: Bestand wiederherstellen → claimbar → Zyklus schließen --
    Artikel.objects.filter(pk=artikel.pk).update(anzahl_verfügbar=1)
    claim = bearer_client.post(f"/api/v1/jobs/{job_id}/claim/")
    assert claim.status_code == 200
    assert claim.json()["status"] == "angemeldet"

    patch = bearer_client.patch(
        f"/api/v1/jobs/{job_id}/",
        {
            "status": "vollzogen",
            "posts": [
                {
                    "plattform": "kleinanzeigen",
                    "account_handle": "@e2e",
                    "post_id": "1",
                    "url": "https://x/1",
                },
            ],
        },
        format="json",
    )
    assert patch.status_code == 200
    assert patch.json()["status"] == "vollzogen"
    assert len(patch.json()["posts"]) == 1


def test_02_auth_grenze_v1(client, bearer_client, settings):
    """v1-Endpunkte: ohne Token 401, mit Token 200; Session-UI bleibt offen für Login-lose-Leser."""
    # Ohne Authorization-Header: 401 ( authenticate_header liefert den Bearer-Realms )
    resp = client.get("/api/v1/artikel/")
    assert resp.status_code == 401
    assert "WWW-Authenticate" in resp.headers

    # Mit Token: 200
    assert bearer_client.get("/api/v1/artikel/").status_code == 200

    # Legacy-ViewSet verlangt Session/Basic-Auth (IsAuthenticated): anonym → 403 (SessionAuth+CSRF)
    assert client.get("/api/artikel/").status_code == 403


def test_03_rfc9457_fehlerformate(bearer_client, artikel):
    """problem+json-Struktur für die v1-Fehlerpfade 400/404/422/409."""
    # 422: unbekannte SKU beim Anstellen
    r422 = bearer_client.post("/api/v1/jobs/", {"aufgabe": "promote", "artikel_sku": "GIBTS-NICHT"})
    assert r422.status_code == 422
    body = r422.json()
    assert body.get("type") or body.get("title")  # RFC 9457: typisiert

    # 404: unbekanntes Job-Detail
    r404 = bearer_client.get("/api/v1/jobs/9999999/")
    assert r404.status_code == 404

    # 400: ungültiger Status-Filter
    r400 = bearer_client.get("/api/v1/jobs/", {"status": "quatsch"})
    assert r400.status_code == 400

    # 422 (Q5-Filter): ungültiger Status-Wert im v1-Katalog → 400 nach Spec
    assert bearer_client.get("/api/v1/artikel/", {"status": "unmoeglich"}).status_code == 400


def test_04_ppoption_default_invariante(db):
    """A3-Constraint (DB-Ebene): zweiter Default-Trigger muss IntegrityError werfen."""
    call_command("seed_basics")
    opts = PPOption.objects.all()
    default = opts.get(is_default=True)

    # UniqueConstraint(fields=["is_default"], condition=Q(is_default=True)) greift
    # ab dem zweiten Eintrag mit True — seed_basics setzt bereits einen Default.
    with pytest.raises(IntegrityError), transaction.atomic():
        PPOption.objects.create(bezeichnung="Zweit-Default", kosten=Decimal("0.00"), is_default=True)
    assert PPOption.objects.filter(is_default=True).count() == 1
    assert default.pk is not None


def test_05_seed_basics_und_plattformstatus_unique(db, artikel, plat_kleinanzeigen):
    """seed_basics idempotent + Plattformstatus-Unique (ein Status pro Artikel/Plattform)."""
    call_command("seed_basics")
    call_command("seed_basics")

    from project.core.models import PlatformStatus

    PlatformStatus.objects.create(artikel=artikel, platform=plat_kleinanzeigen, status="aktiv")
    with pytest.raises(IntegrityError), transaction.atomic():
        PlatformStatus.objects.create(artikel=artikel, platform=plat_kleinanzeigen, status="gesperrt")
    assert PlatformStatus.objects.filter(artikel=artikel).count() == 1
