"""Integrations-Tests: Adapter-Mock-Level.

V1: noch leer — sobald der erste konkrete Adapter (z. B. ``kleinanzeigen``)
einzieht, folgt hier:

- ``test_kleinanzeigen_create_uses_config``
- ``test_kleinanzeigen_retry_on_429``
- ``test_kleinanzeigen_sync_status``

Diese Tests mocken den HTTP-Client (später ``httpx2``), ohne echten Netzaufruf.
"""
