"""Tests für das Adapter-System (P1)."""

import pytest

from project.adapters.hello_world import HelloWorldAdapter
from project.core import adapter_registry


@pytest.mark.django_db
class TestAdapterRegistry:
    """Registry-Grundfunktionalität."""

    def test_hello_world_registriert(self):
        """Hello-World-Adapter ist nach App-Start registriert."""
        assert "hello_world" in adapter_registry.slugs()

    def test_get_liefert_instanz(self):
        """Registry.get() liefert eine Adapter-Instanz."""
        adapter = adapter_registry.get("hello_world")
        assert isinstance(adapter, HelloWorldAdapter)

    def test_get_unbekannter_slug_raises(self):
        """Unbekannter Slug → LookupError mit klarer Meldung."""
        with pytest.raises(LookupError, match="Kein Adapter für Slug"):
            adapter_registry.get("gibt_es_nicht")


@pytest.mark.django_db
class TestHelloWorldAdapter:
    """Hello-World-Adapter als Referenz-Implementierung."""

    def test_create_returns_echo_id(self):
        """create() gibt eine Echo-ID zurück (ADR-02: Payload-Vertrag)."""
        adapter = HelloWorldAdapter({})
        payload = {
            "title": "Teller",
            "description": "D",
            "price": 5.0,
            "category": "",
            "location": "",
            "sku": "",
        }
        result = adapter.create(payload)
        assert result == "echo-Teller"

    def test_update_speicherte_aufrufe(self):
        """update() wird in self.calls dokumentiert."""
        adapter = HelloWorldAdapter({})
        payload = {
            "title": "x",
            "description": "",
            "price": 0.0,
            "category": "",
            "location": "",
            "sku": "",
            "ext_id": "alt-1",
        }
        assert adapter.update(payload) == "echo-alt-1"

        assert len(adapter.calls) == 1
        methode, args = adapter.calls[0]
        assert methode == "update"
        assert args["payload"] == payload

    def test_delete_ohne_fehler(self):
        """delete() läuft durch (Echo-Verhalten)."""
        adapter = HelloWorldAdapter({})
        adapter.delete("ext-123")  # sollte nicht raiseen

        assert adapter.calls[0][0] == "delete"

    def test_sync_status_gibt_dict(self):
        """sync_status() liefert ein Dict mit Status-Info."""
        adapter = HelloWorldAdapter({})
        result = adapter.sync_status("ext-456")

        assert isinstance(result, dict)
        assert result["status"] == "echo"
        assert result["ext_id"] == "ext-456"
