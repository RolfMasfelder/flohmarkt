"""Base-Class für konkrete Plattform-Adapter.

Jeder Adapter ist eine Python-Class in ``src/project/core/adapters/<name>.py``
und implementiert die Methoden aus :mod:`project.core.adapter_registry`.
"""

import abc
from typing import Any

from project.core.adapter_registry import BaseAdapter as _RegistryProtocol

# Statische Basis = Registry-Protokoll, damit concrete Adapter gegen
# `Callable[[], BaseAdapter]` der Registry typisiert prüfbar sind.
BaseAdapterProtocol = _RegistryProtocol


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
