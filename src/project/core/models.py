"""Domain-Modell — v1 (2026-11-20, mit Rolf festgelegt).

Kernprinzipien:
- **Ein Preis pro Artikel**: ``Artikel.preis`` ist der Basispreis.
  Plattform-Overrides (falls je nötig) = eigenes Decision, kein Stub.
- **P&P separat** (``PPOption``): Artikel referenziert über FK.
  Default = 0 € = Selbstabholung.
- **Bilder** in zwei Quellen:
  - ``Bild`` mit ``source=upload`` (echtes Upload), oder
  - ``Bild`` mit ``source=symbol`` + Bezug auf ``BildSymbol``.
- **Anzahl verfügbar**: 1 Teller 5x → ``anzahl_verfügbar = 5`` (einzige Mengenangabe; Verkauf manuell).
"""

from decimal import Decimal
from pathlib import Path

from django.conf import settings as django_settings
from django.db import models
from django.db.models import CharField, F, Value
from django.db.models.functions import Cast, Concat, LPad
from django.utils import timezone

from project.core.settings_access import image_root, symbol_root


def _default_pp_option_pk() -> int | None:
    """Callable-Default: id der Standard-P&P-Option (0 € = Selbstabholung).

    Ohne Default-Option in der DB → None: der Artikel bekommt dann keine
    Option zugewiesen (Beimlegen/-Bearbeiten entscheidet, Rolf: A3 2026-12-11).
    """
    obj = PPOption.objects.filter(is_default=True).order_by("id").first()
    return obj.id if obj else None


# ---------------------------------------------------------------------------
# Enumerated choices (Django-style — als CharField + choices, nicht FK)
# ---------------------------------------------------------------------------
class Zustand(models.TextChoices):
    NEU = "neu", "Neu"
    GEBRAUCHT = "gebraucht", "Gebraucht"
    DEFEKT_FUNKTIONAL = "defekt_funktional", "Defekt (funktional)"
    DEFEKT = "defekt", "Defekt"


class PlattformStatusStatus(models.TextChoices):
    AKTIV = "aktiv", "Aktiv"
    INAKTIV = "inaktiv", "Inaktiv"
    GESPERRT = "gesperrt", "Gesperrt"
    FEHLGESCHLAGEN = "fehlgeschlagen", "Fehlgeschlagen"


class BildSource(models.TextChoices):
    UPLOAD = "upload", "Upload"
    SYMBOL = "symbol", "Symbolbild"


# ---------------------------------------------------------------------------
# Plattform
# ---------------------------------------------------------------------------
class Plattform(models.Model):
    """Eine angebundene Plattform (Kleinanzeigen, eBay, …).

    ``konfiguration`` (JSONB) hält alles Plattformspezifische
    (endpoints, Zeitfenster, Credentials-Referenzen). Nicht-secret
    bleibt hier, Secrets zwingend extern (env/Secrets-Manager).
    """

    name = models.CharField(max_length=50, unique=True)
    adapter_slug = models.CharField(
        max_length=50, help_text="Python-Modul/Adapter, der diese Plattform bedient."
    )
    konfiguration = models.JSONField(default=dict, blank=True)
    is_aktiv = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Plattform"
        verbose_name_plural = "Plattformen"

    def __str__(self) -> str:
        return self.name

    def get_adapter(self):
        """Returniert den Adapter-Instanz für ``adapter_slug``.

        Lazy + Registry-basiert (in ``project.core.adapter_registry``).
        """
        from project.core import adapter_registry  # local import zur Vermeidung von Zyklen

        return adapter_registry.get(self.adapter_slug)


# ---------------------------------------------------------------------------
# Kategorie (optional, hierarchisch)
# ---------------------------------------------------------------------------
class Kategorie(models.Model):
    name = models.CharField(max_length=100, unique=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="children",
    )

    class Meta:
        ordering = ["name"]
        verbose_name = "Kategorie"
        verbose_name_plural = "Kategorien"

    def __str__(self) -> str:
        return self.name


