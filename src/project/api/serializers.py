"""DRF-Serializers — Artikel, P&P, Plattform, Bilder, Status."""

from __future__ import annotations

import mimetypes
from decimal import Decimal
from pathlib import Path
from urllib.parse import urljoin

from django.conf import settings as django_settings
from rest_framework import serializers

from project.core.models import (
    Artikel,
    Bild,
    BildSource,
    BildSymbol,
    Job,
    JobAufgabe,
    JobPost,
    JobPostStatus,
    JobStatus,
    Kategorie,
    PlatformStatus,
    Plattform,
    PPOption,
)
from project.core.settings_access import image_root, symbol_root


class KategorieSerializer(serializers.ModelSerializer):
    class Meta:
        model = Kategorie
        fields = ["id", "name", "parent"]


class BildSymbolSerializer(serializers.ModelSerializer):
    class Meta:
        model = BildSymbol
        fields = ["id", "bezeichnung", "beschreibung"]


class PPOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PPOption
        fields = ["id", "bezeichnung", "kosten", "beschreibung", "is_default"]
        read_only_fields = ["is_default"]


class BildSerializer(serializers.ModelSerializer):
    """Read-Only-Darstellung: Pfad (upload) ODER Symbol-Bez (symbol)."""

    symbol_detail = BildSymbolSerializer(source="symbol", read_only=True)

    class Meta:
        model = Bild
        fields = [
            "id",
            "source",
            "pfad",
            "symbol",
            "symbol_detail",
            "alt_text",
            "position",
            "is_primary",
        ]
        read_only_fields = [
            "id",
            "source",
            "pfad",
            "symbol",
            "alt_text",
            "position",
            "is_primary",
        ]


class PlatformStatusSerializer(serializers.ModelSerializer):
    platform_name = serializers.CharField(source="platform.name", read_only=True)

    class Meta:
        model = PlatformStatus
        fields = [
            "id",
            "platform",
            "platform_name",
            "status",
            "externe_id",
            "letzte_sync",
            "letzte_fehlermeldung",
        ]


class ArtikelSerializer(serializers.ModelSerializer):
    """Read-Only-Darstellung (mit Bildern, Status und abgeleiteten Feldern)."""

    images = BildSerializer(source="bilder", many=True, read_only=True)
    plattformstatus = PlatformStatusSerializer(source="plattformstatus_set", many=True, read_only=True)

    # Abgeleitete Felder — explizit deklariert (ModelSerializer kennt sie nicht)
    rest_verfügbar = serializers.IntegerField(read_only=True)
    pp_bezeichnung = serializers.SerializerMethodField()
    pp_kosten = serializers.SerializerMethodField()
    kategorie_name = serializers.SerializerMethodField()

    class Meta:
        model = Artikel
        fields = [
            "id",
            "titel",
            "beschreibung",
            "kategorie",
            "kategorie_name",
            "zustand",
            "preis",
            "pp_option",
            "pp_bezeichnung",
            "pp_kosten",
            "anzahl_verfügbar",
            "anzahl_verkauft",
            "rest_verfügbar",
            "verkauft",
            "images",
            "plattformstatus",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "rest_verfügbar",
            "anzahl_verkauft",
            "verkauft",
            "created_at",
            "updated_at",
        ]

    def get_pp_bezeichnung(self, obj) -> str | None:
        return obj.pp_option.bezeichnung if obj.pp_option else None

    def get_pp_kosten(self, obj) -> Decimal | None:
        return obj.pp_option.kosten if obj.pp_option else None

    def get_kategorie_name(self, obj) -> str | None:
        return obj.kategorie.name if obj.kategorie else None


class ArtikelInputSerializer(serializers.ModelSerializer):
    """Schmale Eingabe für Create/Update — nur die wählbaren Basisfelder.

    Bilder & Plattformstatus werden über eigene Endpunkte gepflegt.
    """

    class Meta:
        model = Artikel
        fields = [
            "id",
            "titel",
            "beschreibung",
            "kategorie",
            "zustand",
            "preis",
            "pp_option",
            "anzahl_verfügbar",
            "anzahl_verkauft",
            "verkauft",
        ]
        read_only_fields = ["id"]

    def validate(self, attrs):
        if attrs.get("anzahl_verfügbar") is not None and attrs["anzahl_verfügbar"] < 0:
            raise serializers.ValidationError({"anzahl_verfügbar": "muss ≥ 0 sein"})
        return attrs


