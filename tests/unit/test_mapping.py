"""Tests für das Artikel→Payload-Mapping (ADR-02)."""

from __future__ import annotations

from project.core.adapters.mapping import artikel_payload, artikel_platform_ext_id


class TestArtikelPayload:
    def test_payload_required_felder(self, artikel):
        p = artikel_payload(artikel)
        assert p["title"] == artikel.titel
        assert p["description"] == artikel.beschreibung
        assert p["price"] == float(artikel.preis)
        assert p["sku"] == (artikel.sku or "")

    def test_ext_id_aus_platformstatus(self, artikel, plat_kleinanzeigen):
        from project.core.models import PlatformStatus

        PlatformStatus.objects.create(artikel=artikel, platform=plat_kleinanzeigen, externe_id="ext-77")

        assert artikel_platform_ext_id(artikel) == "ext-77"
        p = artikel_payload(artikel)
        assert p["ext_id"] == "ext-77"

    def test_ohne_platformstatus_kein_ext_id(self, artikel):
        p = artikel_payload(artikel)
        assert "ext_id" not in p

    def test_media_nur_wenn_gegeben(self, artikel):
        assert "media" not in artikel_payload(artikel)
        p = artikel_payload(artikel, media=["https://x/1.jpg"])
        assert p["media"] == ["https://x/1.jpg"]
