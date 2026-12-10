# flohmarkt — Projektstatus

Stand: 2026-11-25. Diese Doku ist der aktuelle, konsolidierte Überblick (Versionen, Datenmodell, Oberfläche, Architektur, Betrieb).

## 1. Was installiert ist

| Komponente | Version | Bemerkung |
|---|---|---|
| Python | 3.14 (Docker-Image), 3.13 (lokale `venv/`) | Target laut `pyproject.toml`: py314 |
| Django | 6.1.3 | aktueller 6.1er-Stand (6.2 LTS erst ab 04/2027) |
| djangorestframework | 3.18.3 | REST-API unter `/api/` |
| drf-spectacular | 0.30.0 | OpenAPI-Schema + Swagger/ReDoc |
| psycopg | 3.3.9 (binary) | PG-18-kompatibel |
| gunicorn | ≥27 | WSGI-Server im Image |
| whitenoise | ≥6.12 | Statische Dateien |
| django-environ | 0.14.0 | Settings-Env-Read |
| httpx | ≥0.28 | (für Adapter/HTTP) |
| Dev | pytest 9.x, pytest-django 4.14, ruff 0.17 | `[dev]`-Extras, nicht im Prod-Image |
| PostgreSQL | 18 (via Compose) | Volume `flohmarkt_pgdata` |

Dependencies sind in `pyproject.toml` gepinnt (alle Major-Upper-Bounds, s. Memory "Versions-Pins").

## 2. Datenstrukturen (App `project.core`, 7 Modelle)

Einzelne Migration `0001_initial`, angehängt.

- **`Artikel`** — zentral. Titel, Beschreibung, Kategorie (FK, optional), Zustand (`neu/gebraucht/defekt_funktional/defekt`), **ein Basispreis** (`preis`), P&P-Option (FK, Default = 0 € = Selbstabholung), `anzahl_verfügbar` + `anzahl_verkauft` (→ `rest_verfügbar`), `verkauft`-Flag.
- **`Kategorie`** — hierarchisch über FK `parent` (optional).
- **`Plattform`** — Name, `adapter_slug` (Registry in `core.adapter_registry`), `konfiguration` (JSONB, keine Secrets!), `is_aktiv`. Seed liefert: *Kleinanzeigen* (adapter `kleinanzeigen`).
- **`PPOption`** — separate Tabelle. Ge-seeded: *Selbstabholung 0,00 € (default), Paket 3,99 €, Maxi-Paket 8,99 €*.
- **`Bild`** — pro Artikel, `source` = `upload` (Pfad in `MEDIA_ROOT/FLOHMARKT_IMAGE_ROOT`) **oder** `symbol` (FK → BildSymbol). DB-Constraint `bild_source_exklusiv` erzwingt genau eine Quelle. `is_primary` = Cover.
- **`BildSymbol`** — Bibliothek von Platzhalter-Bildern (Pfad relativ zu `MEDIA_ROOT/FLOHMARKT_SYMBOL_ROOT`).
- **`PlatformStatus`** — NxM Artikel×Plattform. Status (`aktiv/inaktiv/gesperrt/fehlgeschlagen`), `externe_id`, `letzte_fehlermeldung`, `letzte_sync`, UniqueConstraint (Artikel, Plattform). Erweiterungen (`preis_override`, `pp_override`) sind dokumentiert, aber noch **keine** DB-Spalten.

Kernprinzipien (v1, mit Rolf festgelegt, 2026-11-20): ein Preis pro Artikel (Override erst pro Plattform), P&P als separate Tabelle, Bilder in 2 Quellen, Menge via `anzahl_*`.

