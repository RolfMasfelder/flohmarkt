"""Base-Class für konkrete Plattform-Adapter.

Jeder Adapter ist eine Python-Class in ``src/project/core/adapters/<name>.py``
und implementiert die Methoden aus :mod:`project.core.adapter_registry`.

ADR-02: Der Vertrag zwischen Domäne und Adaptern ist :class:`ArtikelPayload`
(TypedDict). Adapter sehen NIE das Django-Model — nur den Payload.
"""

from __future__ import annotations

import abc
from typing import Any, NotRequired, TypedDict

from project.core.adapter_registry import BaseAdapter as _RegistryProtocol

# Statische Basis = Registry-Protokoll, damit concrete Adapter gegen
# `Callable[[], BaseAdapter]` der Registry typisiert prüfbar sind.
BaseAdapterProtocol = _RegistryProtocol


class ArtikelPayload(TypedDict):
    """Plattform-neutraler Vertrag für create/update (ADR-02).

    Required: title, description, price, category, location, sku.
    Not-Required: ext_id, media.
    """

    title: str
    description: str
    price: float
    category: str
    location: str
    sku: str
    ext_id: NotRequired[str]
    media: NotRequired[list[str]]


class BaseAdapter(abc.ABC, _RegistryProtocol):
    """Mixin mit Shared-Logik (HTTP-Client, Retry) für Adapter.

    Erbt das statische Protokoll aus :mod:`project.core.adapter_registry`,
    damit die Registry-Typisierung (``Callable[[], BaseAdapter]``) passt.
    """

    def __init__(self, config: dict[str, Any]):
        self.config = config
        self._closed = False

    # -- Lifecycle -------------------------------------------------------------
    def close(self) -> None:
        self._closed = True
