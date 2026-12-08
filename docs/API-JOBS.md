# Schnittstellenbeschreibung Jobs-API (REST v1) — flohmarkt ⇄ socialmedia

> Stand: 2026-11-29 (Entwurf, Abgleich mit socialmedia offen — siehe „Offene Punkte").
> Grundlage: `socialmedia/REQUIREMENTS.md` §4 + flohmarkt-Datenmodell (`src/project/core/models.py`).
> **Festlegung Rolf (2026-11-29): Datenbank- UND Schnittstellenfelder sind deutsch.**
> Fachspez. Abkürzungen (`sku`, `api`, `bearer`) sind erlaubt.

## 1. Design (übernommen, passt zum Bestandsmodell)

| socialmedia-Vertrag | Status | Anmerkung |
|---|---|---|
| flohmarkt = einziger Server, socialmedia = einziger Client | ✅ übernommen | bereits gegeben |
| Job-basiert (promote/unpromote), socialmedia pollt | ✅ übernommen | neues `Job`-Modell (T2) |
| Bearer-Token (Shared Secret) | ✅ übernommen | Token via Env, keine Benutzerkonten |
| `claim` + Lease-Timeout-Ablauf | ✅ übernommen | lazy-Aufräum bei GET/claim |
| Bilder als URL, socialmedia lädt selbst | ✅ übernommen | `MEDIA_URL`-Prefix existiert |
| Idempotenz pro (Job, Account) | ✅ übernommen | liegt bei socialmedia (Registry `post_id`/`url`) |
| Retry+Backoff, 429 respektieren | ✅ übernommen | liegt bei socialmedia |

## 2. Abweichungen / Anpassungen (nicht blind übernommen)

| Anforderung socialmedia | Entscheidung flohmarkt | Begründung |
|---|---|---|
| `images[].bytes` | **verworfen** | socialmedia lädt die URL selbst → Größe unbekannt und unbrauchbar |
| `images[].w / h` | **verworfen** | dito; Resize/Crop macht socialmedia, misst selbst |
| `location {city, country}` | ❓ **offen** | flohmarkt hat diese Felder nicht; v1-Vorschlag: streichen, bis Bedarf |
| `Article.status` (promotable) | **abgeleitet**: `verfuegbar` \| `verkauft` (Q5, ohne Umlaut) | flohmarkt: `verkauft:bool` + `rest_verfügbar`; abgeleitet im Serializer |
| `price {amount, currency}` | `{betrag, waehrung}`, v1 `waehrung="EUR"` hart | `Artikel.preis` ist nacktes Decimal |
| `422 invalides Article` (Wann? Wer?) | **beim Claim validieren** → `409` | Claim-Prüfung: `rest_verfügbar > 0` ∧ `¬verkauft` ∧ ≥1 Bild; sonst nie halbes Claim |
| `posts[]` in `PATCH` speichert socialmedia | **nein: flohmarkt speichert** in `JobPost` | Datenverlust-Schutz (socialmedia-DB ≠ Persistenz), UI kann „geteilt auf 4 Accounts" zeigen |
| `X-RateLimit-*` | ❓ **offen** | v1-Vorschlag: streichen (socialmedia pollt ohnehin gedrosselt); bei Bedarf nachrüsten |
| RFC 9457 `application/problem+json` (RFC 7807-Nachfolger) | ✅ übernehmen | kleiner Exception-Formatter in DRF |
| `GET /api/v1/articles?status=promotable` | ✅ übernehmen als `?status=verfuegbar` | Katalog-Fallback |
| Version `/api/v1/` | ✅ übernehmen | hängen an bestehendes `api/`-Prefix |

## 3. Endpunkte (alle `auth: Bearer-Token` außer healthz)

| Methode | Pfad | Zweck | Antworten |
|---|---|---|---|
| `POST` | `/api/v1/jobs/` | Job anstellen `{aufgabe, artikel_sku, idempotenz_schluessel?}` | `201` Job; `409` Idempotenz-Kollision/nicht-claimbar; `422` Unbekannte-SKU |
| `GET` | `/api/v1/jobs/?status=…&limit=…` | Warteschlange (`wartend` \| `angemeldet` \| `vollzogen` \| `fehlgeschlagen` \| `zurückgezogen`) | `200` Job-Liste (abgelaufene Leases→`wartend`) |
| `POST` | `/api/v1/jobs/{job_id}/claim/` | atomar claimen, `ablauf_zeit` setzen (10 min) | `200` Job+Artikel+posts; `409` doppelt claimbar |
| `PATCH` | `/api/v1/jobs/{job_id}/` | Ergebnis `{status, posts[], fehlermeldung?}` | `200` Job; `409` schon ausgeführt |
| `GET` | `/api/v1/jobs/{job_id}/` | Detail | `200` / `404` |
| `GET` | `/api/v1/artikel/?status=verfuegbar&limit=…` | Katalog (Fallback/Dry-Run) | `200` Artikel-Liste |
| `GET` | `/api/v1/artikel/{sku}/` | Einzelartikel | `200` / `404` |
| `GET` | `/api/healthz/` | Liveness | `200` (schon vorhanden) |

## 4. Schemas (v1, deutsche Bezeichner — **Finalisierung mit Rolf, s.u.**)

```jsonc
// Artikel (aus Artikel-Modell abgeleitet)
{
  "sku":            "FLOH-0001",
  "titel":         "Teller, floral, 5x",
  "beschreibung":   "…",
  "kategorie":      "Küche/Töpfe",        // Pfad (parent→name, "/"-getrennt)
  "zustand":        "gebraucht",           // enum: neu|gebraucht|defekt_funktional|defekt
  "preis": {
    "betrag":       "12.50",               // str-decimal (RFC-4122-Notation, kein float)
    "waehrung":     "EUR"
  },
  "bilder": [
    {
      "url":         "https://flohmarkt.local/media/upload/abc123.jpg",
      "content_type":"image/jpeg"           // MIME, Fachbegriff (Entscheidung Q3)
    }
  ],
  "ort":            "Münster",             // freies Text-Feld (Entscheidung Q4)
  "status":         "verfuegbar",          // enum: verfuegbar|verkauft (Entscheidung Q5)
  "erstellt_am":    "2026-11-01T10:00:00Z",
  "geaendert_am":   "2026-11-28T15:30:00Z"
}

// Job
{
  "job_id":         42,                    // int-PK, fachbegriff
  "aufgabe":        "promote",             // promote|unpromote (Entscheidung Q1)
  "artikel":        { …Artikel… },
  "status":         "wartend",             // wartend|angemeldet|vollzogen|fehlgeschlagen|zurückgezogen
  "posts": [
    {
      "plattform":    "bluesky",
      "account_handle":"flohmarkt_eur.bsky.social",
      "post_id":      "abcd1234",
      "url":          "https://bsky.app/profile/…/post/…",
      "status":       "ok",                 // ok|fehlgeschlagen|entfernt
      "erstellt_am":  "2026-11-29T08:00:00Z"
    }
  ],
  "erstellt_am":    "2026-11-29T07:58:00Z",
  "angemeldet_am":  null,                   // nullable, wird beim claim gesetzt
  "ablauf_zeit":    null,                   // nullable, lease-Deadline (UTC)
  "fehlermeldung":  null
}
```

## 5. Auth

- Header: `Authorization: Bearer <FLOHMARKT_API_TOKEN>` (Shared Secret aus Env, keine Konten).
- `POST/PATCH /jobs*`: **Pflicht**.
- `GET /jobs`, `GET /artikel`: **Pflicht** (flohmarkt ist intern nur erreichbar, aber trotzdem).
- `GET /api/healthz/`: **ohne** Auth (Uptime-Monitoring).
- Fehlender/ungültiger Token: `401` + `WWW-Authenticate: Bearer realm="flohmarkt-api"` (RFC 9457-Antwort, ab T4).
- Token-Rotation: manuell via Management-Command `python manage.py generiere_api_token --ausstellen` (Q7 implementiert, `src/project/core/management/commands/generiere_api_token.py`) — gibt Env-Hinweise für flohmarkt + socialmedia.
- Bearer-Parsing + `hmac.compare_digest` in `src/project/api/auth.py` (`ApiTokenAuthentication` + Permission `HatApiToken`); `DEFAULT_AUTHENTICATION_CLASSES` in `base.py` um die neue Klasse erweitert.
- **Smoke (2026-11-29):** `200` mit gültigem Token · `401` bei ungültigem oder fehlendem (beide mit `WWW-Authenticate: Bearer realm="flohmarkt-api"`) · `GET /api/healthz/` ohne Auth `200` · bestehende Session-/Basic-Views unverändert · `pytest tests/` → 18 passed · `ruff` clean.

## 6. Fehlerformat (RFC 9457)

```json
{
  "type": "https://flohmarkt.local/api/errors/409.html",
  "title": "Conflict",
  "status": 409,
  "detail": "Job ist bereits angemeldet oder nicht mehr verfügbar.",
  "instance": "/api/v1/jobs/42/claim/",
  "fehler_code": "job_bereits_angemeldet"
}
```

## 7. OpenAPI (dringendste Auswirkung auf socialmedia)

Sobald die obigen Schemas + Endpunkte + Fehlercodes final sind, gibt es eine
`docs/openapi.yaml` (Commit-able, automatisch aus DRF-Spectacular generiert) — **jeder
Change in der Schnittstelle = PR gegen beide Repos** (flohmarkt liefert `openapi.yaml`,
socialmedia nutzt sie als Quelle für pydantic-Schemas/Client-Skeleton).

## 8. Entscheidung (Rolf, 2026-11-29) — offen ist nichts mehr

| # | Frage | **Entscheidung** |
|---|---|---|
| Q1 | Job-Typ-Feld | **`aufgabe`** (Werte bleiben `promote`\|`unpromote`) |
| Q2 | `posts[].status` | **`ok`\|`fehlgeschlagen`\|`entfernt`** (1:1) |
| Q3 | `bilder[].content_type` | **`content_type`** (Fachbegriff/MIME) |
| Q4 | `location` | **bleibt** — als freies `ort`-Feld am Artikel (z. B. „Münster"), kein city/country-Split |
| Q5 | `Article.status` | **`verfuegbar`** (ohne Umlaut, maschinenlesbar) \| `verkauft` |
| Q6 | `X-RateLimit-*` | **v1 gestrichen** |
| Q7 | Token-Rotation | **ja**, manuell (Management-Command) |
| Q8 | `idempotenz_schluessel` | **ja**, optional, unique → 409 bei Kollision |

## 9. Abweichung socialmedia-Vertrags `REQUIREMENTS.md §4.8` (bittda synchronisieren)

- `images[].bytes`, `w`, `h` → raus; `content_type` statt `media_type`
- `location {city,country}` → `ort` (frei, Text)
- `status: promotable` → `verfuegbar`; `state` → `status` (Werte `wartend/angemeldet/vollzogen/fehlgeschlagen/zurückgezogen`)
- `kind` → `aufgabe`; `claimed_at` → `angemeldet_am`; `lease_until` → `ablauf_zeit`; `error` → `fehlermeldung`
- `X-RateLimit-*` → raus
- `idempotenz_schluessel` → optional ins `POST /jobs/`-Body
- Posts-Resultate speichert **flohmarkt** (`JobPost`), socialmedia meldet sie per `PATCH`
