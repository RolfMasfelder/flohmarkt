# PROJEKT.md — flohmarkt

> flohmarkt = zentrale Datenhaltung für Artikel, die auf einem oder mehreren Online-Marktplätzen
> angeboten werden sollen.
>
> **Status (2026-12-08):** P0 komplett — Jobs-API + Artikel-v1 grün (102 passed / 90 %),
> (94 Tests, ruff clean); offen: Artikel-Read-Endpoints `/v1/`, OpenAPI-Schema, Docker-PG-Beweis
> (siehe `todo_jobs_api.md`).
>
> **Doku-Quellen:** `PROJEKT.md` (diese) · `docs/arc42.md` · `docs/DECISIONS.md` (ADRs) ·
> `docs/API-JOBS.md` (REST v1 Schnittstellenbeschreibung)

## 1. Zweck & Rolle (Rolf, 2026-12-05, ersetzt frühere Framing)

- flohmarkt ist die **Datenhaltung**: Artikeldaten (Titel, Beschreibung, Preis, Zustand,
  Bilder, Kategorie, P&P-Option, Plattform-Bezug) werden zentral angelegt und verwaltet
  (Eigennutzung, kein Vertrieb).
- Die **versionierte REST-Schnittstelle** (`/api/v1`) ist **die** externe Schnittstelle.
- **Plugable Marktplatz-Module** (z. B. Kleinanzeigen, später evtl. andere) werden
  **nachgelagert** als separate Module eingefügt und **greifen auf diese Schnittstelle zu**.
  - Die Module sind **noch nicht definiert** ⇒ die Schnittstelle muss allgemein
    brauchbar sein, aber nicht spekulativ (siehe Designprinzip 1).
  - Konfigurierbar, nie hartkodiert; Module-Logik gehört **nicht** ins Core.
  - Hinweis: `core/adapters/` enthält aktuell nur `base.py` (Interface-Prototyp) —
    es existiert noch **kein** konkretes Marktplatz-Modul im Repository.
- **Eigenes Frontend/eigener Marktplatz** auf Basis derselben v1: legitime Option
  (heute existiert eine HTMX-Admin/UI, die dieselben Daten serviert).
- **socialmedia** (Parallel-Projekt) ist ein möglicher **zukünftiger** API-Client →
  **geringe Priorität (Festlegung 2026-12-05)**.
  - Der frühere „Vertrag" (socialmedia `REQUIREMENTS.md §4`) ist **keine Leitnorm** mehr;
    sein Inhalt war ein **Input** für die Jobs-API-Spezifikation (`docs/API-JOBS.md`),
    aber nicht die Vorgabe.
- **Deployment-Ziel:** eigene VM bei einem Internetprovider (noch offen, aber geplant).
- **Public GitHub-Repo** ⇒ Zero-Trust-Postur: keine hartkodierten Credentials,
  alle Schreib-Operationen nur nach Authentifizierung, HTTPS im Hosting.

## 2. Designprinzipien (Rolf, 2026-12-05)

1. **Schmales Design zuerst.**
   - Implementiert wird Kern + offensichtlich allgemeingültige Erweiterungen
     (Preise-Objekt, Bilder, Status-Lebenszyklus, Paginierung, Auth).
   - **Keine** Features für exotische zukünftige Plattformen.
   - Erweiterbarkeit bleibt (JSONB-Config, optionale FKs), aber spekulativ wird nicht.
2. **Versionierte Schnittstelle.**
   - `/api/v1` ist die erste stabile Version.
   - Anforderungen wachsen **nur** mit konkreten Modulen; Breaking Changes bedeuten
     **neue Version**, nicht leise Änderung in v1.
3. **Adapter/Module-Prinzip.**
   - Plattform-Logik ist **nicht im Core**; sie kommt in nachgelagerten, konfigurierbaren
     Modulen, die dieselbe v1-Schnittstelle nutzen.
   - In-Repo `core/adapters/` enthält aktuell nur das gemeinsame `base.py`-Interface.
     Konkrete Plattform-Adapter werden als **separate, nachgelagerte Module**
     implementiert — nicht verkleinert, aber auch nicht vorher gebaut.
