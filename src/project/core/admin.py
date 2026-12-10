from django.contrib import admin

from project.core.models import (
    Artikel,
    Bild,
    BildSymbol,
    Job,
    JobPost,
    JobStatus,
    Kategorie,
    PlatformStatus,
    Plattform,
    PPOption,
)


@admin.register(Plattform)
class PlattformAdmin(admin.ModelAdmin):
    list_display = ["name", "adapter_slug", "is_aktiv"]
    list_filter = ["is_aktiv"]


@admin.register(PPOption)
class PPOptionAdmin(admin.ModelAdmin):
    list_display = ["bezeichnung", "kosten", "is_default"]
    list_editable = ["is_default"]


@admin.register(Kategorie)
class KategorieAdmin(admin.ModelAdmin):
    list_display = ["name", "parent"]


@admin.register(BildSymbol)
class BildSymbolAdmin(admin.ModelAdmin):
    list_display = ["bezeichnung", "pfad"]


class BildInline(admin.TabularInline):
    model = Bild
    extra = 0
    fields = ["source", "symbol", "pfad", "alt_text", "position", "is_primary"]


class PlatformStatusInline(admin.TabularInline):
    model = PlatformStatus
    extra = 0
    fields = ["platform", "status", "externe_id", "letzte_sync", "letzte_fehlermeldung"]


class JobInline(admin.TabularInline):
    model = Job
    extra = 0
    fields = ["aufgabe", "status", "angemeldet_am", "ablauf_zeit", "fehlermeldung"]
    readonly_fields = ["angemeldet_am", "ablauf_zeit", "erstellt_am", "geaendert_am"]


@admin.register(Artikel)
class ArtikelAdmin(admin.ModelAdmin):
    list_display = ["sku", "titel", "ort", "preis", "zustand", "verkauft", "rest_verfügbar", "created_at"]
    list_filter = ["zustand", "verkauft", "kategorie"]
    search_fields = ["sku", "titel", "beschreibung", "ort"]
    inlines = [BildInline, PlatformStatusInline, JobInline]
    readonly_fields = ["sku"]
    fields = [
        "titel",
        "beschreibung",
        "sku",
        "ort",
        "kategorie",
        "zustand",
        "preis",
        "pp_option",
        "anzahl_verfügbar",
        "anzahl_verkauft",
        "verkauft",
    ]
    date_hierarchy = "created_at"


class JobPostInline(admin.TabularInline):
    model = JobPost
    extra = 0
    fields = ["plattform", "account_handle", "post_id", "url", "status", "erstellt_am"]
    readonly_fields = ["erstellt_am"]


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ["job", "aufgabe", "artikel", "status", "angemeldet_am", "ablauf_zeit", "erstellt_am"]
    list_filter = ["status", "aufgabe"]
    search_fields = ["artikel__sku", "artikel__titel", "idempotenz_schluessel"]
    readonly_fields = ["erstellt_am", "geaendert_am"]
    inlines = [JobPostInline]
    actions = ["zurueckziehen", "in_wartend_zuruecksetzen"]
    date_hierarchy = "erstellt_am"

    def job(self, obj: Job) -> int:
        return obj.pk

    def zurueckziehen(self, request, queryset) -> None:
        queryset.filter(status=JobStatus.ANGEMELDET).update(status=JobStatus.ZURUECKGEZOGEN)
        self.message_user(request, "Angemeldete Jobs wurden zurückgezogen.", level="success")

    zurueckziehen.short_description = "Ausgewählte angemeldeten Jobs zurückziehen"  # type: ignore[attr-defined]  # Django-Action-Muster: Funktions-Attribut nach Definition

    def in_wartend_zuruecksetzen(self, request, queryset) -> None:
        queryset.filter(status__in=[JobStatus.ANGEMELDET, JobStatus.FEHLGESCHLAGEN]).update(
            status=JobStatus.WARTEND, angemeldet_am=None, ablauf_zeit=None
        )
        self.message_user(request, "Jobs wurden zurückgesetzt auf 'wartend'.", level="success")

    in_wartend_zuruecksetzen.short_description = "Ausgewählte Jobs zurücksetzen auf 'wartend'"  # type: ignore[attr-defined]
