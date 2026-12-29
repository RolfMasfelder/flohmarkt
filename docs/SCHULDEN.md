# SCHULDEN.md — Technische Schulden & Datenmodell-Fundament

> Angelegt 2026-12-11 (Rolf-Auftrag: Schulden festhalten, Datenmodell **vor**
> Annahmen entwickeln). Diese Datei ist das Arbeitsverzeichnis für den
> Schuldenabbau: ein Eintrag pro Schulden-Posten, Status live gepflegt.
> Stabilisierte Entscheidungen landen zusätzlich als ADR in `docs/DECISIONS.md`.

## Leitplanke (Rolf, 2026-12-11)

**Datenmodell zuerst, Code danach.** Wo Code auf „Annahmen" aufsetzt,
die kein konkretisiertes Datenmodell haben, wird das Modell entwickelt
(Feld für Feld, mit Rolf abgestimmt) und der Code **daran** angepasst —
nie umgekehrt, nie still per Annahme.

## Inventar (2026-12-11, vollständiger Code-Review)

### A) Datenmodell-Grundlagen — noch nicht konkretisiert ( blockiert Adapter-Finish )

| # | Schulden-Posten | Wo | Was fehlt | Status |
|---|---|---|---|---|
| A1 | **Adapter-Payload-Vertrag:** Adapter-Methoden (`create/update/…`) nahmen `item: Any` (dict-likes via `getattr`) — Annahme statt Modell. | `adapters/kleinanzeigen.py`, `_field()`, `_ext_id_of()` | ✅ **erledigt 2026-12-11 (ADR-02):** TypedDict `ArtikelPayload` in `core/adapters/base.py`; Mapper `core/adapters/mapping.py` (einziger Artikel→Payload-Ort, ext_id via PlatformStatus); Adapter+Tests umgestellt. | ✅ erledigt |
| A2 | **`PlatformStatus.preis_override` / `pp_override`** sind nur auskommentierte Zeilen (models.py:346). `effective_preis` ist ein No-Op-Stub, der so tut, als gäbe es eine Override-Semantik (models.py:365). | `core/models.py:324–365` | ✅ **erledigt (ADR-07):** Stub/No-Op entfernt. | ✅ erledigt |
| A3 | **`PPOption`-Default-Invariante:** „genau eine Default-Option" wird nur in `seed_basics` garantiert, nicht in DB/Model erzwungen; `PPOption.Meta.constraints = []` ist toter Platzhalter. Zwei Defaults via Admin → `_default_pp_option_pk` nimmt willkürlich die erste. | `models.py:128`, `core/settings_access.py` | ✅ **erledigt (ADR-07):** `UniqueConstraint(is_default, condition=Q(is_default=True))`, Migration 0004. | ✅ erledigt |
| A4 | **`Artikel.ort` ist freier Text** ('Münster') — Kleinanzeigen braucht eine `location_id` (4944 = Andernach). Mapping Ort→Location-ID existiert nur als Settings-Env-Wert, nicht als Modell/Daten. | `models.py` (ort), `adapters/kleinanzeigen.py` (`resolve_location`) | ✅ **erledigt (ADR-07):** bewusst Env-only (`KLEINANZEIGEN_LOCATION_ID=4944`). | ✅ erledigt |
| A5 | **`Artikel.anzahl_verfügbar`/`anzahl_verkauft` vs. `verkauft`-Flag:** dreiMQ-Quellen für „wie viel ist weg", keine Invariante (`anzahl_verkauft > anzahl_verfügbar` möglich, Flag nicht konsistent gepflegt). | `models.py:186–192` | ✅ **erledigt (ADR-07):** `anzahl_verkauft` entfernt; `anzahl_verfügbar` ist die einzige Mengenangabe (0 = verkauft), manuell gepflegt. | ✅ erledigt |
| A6 | **`Problem_details._typ_bauen`** hartcodiert `https://flohmarkt.local/` als type-Basis — deploymentspezifisch gehört in Settings. | `api/problem_details.py` | ✅ **erledigt (ADR-07):** `FLOHMARKT_TYPE_BASE` in Settings/.env.example, Fallback Request-Host. | ✅ erledigt |
| A7 | **`JobPost.plattform`/`account_handle` als freier Text**, während `Plattform` als Modell existiert — kein FK. Doppelte Wahrheit. | `models.py:456+` | FK statt CharField, oder bewusst entkoppeln und dokumentieren. | ✅ AUS GELAGERT (2026-12-11, Rolf): Referenz-Export `src/flohmarkt_export/jobs_models.py` + Schnittstellen-Contract in `~/workspace/socialmedia/REQUIREMENTS.md §4` abgeglichen (deutsche Feldnamen gemappt). Flohmarkt-Modelle bleiben vorerst (Jobs-API läuft); Ablösung, wenn Worker-Loop live geht. |

### B) Bereits behoben (2026-12-11, PR #21)

| # | Schulden-Posten | Fix |
|---|---|---|
| B1* | `JobListAnstellenView.post`: 409 für schlüssellose POSTe (get_or_create(None) matcht jede NULL-Zeile) | get_or_create nur mit Schlüssel, sonst create(); Regressionstest |
| B2 | `KleinanzeigenAdapter.update` löschte nur (Artikel verschwand still) | delete + Repost via create(), neue ad-ID zurück |
| B3 | `search()`: toter kwargs-Block, inkonsistente Übergabe | alles über **kwargs an Library-Signatur |

\* B1 berührt A1 indirekt: Die Jobs-API akzeptiert Artikel per SKU — der
Adapter-Vertrag (A1) ist davon nicht betroffen, bleibt offen.

### C) Architektur-Schulden (Priorität niedrig, bewusst notiert)

| # | Posten | Notiz |
|---|---|---|
| C1 | `views.py` 491 Zeilen mischt Legacy-ViewSets + v1-APIView | Trennung (api/v1.py) bei nächster-feature-Gelegenheit. ✅ **erledigt 2026-12-11:** `api/legacy.py` + `api/v1.py`; `views.py` = Re-Export-Shim. |
| C2 | `adapter_registry.get()` erzeugt pro Call neue Adapter-Instanz; `logged_in` liest Token-File pro Check | ✅ **erledigt 2026-12-11:** `lru_cache` auf `_get_cached(slug)`, `register()` invalidiert. Token-File-read bewusst nicht gecacht (Frische-Vorrang vor Mikro-Optimierung). |
| C3 | `Artikel.save()` SKU-Zwei-Write (save + update) | ✅ **erledigt 2026-12-11:** SKU-Backfill als DB-seitiges `F()`/`LPad`-Expression-Update + `refresh_from_db(fields=["sku"])` — Instanz und DB konsistent, genau ein WRITE. |

## Vorgehen für jeden Abbau-Schritt

1. Eintrag hier auf 🟨 (in Arbeit) + Branch/PR-Referenz.
2. **Datenmodell-Entscheidung mit Rolf** (Feld, Constraints, Migration) → ADR.
3. Code + Tests anpassen → Flow dev→CI→PR#→Automerge→main→dev.
4. Eintrag auf ✅, MEMORY.md-Stolperstein nur bei dauerhaftem Learning.
