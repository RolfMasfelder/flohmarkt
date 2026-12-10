"""Apps-Konfiguration für Adapter-Module.

Auto-Discovery: Lädt alle Adapter-Module im Package und registriert sie.
"""

from django.apps import AppConfig


class AdaptersConfig(AppConfig):
    name = "project.adapters"
    verbose_name = "Marktplatz-Adapter"

    def ready(self):
        # Auto-Discovery: Import aller Adapter-Module im Package.
        # Jedes Modul registriert sich beim Import selbst via
        # ``adapter_registry.register(...)`` — der Import reicht aus.
        from project.adapters import (  # noqa: F401
            hello_world,
            kleinanzeigen,
        )
