"""Unit-Tests: Jobs-API v1-Serialisierer (docs/API-JOBS.md §3-§4)."""

import mimetypes

import pytest
from django.utils import timezone

from project.api.serializers import (
    V1ArtikelSerializer,
    V1JobAnstellenSerializer,
    V1JobErgebnisMeldenSerializer,
    V1JobSerializer,
)
from project.core.models import (
    Artikel,
    Bild,
    BildSource,
    BildSymbol,
    Job,
    JobAufgabe,
    JobPostStatus,
    JobStatus,
    Kategorie,
)

pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# V1ArtikelSerializer
# ---------------------------------------------------------------------------


def test_artikel_felder_q1_q2(artikel):
    """sku auto, preis {betrag(str), waehrung}, status, zeitstempel (§4)."""
    data = V1ArtikelSerializer(artikel).data
    assert data["sku"] == f"FLOH-{artikel.pk:06d}"
    assert data["titel"] == artikel.titel
    assert data["preis"] == {"betrag": "42.90", "waehrung": "EUR"}
    assert data["status"] == "verfuegbar"
    assert data["erstellt_am"] is not None
    assert data["geaendert_am"] is not None
    assert data["bilder"] == []
    assert data["ort"] is None
    assert data["kategorie"] is None
    # Q1: keine Legacy-Felder (kein created_at, keine plattformstatus)
    assert "created_at" not in data
    assert "plattformstatus" not in data


def test_artikel_status_verkauft_flag(artikel):
    artikel.verkauft = True
    artikel.save(update_fields=["verkauft"])
    assert V1ArtikelSerializer(artikel).data["status"] == "verkauft"


def test_artikel_status_verkauft_rest_null(artikel):
    """Q5: anzahl_verfügbar == 0 ⇒ verkauft (auch ohne Hand-Flag)."""
    Artikel.objects.filter(pk=artikel.pk).update(anzahl_verfügbar=0)
    artikel.refresh_from_db()
    assert V1ArtikelSerializer(artikel).data["status"] == "verkauft"


def test_artikel_ort_frei(artikel):
    artikel.ort = "Münster"
    artikel.save(update_fields=["ort"])
    assert V1ArtikelSerializer(artikel).data["ort"] == "Münster"


def test_artikel_kategorie_pfad(artikel):
    """Kategorie als Pfad „Eltern/Kind" (§4)."""
    eltern = Kategorie.objects.create(name="Küche")
    kind = Kategorie.objects.create(name="Töpfe", parent=eltern)
    artikel.kategorie = kind
    artikel.save(update_fields=["kategorie"])
    assert V1ArtikelSerializer(artikel).data["kategorie"] == "Küche/Töpfe"


def test_artikel_bilder_url_und_content_type(artikel):
    """Q3: ``bilder[].content_type``; MIME aus Endung, sonst null."""
    Bild.objects.create(artikel=artikel, source=BildSource.UPLOAD, pfad="sub/teller.jpg", position=0)
    sym = BildSymbol.objects.create(bezeichnung="Platzhalter", pfad="platz.svg")
    Bild.objects.create(
        artikel=artikel,
        source=BildSource.SYMBOL,
        symbol=sym,
        position=1,
    )
    data = V1ArtikelSerializer(artikel).data
    assert data["bilder"] == [
        {"url": "/media/bilder/teller.jpg", "content_type": "image/jpeg"},
        {"url": "/media/symbole/platz.svg", "content_type": "image/svg+xml"},
    ]


def test_artikel_bild_unbekannte_endung_kein_mime(artikel):
    """Unbekannte Endung → ``content_type: null`` (nicht erraten)."""
    Bild.objects.create(artikel=artikel, source=BildSource.UPLOAD, pfad="teller.qk9z", position=0)
    assert mimetypes.guess_type("a.qk9z")[0] is None  # Vorraussetzung: unbekannt
    data = V1ArtikelSerializer(artikel).data
    assert data["bilder"] == [{"url": "/media/bilder/teller.qk9z", "content_type": None}]


def test_artikel_decimal_nie_float(artikel):
    data = V1ArtikelSerializer(artikel).data
    assert data["preis"]["betrag"] == str(artikel.preis)
    assert isinstance(data["preis"]["betrag"], str)


# ---------------------------------------------------------------------------
# V1JobSerializer
# ---------------------------------------------------------------------------


@pytest.fixture
def job(artikel) -> Job:
    return Job.objects.create(
        aufgabe=JobAufgabe.PROMOTE,
        artikel=artikel,
        idempotenz_schluessel="client-run-42",
    )


def test_job_felder(job):
    data = V1JobSerializer(job).data
    assert data["job_id"] == job.pk
    assert data["aufgabe"] == "promote"
    assert data["status"] == "wartend"
    # Q8: idempotenz_schluessel ist POST-Interna, nicht im v1-Job-Output (§4)
    assert "idempotenz_schluessel" not in data
    assert data["artikel"]["sku"] == f"FLOH-{job.artikel.pk:06d}"
    assert data["posts"] == []
    assert data["angemeldet_am"] is None
    assert data["ablauf_zeit"] is None
    assert data["fehlermeldung"] is None


