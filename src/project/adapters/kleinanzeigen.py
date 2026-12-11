"""Kleinanzeigen-Adapter — nutzt die private Mobile-API von Kleinanzeigen.de.

Backend: `kleinanzeigen-api` (PyPI, MIT, github.com/monkrel/kleinanzeigen-api)
mit `curl_cffi` (Chrome-TLS-Fingerprint; reines requests wird blockiert).

Konfiguration (Django settings / env):
    KLEINANZEIGEN_TOKEN_PATH  Pfad zur OAuth-Token-Datei (Default ~/.kleinanzeigen_api/token.json)
    KLEINANZEIGEN_LOCATION_ID  Default-Ort für Suche (z.B. Location-ID aus resolve_location)
    KLEINANZEIGEN_CATEGORY_ID  Default-Kategorie für Suche

Anmeldung (einmalig, interaktiv):
    python manage.py shell -c "from project.adapters.kleinanzeigen import KleinanzeigenAdapter; a = KleinanzeigenAdapter({}); from kleinanzeigen_api.auth import Authenticator; Authenticator(token_path=a.config['token_path']).login_interactive()"

Hinweis: Kleinanzeigen ToS verbieten Automatisierung — Client nutzt Rate-Limiting
(Standard 1.5 s zwischen Requests) und soll zurückhaltend eingesetzt werden.
"""

from __future__ import annotations

import os
from typing import Any

from django.conf import settings
from kleinanzeigen_api.auth import Authenticator
from kleinanzeigen_api.client import KleinanzeigenAPI

from project.core import adapter_registry
from project.core.adapters.base import BaseAdapter


class KleinanzeigenAdapter(BaseAdapter):
    """Artikel-Sync zu Kleinanzeigen.de.

    Mapping-Konzept:
    - ``item``: hat mindestens ``title``, ``description``, ``price`` (+ optional
      ``category``, ``location``) — konkrete Felder kommen aus dem Artikel-Model,
      das noch nicht existiert (P2). Bis dahin: dict-like Zugriff via getattr.
    - ``ext_id``: die Kleinanzeigen-ad-ID (String) als externer Key.
    """

    def __init__(self, config: dict[str, Any] | None = None, _api: Any = None):
        cfg = dict(config or {})
        cfg.setdefault(
            "token_path",
            getattr(settings, "KLEINANZEIGEN_TOKEN_PATH", None)
            or os.path.expanduser("~/.kleinanzeigen_api/token.json"),
        )
        super().__init__(cfg)
        # `_api` (optional): Dependency-Injection für Tests. Production: None → lazy.
        self._api: KleinanzeigenAPI | None = _api

    # -- Connection ------------------------------------------------------------
    @property
    def api(self) -> KleinanzeigenAPI:
        """Lazily build the underlying client (no network on import)."""
        if self._api is None:
            auth = Authenticator(token_path=self.config["token_path"])
            self._api = KleinanzeigenAPI(authenticator=auth)
        return self._api

    @property
    def logged_in(self) -> bool:
        return Authenticator(token_path=self.config["token_path"]).logged_in

    # -- Search (kein Login nötig) -------------------------------------------------
    def search(
        self,
        query: str | None = None,
        *,
        location_id: str | None = None,
        category_id: str | None = None,
        max_price: float | None = None,
        distance_km: int | None = None,
        pages: int = 1,
    ) -> list[dict[str, Any]]:
        """Suche; liefert normalisierte dict-Listen."""
        loc = location_id if location_id is not None else self.config.get("location_id")
        cat = category_id if category_id is not None else self.config.get("category_id")
        kwargs: dict[str, Any] = {"q": query, "category_id": cat}
        if loc is not None:
            kwargs["location"] = loc
        if max_price is not None:
            kwargs["max_price"] = max_price
        if distance_km is not None:
            kwargs["distance_km"] = distance_km
        listings = self.api.search(**kwargs, pages=pages)
        return [_listing_to_dict(a) for a in listings]

    def resolve_location(self, query: str) -> list[tuple[str, str]]:
        return self.api.resolve_location(query)

    def resolve_category(self, value: str) -> str | None:
        return self.api.resolve_category(value)

    # -- BaseAdapter-Interface ------------------------------------------------------
    def create(self, item, media) -> str:
        """Neue Anzeige posten; liefert die Kleinanzeigen-ad-ID."""
        ad_id = self.api.post_ad(
            title=_field(item, "title"),
            description=_field(item, "description"),
            category_id=_field(item, "category_id"),
            location_id=_field(item, "location_id"),
            price=_field(item, "price"),
            picture_urls=_media_urls(media),
        )
        return str(ad_id)

    def update(self, item, media) -> str:
        """Update bei Kleinanzeigen = löschen + neu posten (keine PUT-API).

        Achtung: der Repost erzeugt eine NEUE ad-ID — wer mit der alten ext_id
        weiterarbeiten will, muss das Mapping aktualisieren.
        """
        ext_id = _ext_id_of(item)
        self.api.delete_ad(ext_id)
        return self.create(item, media)

    def delete(self, ext_id: str) -> None:
        self.api.delete_ad(ext_id)

    def sync_status(self, ext_id: str) -> dict[str, Any]:
        ad = self.api.get_my_ad(ext_id)
        return {"ext_id": ext_id, "status": getattr(ad, "price_type", ""), "listed": ad is not None}

    def close(self) -> None:
        self._api = None
        self._closed = True


# -- Helpers ------------------------------------------------------------------------


def _field(obj: Any, name: str, default: Any = None) -> Any:
    """getattr oder dict-Zugriff, je nachdem was das item ist."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _ext_id_of(item: Any) -> str:
    ext_id = _field(item, "ext_id") or _field(item, "kleinanzeigen_id")
    if not ext_id:
        raise ValueError("item hat kein ext_id/kleinanzeigen_id — delete/update unmöglich")
    return str(ext_id)


def _media_urls(media: Any) -> list[str] | None:
    if not media:
        return None
    if isinstance(media, (list, tuple)):
        return [str(m) for m in media]
    if isinstance(media, str):
        return [media]
    return None


def _listing_to_dict(ad: Any) -> dict[str, Any]:
    """Normalisiert ein Listing-Dataclass in ein JSON-freundliches dict."""
    out: dict[str, Any] = {}
    for key in (
        "id",
        "title",
        "description",
        "price",
        "price_type",
        "url",
        "city",
        "zip_code",
        "latitude",
        "longitude",
        "size_m2",
        "rooms",
        "posted",
        "poster_type",
        "category_id",
    ):
        val = getattr(ad, key, None)
        out[key] = val
    out["images"] = [str(i) for i in (getattr(ad, "images", None) or [])]
    out["attributes"] = dict(getattr(ad, "attributes", {}) or {})
    return out


# Registry-Registration (wird beim Import ausgeführt)
adapter_registry.register("kleinanzeigen", lambda: KleinanzeigenAdapter({}))
