"""Token-Rotation für die Jobs-API (REST v1) — Q7: manuell via Management-Command.

Aufruf:  manage.py generiere_api_token [--ausstellen]

Ohne ``--ausstellen``: zeigt das *aktuelle* Token (falls gesetzt) +
eine neu generierte Kandidaten-Id, ändert nichts.
Mit ``--ausstellen``: gibt eine frische Zufallsnummer aus, die in die
Umgebung (``FLOHMARKT_API_TOKEN``) gesetzt werden muss, und druckt
einen Hinweis für die socialmedia-Seite.

Das Token ist ein *Shared Secret*, kein Konto: flohmarkt vergleicht nur
``Authorization: Bearer <token>`` gegen ``settings.FLOHMARKT_API_TOKEN``.
Rotation = neuen Wert in die Env setzen + socialmedia-Client aktualisieren.
"""

import secrets

from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = "Jobs-API-Bearer-Token rotieren (Shared Secret via Env FLOHMARKT_API_TOKEN)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--ausstellen",
            action="store_true",
            help="Frisches Token erzeugen und ausgeben (in Env setzen + socialmedia aktualisieren).",
        )

    def handle(self, *args, **options):
        from django.conf import settings

        aktuell = getattr(settings, "FLOHMARKT_API_TOKEN", "") or ""
        if aktuell:
            self.stdout.write(self.style.SUCCESS(f"Aktuelles Token: {aktuell}"))
            self.stdout.write(f"Rotation empfohlen ab: {timezone.now():%Y-%m-%d %H:%M} (manuell)")
        else:
            self.stdout.write(self.style.WARNING("Kein Token konfiguriert (FLOHMARKT_API_TOKEN leer)."))

        if options["ausstellen"]:
            neu = secrets.token_urlsafe(32)
            self.stdout.write(
                self.style.HTTP_INFO("\nNEUES Token (in Env setzen + socialmedia-Client synchronisieren):")
            )
            self.stdout.write(neu)
            self.stdout.write(
                "  flohmarkt-Env:  FLOHMARKT_API_TOKEN=<oben>\n"
                "  socialmedia-Env: FLOHMARKT_API_TOKEN=<identisch>\n"
            )
        else:
            self.stdout.write(
                "Hint: --ausstellen für eine frische Erzeugung. "
                "Achtung: ein bereits ausgeteiltes Token wird bei Rotation ungültig."
            )