4. **Zero-Trust.**
   - Secrets ausschließlich via Env (Production fail-fast, ADR-05).
   - Keine Credentials im Repo, in der DB, in Migrations, in Logs.
   - **Alle Schreib-APIs** nur hinter Bearer-Auth (v1-Standard).
   - Rate-Limiting + HSTS + HTTPS im Hosting (Caddy/Traefik, offen).
5. **Schnittstelle und UI sind unabhängige Konsumenten.**
   - HTMX-UI heute, Marktplatz-Module morgen, evtl. eigenes Frontend übermorgen —
     alle drei auf derselben `/api/v1`, nicht auf separaten Views.

## 3. Entscheidungen (Stack) — Versionen am 2026-11-19/21 geprüft

| Bereich | Wahl | Version/Hinweis |
|---|---|---|
| Sprache | Python | **3.14** (aktiver Support; 3.13 nur Security-Support) |
| Backend | Django | **6.1.3** (aktuell; 6.2 LTS ab 04/2027) |
| REST | djangorestframework | 3.18.x |
| OpenAPI | drf-spectacular | 0.30.x (`<1.0` by design → Schema-Diff bei Updates) |
| DB | PostgreSQL | **18** (via docker compose) |
| DB-Client (Py) | psycopg 3 | 3.3.x, async-fähig |
| HTTP (Adapter-Client) | httpx | async/modern |
| Frontend | **HTMX + Django-Templates** | kein Build-Step, Firefox-First (ADR-04) |
| Config | env-Variablen | Secrets **nie** in Git; nur `.env.example` |
| Tests | pytest + pytest-django | Unit: SQLite · Integration: Postgres (Compose/CI) |
| Doku | arc42 + ADRs | `docs/arc42.md`, `docs/DECISIONS.md` |
| SBOM | cyclonedx via `syft` | im CI-Workflow |

> **Entscheidung: kein FastAPI.** DRF + drf-spectacular decken REST + OpenAPI vollständig ab.
> Kein Build-Step, kein `npm`.

## 4. Datenmodell

### 4.1 — v1 Kern (2026-11-20, mit Rolf besprochen)

| Modell | Haupt-Felder | Relation |
|---|---|---|
| `Artikel` | `titel`, `beschreibung`, `kategorie?`, `zustand`, `preis`, `pp_option`, `verkauft`, `ort?`, `sku` (unique, auto `FLOH-<PK>`), `created/updated` | N→1 Kategorie · N→1 PPOption |
| `PPOption` | `bezeichnung`, `kosten`, `beschreibung?`, `is_default` | 1→1 Artikel |
| `Kategorie` | `name` (unique), `parent?` (hierarchisch) | 1→N Artikel |
| `Bild` | `artikel`, `pfad`, `alt_text?`, `position`, `is_primary` | N→1 Artikel |
| `BildSymbol` | (symbol-basierte Bilder) | N→1 Bild |
| `Plattform` | `name`, `adapter_slug`, `konfiguration` (JSONB), `is_aktiv` | 1→N PlatformStatus |
| `PlatformStatus` | `status`, `externe_id?`, `letzte_fehlermeldung?`, `created/updated` + Unique(artikel, plattform) | N→1 Artikel · N→1 Plattform |

### 4.2 — v1 Jobs (2026-11-29, eingeführt für socialmedia-Use-Case)

| Modell | Haupt-Felder | Relation |
|---|---|---|
| `Job` | `artikel`, `aufgabe` (`promote\|unpromote`), `status` (`wartend\|angemeldet\|vollzogen\|fehlgeschlagen\|zurückgezogen`), `idempotenz_schluessel?`, `angemeldet_am?`, `ablauf_zeit?`, `fehlermeldung?`, `created/updated` | N→1 Artikel |
| `JobPost` | `job`, `plattform`, `account_handle`, `post_id?`, `url?`, `status`, `created` | N→1 Job |