**Aktueller Datenbestand (2026-11-25):** 1 Demo-Artikel („Test-Fahrrad", 45,00 €, 2 Stück — entstanden beim POST-Test), 0 Kategorien, 0 Bilder, 1 Plattform (Kleinanzeigen), 3 P&P-Optionen. Die Plattform- und P&P-Daten stammen aus `seed_basics`. Plus Superuser `admin/admin` (nur für lokale Tests!).

## 3. Benutzeroberflächen

| Endpunkt | Beschreibung |
|---|---|
| `/` | **Artikel-Liste** (HTMX-UI, neueste zuerst) |
| `/artikel/neu/` | Artikel anlegen (Formular-View) |
| `/artikel/<pk>/` | Artikel-Detail (mit Bildern + Plattformstatus) |
| `/artikel/<pk>/bearbeiten/` | Artikel bearbeiten |
| `/admin/` | Django-Admin (⚠️ **noch kein Superuser angelegt**) |
| `/api/` | DRF-REST-API (GET-Read-API für Artikel; unauthentifiziert = 403) |
| `/api/schema/` | OpenAPI-Schema (JSON) |
| `/api/swagger/` | Swagger-UI |
| `/api/redoc/` | ReDoc |

Die HTMX-Views sind klassische Django-ClassViews (`ListView`, `CreateView`, `DetailView`, `UpdateView`) mit `ArtikelForm` — bewusst ohne JS-Build-Chain.

**Bekannte Diskrepanz (offener Fix):** `ArtikelListeView` dokumentiert „alle *aktiven* (nicht verkauft)", filtert aber faktisch **nicht** auf `verkauft=False`. Entweder Filter ergänzen (`filter(verkauft=False)`) oder Docstring anpassen — Entscheidung offen.

## 4. Architektur

```txt
flohmarkt/            Projekt-Root (ein einziger git-Repo, kein Monorepo mit Submodulen)
├── src/project/
│   ├── settings/     base + development + production + testing (django-environ gesteuert)
│   ├── core/         Domain-Modell, HTMX-Views, Formular, Adapter-Registry, Admin, seed_basics
│   └── api/          DRF-REST-API (Serializers, Views, urls)
├── tests/            pytest (lokal SQLite-Testprofil, CI/Compose PG-Testprofil)
├── docs/             arc42.md, DECISIONS.md, STATUS.md (diese Datei)
├── docker-compose.yml  Dev-Stack (app + db + optional db-tests)
├── Dockerfile        prod-Image (Gunicorn + WhiteNoise, Python 3.14)
└── Makefile          Dev-/Build-/Test-Targets (s. unten)
```

Profillogik (`FLOHMARKT_PROFILE`):

- `development` — lokale Docker-Instanz ohne TLS-Front.
- `testing` — `POSTGRES_HOST` leer → SQLite (schnell, lokal), gesetzt → PG 18 (CI, `make pytest-docker`).
- `production` — Gunicorn-Worker (wird im Compose-Befehl vor `gunicorn` aufgerufen; Migrations + Seed laufen zuerst, idempotent).

## 5. Docker oder docker-compose?

**Beides, aufgeteilt:**

- `Dockerfile` baut ein **produktionsnahes Single-Image** `flohmarkt:dev` (Python 3.14, Gunicorn, WhiteNoise, ohne pytest).
- `docker-compose.yml` orchestriert den **Dev-Stack**:
  - `app` (Build: `flohmarkt:dev`, Port 8000, Volumes `media` + `symbols`, startet mit `migrate && seed_basics && gunicorn -w 2`)
  - `db` (Postgres 18, Volume `pgdata` an `/var/lib/postgresql`)
  - `db-tests` (optional, Compose-Profil `tests`, nur für `make pytest-docker`)
- Kein lokaler Postgres-Server auf dem Host; alles läuft in Containern.

### Makefile-Targets (Kurzfassung)

| Befehl | Zweck |
|---|---|
| `make venv` | venv + Abhängigkeiten (inkl. Dev) |
| `make check` / `migrate` / `seed` | Django-Basistasks (dev) |
| `make run` | Dev-Server (ohne Docker) |
| `make pytest` | Tests, SQLite-Testprofil (lokal) |
| `make pytest-docker` | Tests gegen PG 18 (Compose-Profil `tests`) |
| `make lint` / `format` | Ruff |
| `make up` / `down` / `logs` | Docker-Compose-Steuerung |
| `make schema` | OpenAPI nach `docs/schema.json` |
| `make clean` | Cache/Build-Artefakte |

## 6. Wie den Stand als laufende Anwendung sehen

**Der Stack läuft bereits.** (Stand 2026-11-25, Container `Up 2 days`.)

Schnell-Check + Zugriff:

```bash
# Status
docker compose ps
curl -I http://localhost:8000/api/          # 401/403 = API da
curl -s  http://localhost:8000/             # HTMX-HTML-Liste

# Oberfläche im Browser
#  Artikel-Liste:       http://localhost:8000/
#  Artikel anlegen:     http://localhost:8000/artikel/neu/
#  API-Explorer:        http://localhost:8000/api/swagger/
#  API-Schema (JSON):   http://localhost:8000/api/schema/

# Falls nicht erreichbar: Stop & (Re-)Start
docker compose logs -f --tail=100
docker compose up --build -d
```

Erwartet ist aktuell: **1 Demo-Artikel („Test-Fahrrad")**, 3 P&P-Optionen + 1 Plattform (Kleinanzeigen) im Admin bzw. API. **Admin-Login: `admin` / `admin`** (nur lokal — nie in Production verwenden!).

## 7. Bekannte Baustellen (nächste Schritte)

1. **Security** (erinnert): `admin/admin` ist nur für lokale Tests gedacht — bei Produktion/Deployment sofort ändern bzw. neu anlegen.
2. **`ArtikelListeView`-Filter** auf `verkauft=False` (oder Docstring anpassen).
3. **Bilder hochladen:** Formular hat (noch) keinen expliziten Bild-Upload-Flow; `BildSymbol` wird noch nicht per UI gepflegt.
4. **`preis_override` / `pp_override`** in `PlatformStatus` sind als DB-Spalten noch offen (kommentiert aus, s. `models.py`).
5. **WhiteNoise-Warning** bei pytest: `No directory at /app/staticfiles/` — testing-Profil setzt STATIC_ROOT, aber `collectstatic` lief nicht (harmlos, nur Noise).

Erledigt 2026-11-25: Superuser `admin/admin` angelegt; `db_test.sqlite3`-Relikt entfernt.

**Fixes 2026-11-25 (Session 2):**

- Superuser `admin/admin` angelegt (lokaler Test nur! → `.gitignore`-Reminder: nie im echten Deployment mit diesem Passwort).
- `core/artikel_form.html` war eine eigenständige Template (`extends base.html`) aber wurde mit `{% include %}` eingebunden → leerer Hauptbereich. Fix: reines Snippet; Einbindungen in `artikel_anlegen.html`/`artikel_bearbeiten.html` nun korrekt in `{% block content %}`.
- Django-Template-Comment-Kopfkram (`{% … %}` im Comment) → 50er → auf eine Zeile.
