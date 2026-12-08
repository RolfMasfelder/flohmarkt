# ToDo: REST v1 für flohmarkt (Jobs-API + Artikel-Katalog)

> **Kontext (Stand 2026-12-05):** Diese Schnittstelle ist **flohmarkts eigene,
> versionierte API** (`/api/v1`) — sie wird von
> (a) zukünftigen **plugablen Marktplatz-Modulen** (noch nicht definiert, nachgelagert)
> und
> (b) **socialmedia** (geringe Priorität, möglicher späterer Konsument)
> konsumiert.
>
> Die frühere socialmedia-Spezifikation (`REQUIREMENTS.md §4`) war **Input** für
> `docs/API-JOBS.md`, ist aber **nicht die Leitnorm** — das Design folgt flohmarkt-eigenen
> Prinzipien (siehe `PROJEKT.md` §2): schmales Design, deutsche Bezeichner, RFC 9457.
>
> Abarbeiten Schritt für Schritt. Nach jedem Schritt: daily-memory aktualisieren + [x] markieren.
> Memory-Pfad: `.selma/workspace/memory/YYYY-MM-DD.md` (vorher `date` abfragen!)

## Status

**T0–T10 erledigt (P0 komplett) · T5.6 + T7 finalisiert am 2026-12-08 (Session 2).**
Stand 2026-12-08 Suite: **102 passed, 90 %** lokal · `make pytest-docker` (PG 18) **102 grün** · `ruff` clean ·
`make openapi` → `docs/openapi.yaml` validiert, **0 Warnings / 0 Errors**.
Altes `ArtikelViewSet` (`/api/artikel/`, Session/Basic) bleibt bewusst im Schema (Legacy-UI); `/api/v1/artikel/` = die neue Bearer-Pflicht-API.

- [x] **T0** Bestandsanalyse: flohmarkt-Modelle/API vs. damalige Anforderungen
      → Ergebnis: `.selma/workspace/memory/2026-11-29.md` (Auswertung)
- [x] **T1** `docs/API-JOBS.md` erstellen (2026-11-29): Abgleich, deutsche Bezeichner,
      offene Fragen Q1–Q8 → alle mit Rolf entschieden (API-JOBS.md §8)
- [x] **T2** Modelländerungen: `Artikel.sku` (unique, auto `FLOH-<PK>` via `save()`),
      `Artikel.ort`, neue Modelle `Job` (aufgabe/status/idempotenz_schluessel/
      angemeldet_am/ablauf_zeit/fehlermeldung) + `JobPost` (plattform/account_handle/
      post_id/url/status) — Migrations `0002` (Schema) + `0003` (SKU-Backfill),
      admin.py ergänzt (Artikel-Inline Jobs, JobAdmin mit Aktionen).
      18 Tests grün, ruff clean. (2026-11-29)
- [x] **T3** Auth: `ApiTokenAuthentication` (Bearer, `hmac.compare_digest`) +
      Permission `HatApiToken` in `src/project/api/auth.py`; `FLOHMARKT_API_TOKEN`
      aus Env in `settings/base.py`; `DEFAULT_AUTHENTICATION_CLASSES` erweitert;
      Q7-Command `generiere_api_token [--ausstellen]` in
      `src/project/core/management/commands/`.
      Smoke: 200 gültig · 401+`WWW-Authenticate` ungültig/fehlend · healthz auth-free ·
      18 Tests grün, ruff clean. (2026-11-29)
- [x] **T4** Serializers: `V1ArtikelSerializer`/`V1JobPostSerializer`/`V1JobSerializer`/
      `V1JobAnstellenSerializer`/`V1JobErgebnisMeldenSerializer` in
      `src/project/api/serializers.py`; Fehlerformat **RFC 9457** via
      `src/project/api/problem_details.py`; 20 Tests grün in
      `tests/unit/test_serializers_v1.py`. (fertig 2026-11-29, verifiziert 2026-12-02)

## Offene Aufgaben (P0)

