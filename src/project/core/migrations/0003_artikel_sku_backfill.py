"""Data-Migration: bestehende Artikel ohne SKU bekommen FLOH-<PK>.

Neue Zeilen bekommen die SKU bereits in ``Artikel.save()``;
diese Migration deckt die Bestandsdaten ab.
"""

from django.db import migrations


def backfill_sku(apps, schema_editor) -> None:
    Artikel = apps.get_model("core", "Artikel")
    for obj in Artikel.objects.filter(sku=""):
        obj.sku = f"FLOH-{obj.pk:06d}"
        Artikel.objects.filter(pk=obj.pk).update(sku=obj.sku)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_artikel_ort_artikel_sku_job_jobpost"),
    ]

    operations = [
        migrations.RunPython(backfill_sku, migrations.RunPython.noop),
    ]
