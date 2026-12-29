"""Adapter-Registry: dynamisches Laden von Plattform-Adaptern via ``adapter_slug``.

P1-Setup: Auto-Discovery via ``apps.py ready()`` (Plugable-Module).

ADR-02: Der Payload-Vertrag ist ``ArtikelPayload``
(:class:`project.core.adapters.base.ArtikelPayload`, TypedDict).

C2 (2026-12-11): ``get()`` cacht die Adapter-Instanz pro Slug (``lru_cache``),
damit der häufige Look-up-Pfad (Pro Request ein Adapter-Bau) keinen
Factory-Aufruf mehr provokiert. ``register()`` invalidiert den Cache, eine
späte Registrierung liefert nie einen negativen/stale Treffer.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from project.core.adapters.base import ArtikelPayload


class BaseAdapter(Protocol):
    """Zentrales Adapter-Interface (Kernentscheidung der Architektur).

    Die Domäne kennt nur dieses Interface. Adapter implementieren:

    - ``create(payload)`` → externe ID
    - ``update(payload)`` → neue externe ID
    - ``delete(ext_id)``
    - ``sync_status(ext_id)`` → Status-Info

    Payload-Vertrag: ``ArtikelPayload`` (TypedDict, ADR-02).
    """

    def create(self, payload: ArtikelPayload) -> str: ...

    def update(self, payload: ArtikelPayload) -> str: ...

    def delete(self, ext_id: str) -> None: ...

    def sync_status(self, ext_id: str) -> dict[str, Any]: ...


# Registry-Singleton (pro-Process; Stateless, Adapter selbst konfigurierbar)
_registry: dict[str, Callable[[], BaseAdapter]] = {}


def register(slug: str, factory: Callable[[], BaseAdapter]) -> None:
    _registry[slug] = factory
    _get_cached.cache_clear()


@cache
def _get_cached(slug: str) -> BaseAdapter:
    """Cache-Layer: ein Factory-Aufruf pro Slug (C2)."""
    try:
        factory = _registry[slug]
    except KeyError as exc:
        raise LookupError(f"Kein Adapter für Slug {slug!r}. Registriert: {sorted(_registry)}") from exc
    return factory()


def get(slug: str) -> BaseAdapter:
    try:
        return _get_cached(slug)
    except LookupError:
        _get_cached.cache_clear()
        raise


def cache_info() -> Any:
    """Cache-Statistik für Tests/Instrumentierung (C2)."""
    return _get_cached.cache_info()


def slugs() -> list[str]:
    return sorted(_registry)
