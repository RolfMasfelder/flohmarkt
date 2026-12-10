"""Typed-Accessor für projekt-eigene Settings (mypy/Pylance-freundlich).

``django.conf.settings`` wird zur Laufzeit dynamisch zusammengesetzt —
Mypy/Django-Plugin können Custom-Settings nicht statisch auflösen
(``"Settings" object has no attribute FLOHMARKT_*``). Diese Accessor-Funktionen
kapseln den Zugriff an einer Stelle; dort reicht ``getattr`` mit Default.

Nutze statt ``django_settings.FLOHMARKT_*`` die passenden Getter hier, z.B.::

    from project.core.settings_access import symbol_root
    path = Path(django_settings.MEDIA_ROOT) / symbol_root()
"""

import os
from typing import Final

from django.conf import settings

# Defaults identisch zu src/project/settings/base.py
_DEFAULT_IMAGE_ROOT: Final = "bilder"
_DEFAULT_SYMBOL_ROOT: Final = "symbole"


def image_root() -> str:
    """Unterdirektername für Artikel-Bilder (``FLOHMARKT_IMAGE_ROOT``)."""
    value: str | None = getattr(settings, "FLOHMARKT_IMAGE_ROOT", None)
    if value is None:
        return os.environ.get("FLOHMARKT_IMAGE_ROOT", _DEFAULT_IMAGE_ROOT)
    return value


def symbol_root() -> str:
    """Unterdirektername für Symbol-Bilder (``FLOHMARKT_SYMBOL_ROOT``)."""
    value: str | None = getattr(settings, "FLOHMARKT_SYMBOL_ROOT", None)
    if value is None:
        return os.environ.get("FLOHMARKT_SYMBOL_ROOT", _DEFAULT_SYMBOL_ROOT)
    return value
