"""Tests für den Kleinanzeigen-Adapter.

Keine echten Netzwerk-Calls: ``KleinanzeigenAPI`` wird durch einen Fake
ersetzt, damit Suche/Create/Delete/etc. offline testbar bleiben.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from project.adapters.kleinanzeigen import (
    KleinanzeigenAdapter,
    _listing_to_dict,
    _media_urls,
)
from project.core import adapter_registry
from project.core.adapters.base import ArtikelPayload


class _FakeApi:
    """Minimaler Faked-Client statt MagicMock(spec=...):

    ``user_id`` ist im echten Client eine Property, die bei ersten Zugriff
    einen Netzwerk-Lookup macht. Ein MagicMock(spec=...) blockt das Setzen von
    ``user_id`` (Property-Descriptor); eine speclose Mock-Klasse ist hier
    einfacher und robuster — wir testen ja nur die Delegation.
    """

    user_id = "12345"

    def __init__(self):
        self.search = MagicMock(return_value=[])
        self.post_ad = MagicMock(return_value="999")
        self.delete_ad = MagicMock(return_value=None)
        self.get_my_ad = MagicMock(return_value=None)
        self.resolve_location = MagicMock(return_value=[])
        self.resolve_category = MagicMock(return_value=None)


@pytest.fixture()
def fake_api() -> _FakeApi:
    return _FakeApi()


@pytest.fixture()
def adapter(fake_api: _FakeApi, tmp_path: Any) -> KleinanzeigenAdapter:
    # Production-Code bekommt KEINEN echten Client injiziert — Tests prüfen so,
    # dass der Adapter ohne Injektion lazy baut (test_lazy_api_no_network_on_import).
    return KleinanzeigenAdapter(
        {"token_path": str(tmp_path / "token.json")},
        _api=fake_api,
    )


class TestHelpers:
    def test_media_urls(self):
        assert _media_urls(None) is None
        assert _media_urls("https://x/1.jpg") == ["https://x/1.jpg"]
        assert _media_urls(["https://x/1.jpg", "https://x/2.jpg"]) == [
            "https://x/1.jpg",
            "https://x/2.jpg",
        ]

    def test_listing_to_dict(self):
        class Ad:
            id = "1"
            title = "T"
            description = "D"
            price = 10.0
            price_type = "FIXED"
            url = "u"
            city = "c"
            zip_code = "z"
            latitude = None
            longitude = None
            size_m2 = None
            rooms = None
            posted = "2026-12-09T10:00"
            poster_type = "PRIVATE"
            category_id = "203"
            images: list = []
            attributes: dict = {}

        out = _listing_to_dict(Ad())
        assert out["id"] == "1"
        assert out["price"] == 10.0
        assert out["images"] == []


class TestKleinanzeigenAdapter:
    def test_registry(self):
        assert "kleinanzeigen" in adapter_registry.slugs()
        adapter_cls = adapter_registry.get("kleinanzeigen")
        assert adapter_cls is not None

    def test_lazy_api_no_network_on_import(self, tmp_path: Any):
        # Ohne Injektion bleibt _api None (Konstruktion selbst macht keinen Call).
        a = KleinanzeigenAdapter({"token_path": str(tmp_path / "token.json")})
        assert a._api is None

    def test_search_delegates(self, adapter: KleinanzeigenAdapter, fake_api: _FakeApi):
        fake_api.search.return_value = []
        out = adapter.search("fahrrad", location_id="123", category_id="203")
        fake_api.search.assert_called_once()
        assert out == []

    def test_search_leitet_filter_nur_wenn_gesetzt(self, adapter: KleinanzeigenAdapter, fake_api: _FakeApi):
        adapter.search("fahrrad")
        kwargs = fake_api.search.call_args.kwargs
        # location nicht gesetzt → darf nicht als None durchgereicht werden
        assert "location" not in kwargs
        assert kwargs["q"] == "fahrrad"
        assert kwargs["pages"] == 1

    def test_search_uebergibt_gesetzte_filter(self, adapter: KleinanzeigenAdapter, fake_api: _FakeApi):
        adapter.search("fahrrad", location_id="123", max_price=50, distance_km=10, pages=2)
        kwargs = fake_api.search.call_args.kwargs
        assert kwargs == {
            "q": "fahrrad",
            "category_id": None,
            "location": "123",
            "max_price": 50,
            "distance_km": 10,
            "pages": 2,
        }

    def test_update_loescht_und_postet_neu(self, adapter: KleinanzeigenAdapter, fake_api: _FakeApi):
        fake_api.post_ad.return_value = "neu-1"
        payload: ArtikelPayload = {
            "title": "T",
            "description": "D",
            "price": 5.0,
            "category": "",
            "location": "",
            "sku": "",
            "ext_id": "alt-99",
        }
        new_id = adapter.update(payload)
        fake_api.delete_ad.assert_called_once_with("alt-99")
        fake_api.post_ad.assert_called_once()
        assert new_id == "neu-1"

    def test_create_returns_ext_id(self, adapter: KleinanzeigenAdapter, fake_api: _FakeApi):
        fake_api.post_ad.return_value = "999"
        payload: ArtikelPayload = {
            "title": "T",
            "description": "D",
            "price": 5.0,
            "category": "",
            "location": "",
            "sku": "",
            "ext_id": "alt-99",
        }
        new_id = adapter.update(payload)
        fake_api.delete_ad.assert_called_once_with("alt-99")
        fake_api.post_ad.assert_called_once()
        assert new_id == "neu-1"

    def test_create_returns_ext_id(self, adapter: KleinanzeigenAdapter, fake_api: _FakeApi):
        fake_api.post_ad.return_value = "999"
        payload: ArtikelPayload = {
            "title": "T",
            "description": "D",
            "price": 5.0,
            "category": "",
            "location": "",
            "sku": "",
        }
        ext = adapter.create(payload)
        assert ext == "999"
        fake_api.post_ad.assert_called_once()

    def test_delete_calls_api(self, adapter: KleinanzeigenAdapter, fake_api: _FakeApi):
        adapter.delete("42")
        fake_api.delete_ad.assert_called_once_with("42")

    def test_update_without_ext_id_raises(self, adapter: KleinanzeigenAdapter):
        payload: ArtikelPayload = {
            "title": "T",
            "description": "D",
            "price": 1.0,
            "category": "",
            "location": "",
            "sku": "",
        }
        with pytest.raises(ValueError):
            adapter.update(payload)

    def test_sync_status(self, adapter: KleinanzeigenAdapter, fake_api: _FakeApi):
        ad = MagicMock()
        ad.price_type = "FIXED"
        fake_api.get_my_ad.return_value = ad
        status = adapter.sync_status("42")
        assert status["ext_id"] == "42"
        assert status["listed"] is True