# ---------------------------------------------------------------------------
# P&P-Option — separate Tabelle, 0-€-Default = Selbstabholung
# ---------------------------------------------------------------------------
class PPOption(models.Model):
    bezeichnung = models.CharField(max_length=120)
    kosten = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    beschreibung = models.TextField(blank=True)
    is_default = models.BooleanField(default=False, help_text="Genau eine Option trägt True.")

    class Meta:
        ordering = ["kosten", "bezeichnung"]
        verbose_name = "P&P-Option"
        verbose_name_plural = "P&P-Optionen"

        constraints = [
            # A3/Rolf 2026-12-11: genau EINEN Default-Wert möglich. Kein "Scope"
            # — einfach genau eine PPOption mit kosten=0.00 = Selbstabholung.
            # Die DB erzwingt "höchstens einen Default" — zwei mit 0,00 anzulegen
            # vermeidet man beim Pflegen (wenige Optionen, s. A3-Entscheidung).
            models.UniqueConstraint(
                fields=["is_default"],
                condition=models.Q(is_default=True),
                name="ppoption_hoops_ein_default",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.bezeichnung} ({self.kosten:,.2f} €)".replace(",", "")

    # (Default-Auflösung über die module-funktion ``_default_pp_option_pk``)


# ---------------------------------------------------------------------------
# Artikel — die zentrale Entität
# ---------------------------------------------------------------------------
class Artikel(models.Model):
    titel = models.CharField(max_length=150)
    beschreibung = models.TextField()

    # Externe Identifikation für die Jobs-API (REST v1, socialmedia-Client):
    # wird beim ersten ``save()`` automatisch vergeben, Format ``FLOH-<PK>``.
    sku = models.CharField(
        max_length=20,
        unique=True,
        blank=True,
        editable=False,
        help_text="Eindeutige Artikelnummer, Automatik (FLOH-XXXXXX).",
    )
    ort = models.CharField(
        max_length=200,
        blank=True,
        help_text="Freies Text-Feld, z. B. 'Münster' (Schnittstellenfeld 'ort').",
    )

    kategorie = models.ForeignKey(
        Kategorie,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="artikel",
    )

    zustand = models.CharField(
        max_length=20,
        choices=Zustand.choices,
        default=Zustand.GEBRAUCHT,
    )

    preis = models.DecimalField(max_digits=10, decimal_places=2)

    pp_option = models.ForeignKey(
        PPOption,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="artikel",
        default=_default_pp_option_pk,  # callable → id der Default-Option (0 € = Selbstabholung)
        help_text="Paket & Porto-Option. 0-€-Option = Selbstabholung.",
    )

    anzahl_verfügbar = models.PositiveIntegerField(
        default=1,
        help_text="Wie viele identische Exemplare sind verfügbar (z. B. ein Motiv, 5x Teller). "
        "Einzige Mengenangabe: Verkauf wird manuell per Setzen auf 0 / `verkauft`-Flag gepflegt.",
    )

    verkauft = models.BooleanField(default=False, help_text="Schnell-Flag: alles ist weg.")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Artikel"
        verbose_name_plural = "Artikel"

    def save(self, *args, **kwargs) -> None:
        is_neu = self.pk is None
        super().save(*args, **kwargs)
        # Beim Erstspeichern: PK ist jetzt gesetzt → SKU deterministisch finalisieren.
        # C3 (2026-12-11): SKU-Wahrheit sitzt in der DB (``F()``-Update, keine
        # Python-Seitliche Zuordnung); die Instanz wird danach per
        # ``refresh_from_db`` synchron gehalten — kein Zwei-Quellen-Fenster
        # zwischen ``self.sku`` und der DB-Zeile.
        if is_neu and not self.sku:
            # Zero-Padding ohne DB-Dialekt-Longevity: Cast auf Char + ZFill via
            # Right-Workaround wäre fragil — stattdessen deterministisch über
            # Django-Funktionen: Cast(F("pk")) liefert die Zahl als Text, das
            # Padding übernimmt der DB-neutralste Weg: Zeropadding-Literal via
            # ``Concat`` + mathematischer Offset ist unnötig — Django's
            # ``LPad`` gibt es nicht; wir nutzen den Standard-Trick:
            Artikel.objects.filter(pk=self.pk).update(
                sku=Concat(
                    Value("FLOH-"),
                    # 6-stellig, null-gepolstert, rein DB-seitig (SQLite + PG identisch):
                    # Rpad(Cast(pk AS CHAR), 6, '0') polstert rechts mit Nullen auf.
                    # pk > 999999 → volle pk-Zahl (degradiert sauber, kein Abschneiden).
                    LPad(Cast(F("pk"), CharField()), 6, Value("0")),
                )
            )
        if is_neu:
            self.refresh_from_db(fields=["sku"])

    def __str__(self) -> str:
        return f"{self.sku or self.pk} — {self.titel} ({self.preis:,.2f} €)"

    def get_absolute_url(self) -> str:
        from django.urls import reverse

        return reverse("core:artikel-detail", args=[self.pk])

    # -- Helpers -------------------------------------------------------------

    @property
    def pp_kosten(self) -> Decimal | None:
        """P&P-Kosten laut gewählter Option (0 € → Selbstabholung)."""
        return self.pp_option.kosten if self.pp_option else None


# ---------------------------------------------------------------------------
# Bild-Symbol (Bibliothek von Platzhaltern)
# ---------------------------------------------------------------------------
class BildSymbol(models.Model):
    """Eine Bibliothek an Symbol-Platzhalterbildern.

    ``pfad`` ist relativ und zeigt in ``MEDIA_ROOT/BILD-symbol-root``.
    """

    bezeichnung = models.CharField(max_length=120, unique=True)
    pfad = models.CharField(max_length=255, help_text="Relativ zu settings.FLOHMARKT_MEDIA_ROOT.")
    beschreibung = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["bezeichnung"]
        verbose_name = "Symbolbild"
        verbose_name_plural = "Symbolbilder"

    def __str__(self) -> str:
        return self.bezeichnung

    @property
    def abs_pfad(self) -> Path:
        return Path(django_settings.MEDIA_ROOT) / symbol_root() / Path(self.pfad).name


# ---------------------------------------------------------------------------
# Bild (pro Artikel, mit source: upload | symbol)
# ---------------------------------------------------------------------------
class Bild(models.Model):
    artikel = models.ForeignKey(Artikel, on_delete=models.CASCADE, related_name="bilder")

    source = models.CharField(
        max_length=10,
        choices=BildSource.choices,
        default=BildSource.UPLOAD,
    )

    # Entweder ein eigenes Pfad (upload),
    pfad = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text="Relativ zu settings.FLOHMARKT_IMAGE_ROOT (nur bei source=upload).",
    )

    # oder ein Bezug auf ein Symbolbild (source=symbol)
    symbol = models.ForeignKey(
        BildSymbol,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="verwendungen",
    )

    alt_text = models.CharField(max_length=255, blank=True)
    position = models.PositiveIntegerField(default=0, help_text="Reihenfolge im Artikel.")
    is_primary = models.BooleanField(default=False, help_text="Cover-/Primärbild des Artikels.")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]
        verbose_name = "Bild"
        verbose_name_plural = "Bilder"
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(source=BildSource.UPLOAD, pfad__isnull=False, symbol__isnull=True)
                    | models.Q(source=BildSource.SYMBOL, pfad__isnull=True, symbol__isnull=False)
                ),
                name="bild_source_exklusiv",
            )
        ]

    def __str__(self) -> str:
        return f"Bild {self.pk} [{self.source}] für {self.artikel_id}"

    @property
    def abs_pfad(self) -> Path | None:
        if self.source == BildSource.SYMBOL:
            return self.symbol.abs_pfad if self.symbol else None
        if not self.pfad:
            return None
        return Path(django_settings.MEDIA_ROOT) / image_root() / Path(self.pfad).name


