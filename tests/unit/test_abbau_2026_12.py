"""Tests für Schulden-Abbau (A7/C-Teil, 2026-12-11)."""

import re

import pytest
from django.db import transaction

from project.core import adapter_registry
from project.core.models import Artikel, PPOption


@pytest.mark.django_db
def test_artikel_save_setzt_sku_direkt_auf_instanz():
    """C3: nach save() trägt die Instanz die finale SKU (FLOH-<PK>) —
    ohne separaten Query auf die Instanz-Zeile."""
    pp = PPOption.objects.create(bezeichnung="Selbstabholung", kosten=0)
    a = Artikel.objects.create(titel="T", beschreibung="B", preis=5, pp_option=pp)
    assert a.sku == f"FLOH-{a.pk:06d}"
    # DB und Instanz sind konsistent (kein Zwei-Quellen-Fenster):
    assert Artikel.objects.get(pk=a.pk).sku == a.sku


@pytest.mark.django_db
def test_artikel_save_massenangebot_eine_query_je_neu():
    """C3: Der SKU-Backfill passiert in EINE Query (QuerySet.update) pro
    neuem Artikel, nicht in zwei."""
    pp = PPOption.objects.create(bezeichnung="Selbstabholung", kosten=0)
    with transaction.atomic():
        # Django zählt Queries in num_queries() — hier grob über Capture-Filter prüfen:
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as ctx:
            a = Artikel.objects.create(titel="T2", beschreibung="B", preis=5, pp_option=pp)
    assert a.sku == f"FLOH-{a.pk:06d}"
    # Genau EINE WRITE-Query für den SKU-Backfill (das F()-UPDATE). Das
    # INSERT zählt nicht mit: SKU steht im UPDATE-Statement, nicht im INSERT.
    # (refresh_from_db SELECT ist Instanz-Synchronisation, kein zweiter WRITE.)
    writes = [q["sql"] for q in ctx.captured_queries if re.search(r'UPDATE .* SET .*"sku"', q["sql"])]
    assert len(writes) == 1, writes


def test_adapter_registry_cached_instanzen():
    """C2: registry.get() liefert pro Slug DIESELBE Instanz (Adapter sind
    stateless bzgl. Registry — Caching vermeidet Neubau pro Aufruf)."""
    vorbestand = dict(adapter_registry._registry)
    try:
        adapter_registry._registry.clear()
        adapter_registry.register("test", lambda: object())
        a1 = adapter_registry.get("test")
        a2 = adapter_registry.get("test")
        assert a1 is a2
        assert adapter_registry.cache_info().hits == 1
    finally:
        # Zustand der globalen Registry für Folgetests wiederherstellen
        # (Test-Isolation — die Registry ist ein Modulsingleton).
        adapter_registry._registry.clear()
        adapter_registry._registry.update(vorbestand)
        adapter_registry.cache_info()
        from project.core.adapter_registry import _get_cached

        _get_cached.cache_clear()


def test_adapter_registry_get_unbekannt():
    with pytest.raises(LookupError):
        adapter_registry.get("gibts-nicht-hoffentlich-nie-registriert")
