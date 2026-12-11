"""Artikel → Adapter-Payload Mapping (ADR-02).

Der **einzige** Ort, der das Django-``Artikel``-Modell auf den
plattform-neutralen :class:`~project.core.adapters.base.ArtikelPayload`
übersetzt. Adapter themselves bleiben plattformblind und sehen nie das Model.

Bewusste Mapping-Annahmen (Stand 2026-12-11, in SCHULDEN.md dokumentiert):
- ``category``/``location`` werden als Namen durchgereicht; die Übersetzung
  in plattformspezifische IDs (z. B. Kleinanzeigen location_id) ist
  Adapter-Aufgabe (resolve_location / resolve_category).
- ``ext_id`` trägt die bereits bekannte externen ID (für update/delete),
  wenn vorhanden.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from project.core.adapters.base import ArtikelPayload

if TYPE_CHECKING:
    from project.core.models import Artikel


def artikel_platform_ext_id(artikel: Artikel, slug: str = "kleinanzeigen") -> str:
    """Externe ID des Artikels auf einer Plattform (via PlatformStatus), "" wenn keine.

    Der einzige Ort, der diese Verknüpfung kennt — Adapter rufen das
    nicht selbst per getattr.
    """
    from project.core.models import PlatformStatus

    try:
        status = PlatformStatus.objects.select_related("platform").get(
            artikel=artikel, platform__adapter_slug=slug
        )
    except PlatformStatus.DoesNotExist:
        return ""
    return status.externe_id or ""


def artikel_payload(artikel: Artikel, *, media: list[str] | None = None) -> ArtikelPayload:
    """Baut den Payload für Adapter-Create/Update aus einem Artikel.

    Nur die Felder, die der Vertrag vorsieht — keine getattr-Annahmen.
    """
    payload: ArtikelPayload = {
        "title": artikel.titel,
        "description": artikel.beschreibung,
        "price": float(artikel.preis),
        "category": artikel.kategorie.name if artikel.kategorie_id else "",
        "location": artikel.ort,
        "sku": artikel.sku or "",
    }
    ext_id = artikel_platform_ext_id(artikel)
    if ext_id:
        payload["ext_id"] = ext_id
    if media:
        payload["media"] = list(media)
    return payload