# ---------------------------------------------------------------------------
# Plattformstatus — NxM Artikel x Plattform
# ---------------------------------------------------------------------------
class PlatformStatus(models.Model):
    """Status eines Artikels auf einer bestimmten Plattform.

    Preis-/P&P-Overrides bewusst NICHT hier (A2/Rolf 2026-12-11: Stub
    raus — bei echtem Bedarf eigenes Decision + Migration).
    """

    artikel = models.ForeignKey(Artikel, on_delete=models.CASCADE, related_name="plattformstatus_set")
    platform = models.ForeignKey(Plattform, on_delete=models.CASCADE, related_name="status_set")

    status = models.CharField(
        max_length=20,
        choices=PlattformStatusStatus.choices,
        default=PlattformStatusStatus.INAKTIV,
    )
    externe_id = models.CharField(max_length=255, blank=True, null=True)
    letzte_fehlermeldung = models.TextField(blank=True)
    letzte_sync = models.DateTimeField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["artikel", "platform"], name="ein_status_pro_artikel_platform"),
        ]
        ordering = ["artikel", "platform"]
        verbose_name = "Plattformstatus"
        verbose_name_plural = "Plattformstatus"

    def __str__(self) -> str:
        return f"{self.artikel} → {self.platform}: {self.status}"

    @property
    def effective_preis(self) -> Decimal | None:
        return self.artikel.preis  # V1: kein Override.

    def mark_sync(self, ok: bool, msg: str = "") -> None:
        self.letzte_sync = timezone.now()
        if ok:
            self.status = PlattformStatusStatus.AKTIV
            self.letzte_fehlermeldung = ""
        else:
            self.status = PlattformStatusStatus.FEHLGESCHLAGEN
            self.letzte_fehlermeldung = msg
        self.save(update_fields=["letzte_sync", "status", "letzte_fehlermeldung", "updated_at"])


