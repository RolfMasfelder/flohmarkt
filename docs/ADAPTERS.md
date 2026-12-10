# Adapter-Entwicklung (P1)

## Architektur-Übersicht

flohmarkt nutzt ein **plugbares Adapter-System**:

- **Registry:** `src/project/core/adapter_registry.py` — dynamisches Laden via `adapter_slug`
- **Interface:** `BaseAdapter` (ABC) in `src/project/core/adapters/base.py`
- **Konkrete Module:** in `src/project/adapters/<name>.py` (Plugable-Module)

## Wie schreibt man einen neuen Adapter?

### 1. Modul anlegen

```python
# src/project/adapters/mein_marktplatz.py
from project.core.adapters.base import BaseAdapter


class MeinMarktplatzAdapter(BaseAdapter):
    def create(self, item, media) -> str:
        # API-Call → externe ID
        raise NotImplementedError

    def update(self, item, media) -> None:
        raise NotImplementedError

    def delete(self, ext_id: str) -> None:
        raise NotImplementedError

    def sync_status(self, ext_id: str) -> dict:
        raise NotImplementedError
```

### 2. Registry-Eintrag (auto-discovery via apps.py)

In `src/project/adapters/apps.py`:

```python
from django.apps import AppConfig
from project.core import adapter_registry


class AdaptersConfig(AppConfig):
    name = "project.adapters"

    def ready(self):
        # Auto-Register aller Adapter im Package
        adapter_registry.register("mein_marktplatz", MeinMarktplatzAdapter)
```

### 3. Settings/Env-Konfiguration

```python
# src/project/settings/base.py
MEIN_MARKTPLATZ_API_KEY = env("MEIN_MARKTPLATZ_API_KEY", default=None)
MEIN_MARKTPLATZ_BASE_URL = env("MEIN_MARKTPLATZ_BASE_URL", default="https://api.example.com")
```

**Keine Hartkodierung!** Alle Secrets via `.env`.

## Wie das Zusammenspiel funktioniert

1. **Plattform-Modell** hat `adapter_slug` (z. B. `"kleinanzeigen"`)
2. `plattform.get_adapter()` → ruft `adapter_registry.get(slug)` auf
3. Registry → Factory → neue Adapter-Instanz mit `konfiguration` aus DB
4. Adapter-Methoden erhalten `item` (Artikel) + `media` (Pfade/Bytes)

## Beispiele

- **`core/adapters/base.py`:** ABC + Shared-Logik (Retry, HTTP-Client)
- **`core/adapter_registry.py`:** Dict-Singleton `{slug: factory}`
- **Konfiguration:** pro `Plattform`-Instanz in `konfiguration` (JSONB)

## TODOs für P1

- [ ] Auto-Discovery für Adapter-Module (apps.py ready())
- [ ] Mindestens ein konkretes Modul (Hello-World-Adapter)
- [ ] Tests für Registry + Adapter-Interface
- [ ] Doku: „Wie schreibe ich einen Adapter?"