class PlattformSerializer(serializers.ModelSerializer):
    """Read-Only — Änderungen über den Admin (konfiguration ist vertraulich)."""

    class Meta:
        model = Plattform
        fields = ["id", "name", "adapter_slug", "is_aktiv"]
        read_only_fields = ["id", "name", "adapter_slug", "is_aktiv"]


# Hinweis: ``platform_name``/``symbol_detail`` etc. sind nur für die Lesbarkeit.
class BildInputSerializer(serializers.Serializer):
    """Serieller Input: source=upload+pfad ODER source=symbol+symbol_id.

    Exklusivität wird über den DB-Constraint ``bild_source_exklusiv`` abgesichert.
    """

    source = serializers.ChoiceField(choices=BildSource.choices)  # type: ignore[assignment]  # DRF-Feld als Klassen-Attribut, Django-Form-Feld-Signatur weicht ab
    pfad = serializers.CharField(required=False, allow_blank=True)
    symbol = serializers.PrimaryKeyRelatedField(queryset=BildSymbol.objects.all(), required=False)
    alt_text = serializers.CharField(required=False, allow_blank=True, max_length=255)
    position = serializers.IntegerField(min_value=0, default=0)
    is_primary = serializers.BooleanField(default=False)


# ---------------------------------------------------------------------------
# Jobs-API v1 (docs/API-JOBS.md, Q1-Q8) - deutsche Schnittstellenfelder.
# Die Legacy-Serialisierer oben bleiben unverändert (UI nutzt sie weiter).
# ---------------------------------------------------------------------------


def _kategorie_pfad(artikel: Artikel) -> str | None:
    """Kategorie als Pfad „Küche/Töpfe" (Eltern→Kind, durch "/" getrennt)."""
    teile: list[str] = []
    kat = artikel.kategorie
    while kat is not None:
        teile.insert(0, kat.name)
        kat = kat.parent
    return "/".join(teile) or None


def _bild_url(bild) -> str:
    """Absoluter Medien-URL (relativ zu MEDIA_URL): bilder/<name> o. symbole/<name>."""
    if bild.source == "symbol" and bild.symbol is not None:
        unterordner = symbol_root()
        name = Path(bild.symbol.pfad).name
    else:
        unterordner = image_root()
        name = Path(bild.pfad or "").name
    return urljoin(str(django_settings.MEDIA_URL), f"{unterordner}/{name}")


def _bild_content_type(bild) -> str | None:
    """MIME-Typ aus Dateiendung (Fachbegriff ``content_type``, Q3); unbekannt → None."""
    pfad = (bild.symbol.pfad if bild.symbol else "") if bild.source == "symbol" else (bild.pfad or "")
    typ, _ = mimetypes.guess_type(pfad)
    return typ


def _status_abgeleitet(artikel: Artikel) -> str:
    """Q5: ``verkauft`` bei Hand-Flag ODER rest=0, sonst ``verfuegbar``."""
    if artikel.verkauft or artikel.rest_verfügbar <= 0:
        return "verkauft"
    return "verfuegbar"


class V1BildSerializer(serializers.Serializer):
    """Ein Artikelbild als ``{url, content_type}`` (bytes/w/h verworfen, §2)."""

    url = serializers.SerializerMethodField()
    content_type = serializers.SerializerMethodField()

    def get_url(self, obj) -> str:
        return _bild_url(obj)

    def get_content_type(self, obj) -> str | None:
        return _bild_content_type(obj)


class V1ArtikelSerializer(serializers.ModelSerializer):
    """Artikel aus Sicht des socialmedia-Client (§4, deutsche Felder)."""

    kategorie = serializers.SerializerMethodField()  # Pfad statt FK-id
    preis = serializers.SerializerMethodField()  # {betrag(str), waehrung}
    ort = serializers.SerializerMethodField()  # leer → null (maschinenlesbar)
    bilder = V1BildSerializer(many=True, read_only=True)
    status = serializers.SerializerMethodField()
    erstellt_am = serializers.DateTimeField(source="created_at", read_only=True)
    geaendert_am = serializers.DateTimeField(source="updated_at", read_only=True)

    class Meta:
        model = Artikel
        fields = [
            "sku",
            "titel",
            "beschreibung",
            "kategorie",
            "zustand",
            "preis",
            "bilder",
            "ort",
            "status",
            "erstellt_am",
            "geaendert_am",
        ]
        read_only_fields = fields  # reine Lese-Darstellung

    def get_kategorie(self, obj: Artikel) -> str | None:
        return _kategorie_pfad(obj)

    def get_preis(self, obj: Artikel) -> dict:
        # Decimal als String („12.50") — nie Float (§4).
        return {"betrag": str(obj.preis), "waehrung": "EUR"}

    def get_status(self, obj: Artikel) -> str:
        return _status_abgeleitet(obj)

    @staticmethod
    def get_ort(obj: Artikel) -> str | None:
        return obj.ort or None


