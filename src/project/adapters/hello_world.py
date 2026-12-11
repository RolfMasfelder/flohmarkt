"""Hello-World-Adapter — Referenz-Implementierung für das Adapter-Interface.

Dieses Modul dient als:
1. **Test-Double** für Tests (keine echten API-Calls)
2. **Template** für neue Adapter-Module
3. **Demonstration** des Interface-Designs

Registrierung via ``@register``-Decorator in ``adapter_registry``.
"""

from typing import Any

from project.core import adapter_registry
from project.core.adapters.base import ArtikelPayload, BaseAdapter


class HelloWorldAdapter(BaseAdapter):
    """Echo-Adapter: gibt die Eingaben einfach zurück.

    Nutztbar für:
    - Unit-Tests (Mock-Verhalten ohne Netzwerk)
    - Integration-Tests (Interface-Compliance)
    - Demo-Zwecke
    """

    def __init__(self, config: dict[str, Any]):
        super().__init__(config)
        self.calls: list[tuple[str, Any]] = []  # (methode, args) für Tests

    def create(self, payload: ArtikelPayload) -> str:
        self.calls.append(("create", {"payload": payload}))
        return f"echo-{payload.get('ext_id') or payload['title'] or 'unknown'}"

    def update(self, payload: ArtikelPayload) -> str:
        self.calls.append(("update", {"payload": payload}))
        return f"echo-{payload.get('ext_id') or 'unknown'}"

    def delete(self, ext_id: str) -> None:
        self.calls.append(("delete", {"ext_id": ext_id}))

    def sync_status(self, ext_id: str) -> dict[str, Any]:
        self.calls.append(("sync_status", {"ext_id": ext_id}))
        return {"status": "echo", "ext_id": ext_id}


# Registry-Registration (wird beim Import ausgeführt)
adapter_registry.register("hello_world", lambda: HelloWorldAdapter({}))