def test_job_mit_posts_und_zeiten(job):
    job.posts.create(
        plattform="kleinanzeigen",
        account_handle="rolf",
        post_id="p-1",
        url="https://kleinanzeigen.de/p/1",
        status=JobPostStatus.OK,
    )
    job.status = JobStatus.ANGEMELDET
    job.angemeldet_am = timezone.now()
    job.ablauf_zeit = job.angemeldet_am + timezone.timedelta(minutes=30)
    job.save()
    data = V1JobSerializer(job).data
    assert data["status"] == "angemeldet"
    assert data["angemeldet_am"] is not None
    assert data["ablauf_zeit"] is not None
    assert len(data["posts"]) == 1
    post_data = data["posts"][0]
    assert post_data["plattform"] == "kleinanzeigen"
    assert post_data["account_handle"] == "rolf"
    assert post_data["post_id"] == "p-1"
    assert post_data["url"] == "https://kleinanzeigen.de/p/1"
    assert post_data["status"] == "ok"
    assert post_data["erstellt_am"] is not None  # ISO-Datum (DRF-Formatierung)


# ---------------------------------------------------------------------------
# V1JobAnstellenSerializer (POST-Body)
# ---------------------------------------------------------------------------


def test_anstellen_valide():
    ser = V1JobAnstellenSerializer(
        data={"aufgabe": "promote", "artikel_sku": "FLOH-000001", "idempotenz_schluessel": "abc"}
    )
    assert ser.is_valid(), ser.errors
    assert ser.validated_data == {
        "aufgabe": "promote",
        "artikel_sku": "FLOH-000001",
        "idempotenz_schluessel": "abc",
    }


def test_anstellen_ohne_schluessel_ok():
    ser = V1JobAnstellenSerializer(data={"aufgabe": "unpromote", "artikel_sku": "FLOH-1"})
    assert ser.is_valid()
    assert "idempotenz_schluessel" not in ser.validated_data


def test_anstellen_falsche_aufgabe():
    ser = V1JobAnstellenSerializer(data={"aufgabe": "delete", "artikel_sku": "FLOH-1"})
    assert not ser.is_valid()
    assert "aufgabe" in ser.errors


def test_anstellen_leerer_sku():
    ser = V1JobAnstellenSerializer(data={"aufgabe": "promote", "artikel_sku": "  "})
    assert not ser.is_valid()
    assert "artikel_sku" in ser.errors


# ---------------------------------------------------------------------------
# V1JobErgebnisMeldenSerializer (PATCH-Body)
# ---------------------------------------------------------------------------


def test_ergebnis_vollzogen_mit_posts():
    posts = [
        {
            "plattform": "kleinanzeigen",
            "account_handle": "rolf",
            "post_id": "p-1",
            "url": "https://kleinanzeigen.de/p/1",
        }
    ]
    ser = V1JobErgebnisMeldenSerializer(data={"status": "vollzogen", "posts": posts})
    assert ser.is_valid(), ser.errors
    expected = [{**p, "status": JobPostStatus.OK} for p in posts]
    assert ser.validated_data["posts"] == expected


def test_ergebnis_vollzogen_ohne_posts_ok():
    ser = V1JobErgebnisMeldenSerializer(data={"status": "vollzogen"})
    assert ser.is_valid(), ser.errors
    assert ser.validated_data["posts"] == []


def test_ergebnis_fehlgeschlagen_verlangt_meldung():
    ser = V1JobErgebnisMeldenSerializer(data={"status": "fehlgeschlagen"})
    assert not ser.is_valid()
    assert "fehlermeldung" in ser.errors or "non_field_errors" in ser.errors


def test_ergebnis_fehlgeschlagen_mit_meldung_ok():
    ser = V1JobErgebnisMeldenSerializer(
        data={"status": "fehlgeschlagen", "fehlermeldung": "Timeout bei Kleinanzeigen"}
    )
    assert ser.is_valid(), ser.errors


def test_ergebnis_post_ohne_status_default_ok():
    """Q2: ``posts[].status`` optional, Default ``ok``."""
    ser = V1JobErgebnisMeldenSerializer(
        data={
            "status": "vollzogen",
            "posts": [
                {
                    "plattform": "bluesky",
                    "account_handle": "f.bsky.social",
                    "post_id": "1",
                    "url": "https://bsky.app/p/1",
                }
            ],
        }
    )
    assert ser.is_valid(), ser.errors
    assert ser.validated_data["posts"][0]["status"] == "ok"


def test_ergebnis_fehlender_post_feld():
    ser = V1JobErgebnisMeldenSerializer(
        data={"status": "vollzogen", "posts": [{"plattform": "x", "post_id": "p"}]}
    )
    assert not ser.is_valid()


def test_ergebnis_unerwartetes_post_feld():
    ser = V1JobErgebnisMeldenSerializer(
        data={
            "status": "vollzogen",
            "posts": [
                {
                    "plattform": "x",
                    "account_handle": "a",
                    "post_id": "p",
                    "url": "https://x.test/p",
                    "bytes": 123,
                }
            ],
        }
    )
    assert not ser.is_valid()


def test_ergebnis_falscher_post_status():
    ser = V1JobErgebnisMeldenSerializer(
        data={
            "status": "vollzogen",
            "posts": [
                {
                    "plattform": "x",
                    "account_handle": "a",
                    "post_id": "p",
                    "url": "https://x.test/p",
                    "status": "kaputt",
                }
            ],
        }
    )
    assert not ser.is_valid()


def test_ergebnis_falsches_hauptstatus():
    ser = V1JobErgebnisMeldenSerializer(data={"status": "zuruckgezogen"})
    assert not ser.is_valid()
    assert "status" in ser.errors
