# DECISIONS.md — Architecture Decision Records (ADRs)

Format: ADR-NN · Kurz · Status (akzeptiert/verworfen/nicht-kraft) · Kontext ·
Entscheidung · Konsequenzen. Nur **stabilisierte** Entscheidungen landen hier —
detailliertere Begründung in `docs/arc42.md`.

---

## ADR-01 · Ein Preis pro Artikel, nicht pro Plattform

- **Status:** akzeptiert (2026-11-20)
- **Kontext:** Artikelpreis auf Kleinanzeigen vs. ebay unterscheiden sich oft
  (Fees). Komplexität pro-Plattform-Preis wäre groß (Synchronisation,
  Abweichungs-Tracking).
- **Entscheidung:** `Artikel.preis` ist der **einzige** Preis pro Artikel.
  Plattformgebühren werden v1 nicht modelliert.
- **Konsequenzen:**
  - Einfache UI (ein Feld), keine Feels-Logik pro Plattform.
  - Preis-Ableitung aus Gebühren (z.B. „+15 % eBay") ist ein laterales Feature
    (Adapter-Rechungsmodell) — v1 aus.
  - **Expansion-Pfad:** Spätere `PlatformStatus.preis_override` (nullable)
    ermöglicht Abweichung pro Plattform ohne Schema-Break.

## ADR-02 · PPOption als eigene Tabelle

- **Status:** akzeptiert (2026-11-20)
- **Kontext:** P&P-Preis (0 € = Selbstabholung) ist eine **feste** Wahl (z.B.
  „3 € versichert", „5 € DHL") und gilt für den Artikel, nicht nur für eine
  Plattform. Echte Variante in 2 Feldern (`pp_preis`, `pp_beschreibung`) wäre
  zu stumm; 2 Tabellen wären überdimensioniert.
- **Entscheidung:** `PPOption` = 1:1 FK vom Artikel (Default: neue Option wird
  angelegt). `preis` default 0.00 € (Selbstabholung).
- **Konsequenzen:**
  - Artikel ohne PPOption (Self-Pickup) ist trivial: 0 €-Option.
  - Neue PPOptionen (z.B. „Nachnahme") sind Daten, keine Migration.
  - 1:1 ist **logisch**, nicht physisch — keine DB-Vollständigkeit-Notwendigkeit.

## ADR-03 · Adapter-Layer für Plattformen (Kleinanzeigen v1)

- **Status:** akzeptiert (2026-11-21)
- **Kontext:** Kleinanzeigen hat **keine offizielle öffentliche API**;
  `api.kleinanzeigen.de` ist die interne App-API (CORS-Bypass, Sessions).
  Offizielle API-Referenz: keine. Unofficial: `monkrel/kleinanzeigen-api`
  (Python, inaktiver Stand — **Nicht** als Dependency).
- **Entscheidung:** `core/adapters/base.py` mit `Protocol`/ABC;
  `core/adapter_registry.py` mit slug→Impl-Karte; Kleinanzeigen-Adapter v1.
  **Kein** Hardcoding in ViewSets — jeder API-Call geht durch den Adapter.
- **Konsequenzen:**
  - Breaking-Change in der Plattform-API ⇒ nur 1 Datei zu patchen, Backends
    und Frontend bleiben stabil.
  - Rate-Limits/Backoff sind Adapter-Kompetenz (nicht in der Web-App).
  - Feature-Flags via `Adapter.slug`-Präsenz in `core/adapter_registry.py`
    (deaktivierter Adapter = kein Eintrag in der Registry).

## ADR-04 · Kein Build-Step für das Frontend

- **Status:** akzeptiert (2026-11-21), ab 2026-11-20
- **Kontext:** Firefox-First (kein `node_modules`-Build-Step). Performance < 5k
  Artikel. Kein CDN-Notwendigkeit v1. WhiteNoise genügt.
- **Entscheidung:** Django Templates + HTMX + Vanilla JS. HTMX via CDN
  (kein Local-Package). Keine SPA, kein `npm`.
- **Konsequenzen:**
  - `Dockerfile` bleibt schlank (kein Node-Layer).
  - UI-Komplexität begrenzt (HTMX-Events, keine React-Virtualisierung).
  - Für größere Features (Drag&Drop, Live-Search) später:
    `django-cotton` oder HTMX-Alternative (z.B. `htmx-boosted`) — ADR-erforderlich.

## ADR-05 · Settings-Leiter: base + {development, production, testing}

- **Status:** akzeptiert (2026-11-21)
- **Kontext:** `FLOHMARKT_PROFILE` steuert das Settings-Modul;
  `testing` = SQLite-by-Default (kein Postgres in CI-Pipeline für Unit-Tests),
  `production` = fail-fast (`SystemExit` bei fehlenden Secrets).
- **Entscheidung:** `project.settings.{base,development,production,testing}`.
  `DJANGO_SETTINGS_MODULE` aus Env (`FLOHMARKT_PROFILE`).
- **Konsequenzen:**
  - `pyproject.toml`: `DJANGO_SETTINGS_MODULE = "project.settings.testing"`
    als Default (pytest).
  - Production: `ALLOWED_HOSTS`, `SECRET_KEY`, `POSTGRES_*` — alle hart.
  - Keine `.env` im Repo — `.env.example` + `.env.ci` als Referenz.

## ADR-06 · Python 3.14 / Django 6.1

- **Status:** akzeptiert (2026-11-19), Version check 2026-11-21
- **Kontext:** Aktiver Support bis ~2027 (3.14 bis 2028+).
  Django 6.1.x ist aktives Non-LTS (LTS = 6.2, ab 2027-04).
- **Entscheidung:** `requires-python >=3.14,<3.15` in `pyproject.toml`;
  `Django >=6.1,<6.2`. Django 6.2 LTS als Upgrade-Pfad (2027-04).
- **Konsequenzen:**
  - `ruff` mit `target-version = "py314"`.
  - Kein `from django.utils import deprecation` — `RemovedInDjango*`-Warnings
    werden gefixt.
  - `pytest-django >=4.11`.

---

## ADR-02: Adapter-Payload-Vertrag — ArtikelPayload (TypedDict) + Mapper + Payload-Protokoll
**Datum:** 2026-12-11 · **Status:** akzeptiert (Rolf: "Kombination 2+3") · **Schulden:** A1

### Entscheidung
1. **`ArtikelPayload` = TypedDict** in `core/adapters/base.py` — der Vertrag,
   den Adapter von create/update bekommen:
   `title`, `description`, `price`, `category`, `location`, `sku` (alle required),
   `ext_id`, `media` (not_required). Kein `Any`/getattr mehr in Adaptern.
2. **Mapper `artikel_payload(artikel)`** in `core/adapters/mapping.py` —
  Einziger Ort, der Artikel→Payload übersetzt. Adapter bleiben plattformblind.
3. **Protokoll-Typing:** `adapter_registry.BaseAdapter.create/update` nimmt
   `ArtikelPayload` statt `Any`.

### Begründung
- Adapter wurden gegen eine Annahme gebaut ("Artikel-Model existiert noch nicht")
  → getattr/Any-Rand. TypedDict macht den Vertrag explizit, testbar, ohne
  Kopplung an das Django-Model (minimale Kopplung, wie von Rolf gewünscht).
- Ein Mapper statt Adapter-eigener getattr-Helfer → eine Wahrheit pro Feld.

### Konsequenzen
- `_field()`/`_ext_id_of()` fallen weg; delete braucht keine Payload mehr (ext_id explizit).
- Payloads müssen vor create/update vollständig sein — Fehler werden früh (Mapper).
- Weitere Adapter (eBay) implementieren gegen denselben Vertrag.

## ADR-07 · Datenmodell-Aufräumen: Override-Stubs raus, PPOption-Default constrained, Mengenangabe geschlichtet, Type-Basis konfigurierbar
**Datum:** 2026-12-11 · **Status:** akzeptiert (Rolf-Entscheidungen) · **Schulden:** A2, A3, A4, A5, A6

### Entscheidung
- **A2:** `preis_override`/`pp_override`-Stub + No-Op-`effective_preis` entfernt —
  Override-Semantik wird erst realisiert, wenn ein Bedarf existiert (ADR-01-Expansion-Pfad bleibt dokumentarisch offen).
- **A3:** Invariante „genau eine Default-PPOption (0,00 € = Selbstabholung)" jetzt
  DB-erzwingen via `UniqueConstraint(fields=["is_default"], condition=Q(is_default=True))`.
  Pflege der Defaults passiert manuell; kein „Scope"-Konzept (bew verworfen als überflüssig).
- **A4:** `Artikel.ort` bleibt Freitext; Mapping Ort→Kleinanzeigen-`location_id`
  ist bewusst **Env-only** (`KLEINANZEIGEN_LOCATION_ID=4944` = Andernach in `.env`).
  Kein Ort-Modell, solange eine Region/Deployment genügt.
- **A5:** `anzahl_verkauft` entfernt — Mengenangabe geschlichtet auf
  **`anzahl_verfügbar`** (einzige Wahrheit; 0 = verkauft). `rest_verfügbar`-Property
  entfällt; Q5-Status ableiten aus `verkauft`-Flag ODER `anzahl_verfügbar == 0`.
  Verkauf wird manuell gepflegt (keine Buchhaltungs-Azoren im Datenmodell).
- **A6:** Type-Basis für Problem-Details konfigurierbar: `FLOHMARKT_TYPE_BASE`
  (Settings + `.env.example`); Fallback ohne Setzung: Host der Anfrage bzw. `http://localhost/`.

### Konsequenzen
- Migration 0005 (RemoveField anzahl_verkauft + help_text-Änderung).
- API-Serializer/Filter/Tests umgestellt; 131 passed, 92% lokal.