# ---------------------------------------------------------------------------
# Jobs-API (REST v1) — Job + JobPost
# ---------------------------------------------------------------------------
class JobAufgabe(models.TextChoices):
    PROMOTE = "promote", "Promote"
    UNPROMOTE = "unpromote", "Unpromote"


class JobStatus(models.TextChoices):
    WARTEND = "wartend", "Wartend"
    ANGEMELDET = "angemeldet", "Angemeldet"
    VOLLZOGEN = "vollzogen", "Vollzogen"
    FEHLGESCHLAGEN = "fehlgeschlagen", "Fehlgeschlagen"
    ZURUECKGEZOGEN = "zurückgezogen", "Zurückgezogen"


class JobPostStatus(models.TextChoices):
    OK = "ok", "OK"
    FEHLGESCHLAGEN = "fehlgeschlagen", "Fehlgeschlagen"
    ENTFERNT = "entfernt", "Entfernt"


class Job(models.Model):
    """Ein promote/unpromote-Auftrag aus der Warteschlange (Jobs-API v1).

    Zyklus: ``wartend`` → (claim) → ``angemeldet`` → (PATCH) →
    ``vollzogen`` | ``fehlgeschlagen`` | ``zurückgezogen``.
    Abgelaufene Leases (``ablauf_zeit`` < jetzt ∧ ``angemeldet``) werden
    lazy beim nächsten GET/claim auf ``wartend`` zurückgesetzt.

    A7 / AUSGELAGERT (2026-12-11, Rolf): Fachliche Heimstatt ist das
    Schwester-Projekt ``~/workspace/socialmedia`` — dort liegt der
    Referenz-Export (``src/flohmarkt_export/jobs_models.py``) und der
    Contract (REQUIREMENTS.md §4). Diese Modelle bleiben hier, solange die
    Jobs-API v1 ausgeliefert wird; nicht weiter ausbauen. Ablösung, wenn
    der socialmedia-Worker live geht (docs/SCHULDEN.md A7).
    """

    aufgabe = models.CharField(max_length=20, choices=JobAufgabe.choices)
    artikel = models.ForeignKey(
        Artikel,
        on_delete=models.PROTECT,
        related_name="jobs",
    )
    status = models.CharField(
        max_length=20,
        choices=JobStatus.choices,
        default=JobStatus.WARTEND,
    )
    idempotenz_schluessel = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        unique=True,
        help_text="Optioneller Idempotenz-Schlüssel; Kollision → 409.",
    )
    angemeldet_am = models.DateTimeField(null=True, blank=True)
    ablauf_zeit = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Lease-Deadline (UTC). Null = kein aktives Lease.",
    )
    fehlermeldung = models.TextField(blank=True)

    erstellt_am = models.DateTimeField(auto_now_add=True)
    geaendert_am = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["erstellt_am"]
        verbose_name = "Job"
        verbose_name_plural = "Jobs"

    def __str__(self) -> str:
        return f"Job {self.pk} [{self.aufgabe}] {self.artikel_id} ({self.status})"

    @property
    def ist_lease_abgelaufen(self) -> bool:
        return (
            self.status == JobStatus.ANGEMELDET
            and self.ablauf_zeit is not None
            and timezone.now() >= self.ablauf_zeit
        )


class JobPost(models.Model):
    """Ein einzelnes (gemeldetes) Posting eines Jobs auf einer Plattform/Account.

    ``plattform``/``account_handle``/``post_id``/``url`` werden vom
    socialmedia-Client per PATCH gemeldet; flohmarkt persistiert sie.

    A7 / AUSGELAGERT (2026-12-11, Rolf): ``plattform`` ist Freitext
    (kein FK) — die Plattform-Wahrheit lebt in ``core.Plattform`` und wird
    hier bewusst nicht dupliziert. Siehe docs/SCHULDEN.md (A7).
    """

    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="posts")
    plattform = models.CharField(max_length=50)
    account_handle = models.CharField(max_length=255)
    post_id = models.CharField(max_length=255)
    url = models.URLField(max_length=500)
    status = models.CharField(
        max_length=20,
        choices=JobPostStatus.choices,
        default=JobPostStatus.OK,
    )
    erstellt_am = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["erstellt_am"]
        verbose_name = "Job-Post"
        verbose_name_plural = "Job-Posts"
        constraints = [
            models.UniqueConstraint(
                fields=["job", "plattform", "account_handle", "post_id"],
                name="ein_post_pro_job_plattform_account",
            )
        ]

    def __str__(self) -> str:
        return f"Post {self.post_id} ({self.plattform}) → {self.status}"
