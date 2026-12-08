"""Tests für die v1-Artikel-Endpunkte (T5.6, API-JOBS §3).

- ``GET /api/v1/artikel/``          — Katalog, ``?status=…`` + ``?limit=…``
- ``GET /api/v1/artikel/{sku}/``    — Einzelartikel, 404 bei unbekannter SKU
- Bearer-Token Pflicht, RFC 9457-Fehler, ``{count, results}``-Listenformat.
"""

import secrets
from decimal import Decimal

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from project.core.models import Artikel

# Shared-Secret-Token — in-Process erzeugt (kein Shell-Literal, §Test-Sicherheit).
_TOKEN = secrets.token_urlsafe(24)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _api_token(settings):
    """Stellt für jeden Test in dieser Datei das gültige Token bereit."""
    with override_settings(FLOHMARKT_API_TOKEN=_TOKEN):
        yield


def _client(token: str | None = None) -> APIClient:
    """Client mit optionalem Bearer-Token im ``Authorization``-Header."""
    c = APIClient()
    if token is not None:
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return c


def _artikel(titel: str, anzahl: int = 1, verkauft: bool = False, **kwargs) -> Artikel:
    art = Artikel.objects.create(
        titel=titel,
        beschreibung="T5.6-Test.",
        preis=Decimal("9.90"),
        anzahl_verfügbar=anzahl,
        anzahl_verkauft=kwargs.pop("anzahl_verkauft", 0),
        verkauft=verkauft,
        **kwargs,
    )
    art.refresh_from_db()  # auto-generierte SKU laden
    return art


def test_listen_braucht_token():
    """Fehlendes/ungültiges Token → 401 (reine Bearer-Auth, kein Session-Fallback)."""
    c = _client(token=None)
    response = c.get("/api/v1/artikel/")
    assert response.status_code in (401, 403)

    c_neu = _client(token="falsch")
    r = c_neu.get("/api/v1/artikel/")
    # Ungültiges Token → 401 (nicht 200, nicht „leer")
    assert r.status_code in (401, 403)


def test_liste_gibt_zahlen_artikel_rueck():
    a1 = _artikel("Teller, 2er-Set", anzahl=2)
    a2 = _artikel("Krug, antik", anzahl=1)
    assert a1.sku and a2.sku

    r = _client(_TOKEN).get("/api/v1/artikel/")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 2
    sku_menge = {a["sku"] for a in body["results"]}
    assert sku_menge == {a1.sku, a2.sku}
    # Schema §4: deutsche Felder
    first = next(a for a in body["results"] if a["sku"] == a1.sku)
    assert first["titel"] == "Teller, 2er-Set"
    assert first["status"] == "verfuegbar"
    assert first["preis"]["betrag"] == "9.90"
    assert first["preis"]["waehrung"] == "EUR"


def test_statusfilter_verkauf_flag():
    """verkauft-Flag=true → status „verkauft", egal wie viel Bestand."""
    a1 = _artikel("Verfügbar", anzahl=3)
    a2 = _artikel("Manuell verkauft", anzahl=5, verkauft=True)

    r = _client(_TOKEN).get("/api/v1/artikel/", {"status": "verfuegbar"})
    sku_verfuegbar = {a["sku"] for a in r.json()["results"]}
    assert a1.sku in sku_verfuegbar
    assert a2.sku not in sku_verfuegbar

    r2 = _client(_TOKEN).get("/api/v1/artikel/", {"status": "verkauft"})
    sku_verkauft = {a["sku"] for a in r2.json()["results"]}
    assert a2.sku in sku_verkauft
    assert a1.sku not in sku_verkauft


def test_statusfilter_rest_zerschlagen():
    """Q5: anzahl_verfügbar==anzahl_verkauft → „verkauft", Flag irrelevant."""
    a1 = _artikel("Rest 0", anzahl=2, anzahl_verkauft=2)
    a2 = _artikel("Rest 1", anzahl=3, anzahl_verkauft=1)

    r = _client(_TOKEN).get("/api/v1/artikel/", {"status": "verkauft"})
    sku = {a["sku"] for a in r.json()["results"]}
    assert a1.sku in sku
    assert a2.sku not in sku


def test_limit_beschraenkt_liste():
    """limit=1 → genau 1 Eintrag in ``results``, ``count`` bleibt 2 (§3: count = Treffer vor Limit)."""
    _artikel("Artikel 1", anzahl=1)
    _artikel("Artikel 2", anzahl=1)

    r = _client(_TOKEN).get("/api/v1/artikel/", {"limit": "1"})
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 2
    assert len(body["results"]) == 1


def test_liste_ungueltige_paramter_400():
    c = _client(_TOKEN)
    r = c.get("/api/v1/artikel/", {"status": "spooky"})
    assert r.status_code == 400

    r2 = c.get("/api/v1/artikel/", {"limit": "-5"})
    assert r2.status_code == 400

    r3 = c.get("/api/v1/artikel/", {"limit": "abc"})
    assert r3.status_code == 400


def test_detail_gibt_zurueck_artikel_rueck():
    art = _artikel("Kaffeebecher, rot")
    r = _client(_TOKEN).get(f"/api/v1/artikel/{art.sku}/")
    assert r.status_code == 200
    body = r.json()
    assert body["sku"] == art.sku
    assert body["status"] == "verfuegbar"
    assert body["erstellt_am"] is not None


def test_detail_unbekannt_404():
    c = _client(_TOKEN)
    r = c.get("/api/v1/artikel/FLOH-481516/")
    assert r.status_code == 404