- [x] **T5 (Teil 1)** Jobs-Views/Endpoints (2026-12-07, grün; Docker-PG-Beweis see T9) —
      je Endpunkt einzeln abhaken, SOFORT nach dem Abhaken weiter:
      - [x] **T5.0** Shared-Basis: `JobBaseView` (auth `HatApiToken`,
            `select_related("artikel")`, lazy-Lease-Fallback in `_get_job()`)
      - [x] **T5.1** `POST /jobs/` (create, `status=wartend`, optional
            `idempotenz_schluessel` → 409 bei Kollision, `422` bei unbekannter SKU —
            via `ProblemDetail`-Exception)
      - [x] **T5.2** `GET /jobs/?status=…&limit=…` (Liste, Filter nach status,
            lazy Lease-Timeout-Aufräum)
      - [x] **T5.3** `POST /jobs/{id}/claim/` (409 wenn nicht claimbar
            [rest_verfügbar ∧ ¬verkauft ∧ ≥1 Bild], `angemeldet_am`+`ablauf_zeit`
            setzen [10 min])
      - [x] **T5.4** `PATCH /jobs/{id}/` (Ergebnis melden: `posts[]` in `JobPost`
            speichern, `fehlgeschlagen`+`fehlermeldung`; erlaubte Transitions prüfen
            → sonst 409)
      - [x] **T5.5** `GET /jobs/{id}/` (Detail inkl. Artikel + Posts, 404 wenn nicht gefunden)
      - [x] **T5.6** `GET /api/v1/artikel/?status=verfuegbar|verkauft&limit=N` +
            `GET /api/v1/artikel/{sku}/` (404 bei unbekannter SKU) — **fertig 2026-12-07/08**:
            `V1ArtikelListeView`/`V1ArtikelDetailView` (Bearer `HatApiToken`), Filter `verkauft`
            = `Q(verkauft=True) | Q(anzahl_verfügbar__lte=F("anzahl_verkauft"))`, `verfuegbar` = Negation;
            `count` = Treffer vor Limit; Envelope `{count, results[]}`.
            Tests: `tests/api/test_artikel_v1.py` (12/12; Total 102 passed / 90 %).
            Altes Session-`ArtikelViewSet` bleibt unter `/api/artikel/` (Legacy-UI, dokumentiert im Schema).
      - [x] **T5.7 (Teil 1)** `urls.py`: 3 Jobs-Endpoints + healthz + `ruff` clean (2026-12-07) — Artikel unter `/v1/` steht noch aus (T5.6); Smoke optional
- [x] **T5.7** `urls.py`: 5 Endpunkte (3 Jobs + healthz + 2 Artikel-v1) + `ruff` clean (2026-12-08 final)
- [ ] **T6** ~~`urls.py`: Endpunkte einhängen~~ → **eingezogen in T5.7**
- [x] **T7** OpenAPI-Spec: `drf-spectacular` 0.30 (`ApiTokenOpenAPIExtension` + `SPECTACULAR_SETTINGS`
      in `base.py`), `@extend_schema` auf allen v1-Views, Makefile-Ziel `make openapi`,
      **`docs/openapi.yaml` generiert + validiert (0 Warnings, 0 Errors) + committbar**.
      3.0.3 statt 3.1 — drf-spectacular-Output-Version (ab 2026-12-08 akzeptiert).
      Learnings: `InlineSerializer` ist in 0.30 **keine Subclass mehr** → `inline_serializer(...)`;
      `@extend_schema_view` bricht auf bare `APIView.get` → `@extend_schema` direkt;
      `JobClaimView.post` braucht `request=None` (sonst „unable to guess serializer"-Error).
- [x] **T8 (Teil Jobs)** Tests für Jobs-Endpunkte: `tests/api/test_jobs_v1.py` 26/26 +
      `tests/api/test_auth_bearer.py` 5/5 (auth, create, list+filter, claim, double-claim,
      lease-Timeout, patch-alle-Zustände, 404/409-Szenarien) + `tests/api/test_artikel_v1.py`
      12/12 (T5.6) — 2026-12-08 final: **102 passed / 90 %**
- [x] **T9** Volle Suite grün: lokal **102 passed, 90 %**, `ruff check`+`format` clean (venv py3.13, 2026-12-08) **UND** Docker-PG18: `make pytest-docker` **102 passed** (2026-12-07/08; Fix: `pytest-cov` in Makefile-Pins nachziehen, lief sonst mit „unrecognized arguments" ab)
- [x] **T10** Memory: MEMORY.md + daily-Log aktualisieren (2026-12-08, Session 2)

## Nach P0 — explizit NUN bei konkretem Bedarf (keine Spekulation)

- [ ] **P1** Erstes plugables Marktplatz-Modul: Modul-Design erst anfangen, wenn
      **konkret bekannt** ist, welche Plattform/Anforderung an der Reihe ist.
      Module sind separate Pakete/Verzeichnisse, greifen nur auf `/api/v1` zu.
- [ ] **P2** socialmedia-Anbindung (geringe Priorität; socialmedia nutzt `openapi.yaml`)
- [ ] **P3** Gebühren-/Zahlungs-Modellierung pro Plattform
- [ ] **P3** Playwright E2E nach stabiler HTMX-Basis