class V1JobPostSerializer(serializers.ModelSerializer):
    """Ein gemeldeter Post eines Jobs (§4)."""

    class Meta:
        model = JobPost
        fields = ["plattform", "account_handle", "post_id", "url", "status", "erstellt_am"]
        read_only_fields = fields


class V1JobSerializer(serializers.ModelSerializer):
    """Job-Detail inkl. eingebetteten Artikel + Posts (§4)."""

    job_id = serializers.IntegerField(source="pk", read_only=True)
    artikel = V1ArtikelSerializer(read_only=True)
    posts = V1JobPostSerializer(many=True, read_only=True)
    fehlermeldung = serializers.SerializerMethodField()  # leer → null

    @staticmethod
    def get_fehlermeldung(job: Job) -> str | None:
        return job.fehlermeldung or None

    class Meta:
        model = Job
        fields = [
            "job_id",
            "aufgabe",
            "artikel",
            "status",
            "posts",
            "erstellt_am",
            "angemeldet_am",
            "ablauf_zeit",
            "fehlermeldung",
        ]
        read_only_fields = fields
        extra_kwargs = {
            # Q8: Schlüssel bleibt intern (POST-Body), wird nicht zurückgegeben (§4).
            "idempotenz_schluessel": {"read_only": True},
        }


class V1JobAnstellenSerializer(serializers.Serializer):
    """``POST /api/v1/jobs/`` — Body-Validierung (§3)."""

    aufgabe = serializers.ChoiceField(choices=JobAufgabe.choices)
    artikel_sku = serializers.CharField(max_length=20)
    idempotenz_schluessel = serializers.CharField(
        required=False,
        allow_blank=False,
        max_length=255,
        help_text="Optional; Kollision mit bestehendem Job → 409 (Q8).",
    )

    def validate_artikel_sku(self, wert: str) -> str:
        wert = wert.strip()
        if not wert:
            raise serializers.ValidationError("``artikel_sku`` darf nicht leer sein.")
        return wert


class V1JobErgebnisMeldenSerializer(serializers.Serializer):
    """``PATCH /api/v1/jobs/{id}/`` — Ergebnis melden (§3).

    ``vollzogen`` + ``posts[]`` (optional; Duplikat-Posts → 409 beim Speichern,
    UniqueConstraint ``ein_post_pro_job_plattform_account``).
    ``fehlgeschlagen`` ⇒ ``fehlermeldung`` Pflicht.
    """

    status = serializers.ChoiceField(
        choices=[JobStatus.VOLLZOGEN, JobStatus.FEHLGESCHLAGEN],
    )
    posts = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        allow_empty=True,
        default=list,
    )
    fehlermeldung = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_posts(self, posts: list[dict]) -> list[dict]:
        erlaubte = {"plattform", "account_handle", "post_id", "url", "status"}
        for post in posts:
            if not isinstance(post, dict) or not set(post) <= erlaubte:
                raise serializers.ValidationError(f"Unerwartete posts-Felder: {sorted(set(post) - erlaubte)}")
            fehlend = {"plattform", "account_handle", "post_id", "url"} - set(post)
            if fehlend:
                raise serializers.ValidationError("Jeder post braucht " + ", ".join(sorted(fehlend)) + ".")
            if "status" in post and post["status"] not in dict(JobPostStatus.choices):
                raise serializers.ValidationError("posts[].status muss ok|fehlgeschlagen|entfernt sein.")
            post.setdefault("status", JobPostStatus.OK)  # Default, Q2
        return posts

    def validate(self, attrs: dict) -> dict:
        if attrs.get("status") == JobStatus.FEHLGESCHLAGEN and not (attrs.get("fehlermeldung") or "").strip():
            raise serializers.ValidationError("status=fehlgeschlagen verlangt eine fehlermeldung.")
        return attrs