- **Provenienz:** `Job`/`JobPost` wurden für den socialmedia-Promote-Use-Case eingeführt.
- **Allgemein-Brauchbarkeit:** Das Job-Konzept ist transferierbar auf ein generisches
  „Artikel auf Marktplatz X bewerben", **wenn und nur wenn** das erste konkrete
  Marktplatz-Modell das erfordert.
- **Bisher nicht speculativ erweitert** (Prinzip 1: kein Feature für eine Plattform,
  die es noch nicht gibt).

*(Migrationen: `src/project/core/migrations/0001_initial.py` + `0002_artikel_ort_artikel_sku_job_jobpost.py` + `0003_artikel_sku_backfill.py`.)*

## 5. Architektur (Consumer-Sicht, Stand 2026-12-05)

```txt
┌────────────────────────────────────────────────────────────────────┐
│ Konsumenten der REST-v1-Schnittstelle                                │
│  · Marktplatz-Module (noch nicht definiert) — nachgelagert        │
│  · socialmedia (Parallel-Projekt) — geringe Priorität               │
│  · Eigene UI / eigener Marktplatz — HTMX-UI schon vorhanden        │
└─────────────────────────────────┬──────────────────────────────────┘
                                  ▼
┌────────────────────────────────────────────────────────────────────┐
│ flohmarkt (Django 6.1)                                              │
│  · Domäne: Artikel, Kategorie, PPOption, Bild, Plattform, Job,     │
│            JobPost                                                 │
│  · REST /api/v1  (DRF + drf-spectacular, Bearer-Auth, RFC 9457)   │
│  · HTMX-UI (existierend, Admin + Artikel-Front)                    │
│  · Adapter-Interface: core/adapters/base.py (Prototyp) → konkrete │
│    Marktplatz-Module werden nachgelagert (Prinzip 3)              │
│  · Settings: dev / production / testing (env, fail-fast prod)       │
├────────────────────────────────────────────────────────────────────┤
│ PostgreSQL 18  ·  static (WhiteNoise)  ·  media/                   │
└────────────────────────────────────────────────────────────────────┘
```

## 6. Security / Zero-Trust

- **Public-Repo ⇒ Zero-Trust-Basis:**
  - HTTPS (LetsEncrypt/Caddy/Traefik) im Hosting — **noch offen: Caddy vs. Traefik**
  - Secrets ausschließlich via Env; `FLOHMARKT_PROFILE=production` **fail-fast** (ADR-05)
  - `.gitignore`: echte `.env` wird nie geteilt; nur `.env.example` im Repo
  - Rate-Limiting, CORS-Defaults, HSTS in `settings/production.py`
- **Keine Credentials** im Repository, in DB-Defaults, in Migrations, in Logs
- **API-Auth (v1):** Bearer-Shared-Secret (`FLOHMARKT_API_TOKEN`, hmac-constant-time);
  alle Schreib-Endpoints erfordern; Read-Endpoints (Artikel, Jobs-Status) dürfen
  unauthentifiziert bleiben, **wenn** der Use-Case das erlaubt (Katalog-Read)
- **Kein Session-Cookie** für die v1 — bewusst, um Module-Integration einfach zu halten

## 7. Workflow / Toolchain

- **Docker Compose** (Python 3.14-slim, PostgreSQL 18)
- Entwicklung: `dev` → push → **GitHub PR → main** (Branch-Protection, Dependabot Auto-Merge nur Minors)
- CI (`.github/workflows/ci.yml`): `lint` (ruff) → `test-sqlite` (unit) → `test-postgres` → `SBOM` (syft → cyclonedx-json) → `build GHCR`
- `Makefile`: `help / venv / check / migrate / pytest / lint / up / logs / pytest-docker / schema / clean`

