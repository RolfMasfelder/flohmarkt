"""API-Views — Shimm-Modul (Schulden-Posten C1, 2026-12-11).

Die Implementierung ist aufgesplittet nach Auth-Konzept:

- ``project.api.legacy``: Legacy-ViewSets (Session/Basic, ``IsAuthenticated``).
- ``project.api.v1``: v1-Endpoints (Shared-Secret-Bearer-Token, RFC 9457).

Dieses Modul re-exportiert nur noch die öffentlichen Namen, damit bestehende
Importe (``project.api.urls``, Tests) stabil bleiben.
"""

from project.api.legacy import (
    ArtikelViewSet,
    HealthzView,
    PlattformViewSet,
    PPOptionViewSet,
)
from project.api.v1 import (
    Conflict,
    JobBaseView,
    JobClaimView,
    JobDetailView,
    JobListAnstellenView,
    UnprocessableEntity,
    V1ArtikelDetailView,
    V1ArtikelListeView,
    _artikel_claimbar,
    _artikelfilter,
)

__all__ = [
    "ArtikelViewSet",
    "Conflict",
    "HealthzView",
    "JobBaseView",
    "JobClaimView",
    "JobDetailView",
    "JobListAnstellenView",
    "PPOptionViewSet",
    "PlattformViewSet",
    "UnprocessableEntity",
    "V1ArtikelDetailView",
    "V1ArtikelListeView",
    "_artikel_claimbar",
    "_artikelfilter",
]
