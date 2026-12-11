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
| A1 | **Adapter-Payload-Vertrag:** Adapter-Methoden (`create/update/…`) nehmen `item: Any` (dict-likes via `getattr`) — der Docstring in `adapters/kleinanzeigen.py:37` sagt selbst „konkrete Felder kommen aus dem Artikel-Model, das noch nicht existiert (P2)". Damit läuft Software gegen eine **Annahme** statt gegen ein Modell. | `adapters/kleinanzeigen.py:37`, `_field()`, `_ext_id_of()` | Definieren, **welcher Typ in den Adapter geht** (Artikel-Instanz? DTO? Mapping?) — Rolf-Entscheidung, dann Adapter+Tests darauf umstellen. | ⬜ offen — **erledigt mit B1** |
| A2 | **`PlatformStatus.preis_override` / `pp_override`** sind nur auskommentierte Zeilen (models.py:346). `effective_preis` ist ein No-Op-Stub, der so tut, als gäbe es eine Override-Semantik (models.py:365). | `core/models.py:324–365` | Entweder ADR-01-Expansion-Pfad **jetzt** realisieren (2 Spalten + Migration + Override-Logik in `effective_preis`), oder Stub + Docstring entfernen bis real. | ⬜ offen — Rolf-Entscheidung |
| A3 | **`PPOption`-Default-Invariante:** „genau eine Default-Option" wird nur in `seed_basics` garantiert, nicht in DB/Model erzwungen; `PPOption.Meta.constraints = []` ist toter Platzhalter. Zwei Defaults via Admin → `_default_pp_option_pk` nimmt willkürlich die erste. | `models.py:128`, `core/settings_access.py` | Invariante wählen: `CheckConstraint`/Admin-Guard/Single-Ton-Protection. | ⬜ offen |
| A4 | **`Artikel.ort` ist freier Text** ('Münster') — Kleinanzeigen braucht eine `location_id` (4944 = Andernach). Mapping Ort→Location-ID existiert nur als Settings-Env-Wert, nicht als Modell/Daten. | `models.py` (ort), `adapters/kleinanzeigen.py` (`resolve_location`) | Ort-Modell oder Lookup-Tabelle (PLZ↔location_id) — oder bewusst Env-only dokumentieren. | ⬜ offen |
| A5 | **`Artikel.anzahl_verfügbar`/`anzahl_verkauft` vs. `verkauft`-Flag:** dreiMQ-Quellen für „wie viel ist weg", keine Invariante (`anzahl_verkauft > anzahl_verfügbar` möglich, Flag nicht konsistent gepflegt). | `models.py:186–192` | `CheckConstraint(anzahl_verkauft <= anzahl_verfügbar)` + Definiition: wer setzt `verkauft`? | ⬜ offen |
| A6 | **`Problem_details._typ_bauen`** hartcodiert `https://flohmarkt.local/` als type-Basis — deploymentspezifisch gehört in Settings. | `api/problem_details.py` | Settings-Eintrag `FLOHMARKT_TYPE_BASE`. | ⬜ offen |
| A7 | **`JobPost.plattform`/`account_handle` als freier Text**, während `Plattform` als Modell existiert — kein FK. Doppelte Wahrheit. | `models.py:456+` | FK statt CharField, oder bewusst entkoppeln und dokumentieren. | ⬜ offen |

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
| C1 | `views.py` 491 Zeilen mischt Legacy-ViewSets + v1-APIView | Trennung (api/v1.py) bei nächster-feature-Gelegenheit |
| C2 | `adapter_registry.get()` erzeugt pro Call neue Adapter-Instanz; `logged_in` liest Token-File pro Check | Caching erst wenn Messung es verlangt |
| C3 | `Artikel.save()` SKU-Zwei-Write (save + update) | Fenster minimal; F()-Update/Signal sauberer |

## Vorgehen für jeden Abbau-Schritt

1. Eintrag hier auf 🟨 (in Arbeit) + Branch/PR-Referenz.
2. **Datenmodell-Entscheidung mit Rolf** (Feld, Constraints, Migration) → ADR.
3. Code + Tests anpassen → Flow dev→CI→PR#→Automerge→main→dev.
4. Eintrag auf ✅, MEMORY.md-Stolperstein nur bei dauerhaftem Learning.