## 8. Status & Prioritäten (aktualisiert 2026-12-08)

| Pri | Thema | Status |
|---|---|---|
| **P0** | Datenmodell Kern (Artikel, Kategorie, Bild, PPOption, Plattform) | ✅ implementiert |
| **P0** | REST v1: Endpunkte, Serializers, Auth, Fehlerformat (RFC 9457), OpenAPI, Tests | ✅ komplett (2026-12-08): Jobs-Views + Artikel-v1 (T5.6) + Tests + Docker-PG18 (102 passed) — `todo_jobs_api.md` |
| **P0** | OpenAPI-Schema commiten + deutsche Felder sauber | ✅ `docs/openapi.yaml` generiert + validiert (0 Warnings/0 Errors), `make openapi`, Bearer-`securityScheme` im Schema |
| **P1** | Plugable Marktplatz-Module nachziehen (1. Modul: noch offen) | 💤 nach P0 |
| **P2** | socialmedia als Konsument | 💤 geringe Priorität |
| **P3** | Zahlungs-/Gebühren-Modell pro Plattform | v1 nicht vorgesehen |
| **P3** | E2E-Tests (Playwright) | nach HTMX-Basis stabil |

## 9. Offene / zu klären

- [x] GitHub branch rules + Dependabot Auto-Merge (2026-11-24, verifiziert via `gh api`)
- [ ] Caddy vs. Traefik — für Hosting bei Provider (P3)
- [ ] Playwright E2E (nach HTMX) — P3
- [ ] SBOM-Artefakt als CI-Output — offen bis GHCR-Publish stabil (P1)
- [x] **P0-Freigabe:** Rolf hat 2026-12-05 T5–T10 freigegeben (2026-12-08 komplett erledigt: T5.6 + T7 + T10 final)
- [ ] **Nächster Schritt:** Commit (P0-Finale) → danach Marktplatz-Modul-Setup (P1)

## 10. Repo-Layout (aktuell)

```txt
flohmarkt/
├── docs/
│   ├── arc42.md
│   ├── DECISIONS.md
│   ├── API-JOBS.md           # REST v1 Schnittstellenbeschreibung
│   └── openapi.yaml          # drf-spectacular-Output, via `make openapi` (T7, 2026-12-08)
├── .github/workflows/ci.yml
├── .env.example              # .env selbst niemals committen
├── .gitignore
├── PROJEKT.md                # diese Datei
├── todo_jobs_api.md          # laufende P0-Aufgaben
├── Dockerfile
├── Makefile
├── docker-compose.yml
├── manage.py
├── pyproject.toml
├── ruff.toml
├── venv/
├── src/project/
│   ├── settings/{base,development,production,testing}.py
│   ├── core/
│   │   ├── adapters/base.py            # Interface-Prototyp, noch kein Modul
│   │   ├── migrations/
│   │   │   ├── 0001_initial.py
│   │   │   ├── 0002_artikel_ort_artikel_sku_job_jobpost.py
│   │   │   └── 0003_artikel_sku_backfill.py
│   │   ├── management/commands/
│   │   │   ├── generiere_api_token.py
│   │   │   └── seed_basics.py
│   │   ├── admin.py · apps.py · forms.py · models.py · urls.py · views.py
│   │   └── templates/…
│   ├── api/
│   │   ├── auth.py            # ApiTokenAuthentication, HatApiToken + OpenAPI-Extension
│   │   ├── serializers.py     # V1ArtikelSerializer, V1JobSerializer, …
│   │   ├── problem_details.py # RFC 9457 problem+json (T4)
│   │   ├── views.py           # Jobs-API + Artikel-v1 (T5 komplett)
│   │   ├── urls.py
│   │   └── problem_details.py # RFC 9457 Formatter
│   ├── templates/
│   ├── wsgi.py · asgi.py · urls.py
└── tests/{unit,api,integration}/
