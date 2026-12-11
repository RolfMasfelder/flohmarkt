"""API-Views: legacy (DRF-ViewSets) + v1 (Shared-Secret-Bearer-Token, §API-JOBS.md).

- Legacy: ``ArtikelViewSet``, ``PPOptionViewSet``, ``PlattformViewSet``,
  ``HealthzView`` — Session/Basic-Auth, ``IsAuthenticated`` (unverändert, T0-T3).
- v1 (T3-Stützpunkt, T5-funktional): reine Bearer-Token-Pfade
  (``ApiTokenAuthentication`` + ``HatApiToken``), RFC 9457 problem+json,
  keine Session-Kette (vermeidet den DRF-401→403-Umschalter).
"""

import datetime

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.http import JsonResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import exceptions, serializers, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from project.api.auth import ApiTokenAuthentication, HatApiToken
from project.api.serializers import (
    ArtikelInputSerializer,
    ArtikelSerializer,
    PlattformSerializer,
    PPOptionSerializer,
    V1ArtikelSerializer,
    V1JobAnstellenSerializer,
    V1JobErgebnisMeldenSerializer,
    V1JobSerializer,
)
from project.core.models import (
    Artikel,
    Job,
    JobPost,
    JobPostStatus,
    JobStatus,
    Plattform,
    PPOption,
)

# Lease-Dauer für angelegte Jobs — 10 Minuten (§3, claim-Endpunkt).
LEASE_MINUTEN = 10

# Antwort-Envelopes für die v1-Listen (``{count, results[]}``, API-JOBS §3/§4) —
# über ``inline_serializer()`` als Schema-Konstrukte (keine eigenen Serialisierer,
# weil keine DB-Entität dahintersteckt). T7 (2026-12-07).
_V1_ARTIKEL_LISTE_RESPONSE = inline_serializer(
    "V1ArtikelListe",
    {
        "count": serializers.IntegerField(),
        "results": V1ArtikelSerializer(many=True, read_only=True),
    },
)
_V1_JOB_LISTE_RESPONSE = inline_serializer(
    "V1JobListe",
    {
        "count": serializers.IntegerField(),
        "results": V1JobSerializer(many=True, read_only=True),
    },
)
_HEALTHZ_RESPONSE = inline_serializer("Healthz", {"status": serializers.CharField()})


# ---------------------------------------------------------------------------
# Legacy-ViewSets (Session/Basic + IsAuthenticated)
# ---------------------------------------------------------------------------
class ArtikelViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]
    queryset = Artikel.objects.select_related("pp_option", "kategorie").prefetch_related(
        "bilder", "plattformstatus_set"
    )
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.action in {"create", "update", "partial_update"}:
            return ArtikelInputSerializer
        return ArtikelSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        # Filter: ``?verkauft=true|false`` — nur wenn der Parameter gesetzt ist
        raw = self.request.query_params.get("verkauft")
        if raw is not None:
            value = str(raw).strip().lower() == "true"
            qs = qs.filter(verkauft=value)
        return qs


class PPOptionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = PPOption.objects.all()
    serializer_class = PPOptionSerializer
    permission_classes = [IsAuthenticated]


class PlattformViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Plattform.objects.filter(is_aktiv=True)
    serializer_class = PlattformSerializer
    permission_classes = [IsAuthenticated]


class HealthzView(APIView):
    """Liveness-Check für Container-Probes (Docker HEALTHCHECK, k8s) — ohne DB-Zugriff."""

    authentication_classes = []
    permission_classes = []
    serializer_class = None  # explizit: keine Serialisierung → kein Schema-Error

    @extend_schema(
        responses=_HEALTHZ_RESPONSE, summary="Liveness-Check (ohne Auth, ohne DB).", operation_id="healthz"
    )
    def get(self, request, *args, **kwargs):
        return JsonResponse({"status": "ok"})


# ---------------------------------------------------------------------------
# v1 (Shared-Secret-Bearer-Token, §API-JOBS.md / Q1-Q8)
# ---------------------------------------------------------------------------


class Conflict(exceptions.APIException):
    """``409 Conflict`` — Anfrage kollidiert mit dem aktuellen Zustand
    (doppelte Idempotenz-Schlüssel, fremdes/abgelaufenes Lease,
    duplizierte Posts). DRF kennt das nicht nativ (3.18)."""

    status_code = 409
    default_detail = "Konflikt mit dem aktuellen Zustand."
    default_code = "conflict"


class UnprocessableEntity(exceptions.APIException):
    """``422 Unprocessable Entity`` — Body syntaktisch korrekt, aber inhaltlich
    nicht verarbeitbar (hier: unbekannte Artikel-SKU, §3)."""

    status_code = 422
    default_detail = "Anfrage nicht verarbeitbar."
    default_code = "unprocessable_entity"
    fehler_code: str = "anfrage_nicht_verarbeitbar"


class JobBaseView(APIView):
    """Basis für alle v1-Jobs-Endpoints: Bearer-Token-Auth, gemeinsame
    Query-Options, Lazy-Lease-Timeout-Sauberung, RFC 9457-Fehler."""

    authentication_classes = [ApiTokenAuthentication]
    permission_classes = [HatApiToken]

    def _jobs_queryset(self):
        return Job.objects.select_related("artikel").prefetch_related("posts").order_by("erstellt_am", "pk")

    def _get_job(self, job_id: int) -> Job:
        """Holt den Job (``select_related``/``prefetch``), räumt abgelaufene
        Leases (``angemeldet`` ∧ ``ablauf_zeit`` < jetzt) lazy auf ``wartend``
        zurück und lädt frische Felder."""
        job = Job.objects.select_related("artikel").prefetch_related("posts").filter(pk=job_id).first()
        if job is None:
            raise exceptions.NotFound("Job nicht gefunden.")
        if job.status == JobStatus.ANGEMELDET and job.ist_lease_abgelaufen:
            self._lease_auf_wartend_resetten(job.pk)
            job.refresh_from_db()
        return job

    def _lease_auf_wartend_resetten(self, job_pk: int) -> None:
        """Abgelaufene Lease auf ``wartend`` zurücksetzen (Lazy-Sauberung).
        Optimistisch per ``status=ANGEMELDET``-Guard, so dass ein
        paralleles Ergebnis-Melden nicht zurückgesetzt wird."""
        Job.objects.filter(pk=job_pk, status=JobStatus.ANGEMELDET).update(
            status=JobStatus.WARTEND,
            angemeldet_am=None,
            ablauf_zeit=None,
        )

    def _zeigebar(self, job: Job, now) -> bool:
        """Zeigbar in der Liste: alle Status außer ``angemeldet`` mit
        **abgelaufenem** Lease (die laufen beim Lesen zurück auf ``wartend``)."""
        if job.status != JobStatus.ANGEMELDET:
            return True
        return job.ablauf_zeit is None or job.ablauf_zeit >= now

    def _liste_saeubern(self, qs):
        """Lazy-Sauberung vor der Ausgabe: abgelaufene Leases zurück auf
        ``wartend``; solche Jobs fallen aus der Liste (bzw. werden nur
        noch als ``wartend`` gezählt)."""
        now = timezone.now()
        expired_ids = [
            j.pk
            for j in qs
            if j.status == JobStatus.ANGEMELDET and j.ablauf_zeit is not None and j.ablauf_zeit < now
        ]
        for pk in expired_ids:
            self._lease_auf_wartend_resetten(pk)
        return qs


class JobListAnstellenView(JobBaseView):
    """``GET /api/v1/jobs/`` (Warteschlange) **und**
    ``POST /api/v1/jobs/`` (Job anstellen) in einer View — dieselbe URL,
    zwei HTTP-Methoden.

    - GET: alle Jobs, optional ``?status=…``-Filter; abgelaufene Leases
      werden lazy auf ``wartend`` zurückgesetzt, **bevor** der Filter
      angewendet wird (sonst zählt ein expired-Lease-Job doppelt).
    - POST: ``status=wartend``, optional ``idempotenz_schluessel``
      (Kollision → 409, Q8); unbekannte SKU → 422.

    T5.1 + T5.2 — fertig (2026-12-02).
    """

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="status",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
                description="Optionaler Statusfilter (z. B. wartend, angemeldet).",
                required=False,
            ),
        ],
        responses=_V1_JOB_LISTE_RESPONSE,
        summary="Jobs auflisten (Warteschlange).",
        operation_id="jobs_listen",
    )
    def get(self, request, *args, **kwargs):
        status_raw = (request.query_params.get("status") or "").strip()
        erlaubte = [s for s, _ in JobStatus.choices]
        if status_raw and status_raw not in erlaubte:
            raise exceptions.ValidationError(f"``status`` muss einer von: {', '.join(erlaubte)} sein.")
        qs = self._liste_saeubern(self._jobs_queryset())
        if status_raw:
            qs = qs.filter(status=status_raw)
        return Response({"count": len(qs), "results": [V1JobSerializer(j).data for j in qs]})

    @extend_schema(
        request=V1JobAnstellenSerializer,
        responses=_V1_JOB_LISTE_RESPONSE,
        summary="Job anstellen (Warteschlange).",
        operation_id="job_anstellen",
    )
    def post(self, request, *args, **kwargs):
        ser = V1JobAnstellenSerializer(data=request.data)
        if not ser.is_valid():
            raise exceptions.ValidationError(ser.errors)
        data = ser.validated_data
        artikel = Artikel.objects.filter(sku=data["artikel_sku"]).first()
        if artikel is None:
            raise UnprocessableEntity(detail="Unbekannte Artikel-SKU.")
        schluessel = data.get("idempotenz_schluessel")
        # Idempotenz greift NUR wenn ein Schlüssel mitgegeben wurde:
        # ``get_or_create(idempotenz_schluessel=None)`` würde jede bestehende
        # NULL-Zeile matchen (NULL ≠ NULL im Unique-Index, aber der Queryfilter
        # trifft NULL-Zeilen trotzdem) — schlüssellose POSTe müssen daher
        # immer einen neuen Job anlegen, sonst kollidiert der Default-Pfad.
        with transaction.atomic():
            if schluessel:
                job, created = Job.objects.get_or_create(
                    idempotenz_schluessel=schluessel,
                    defaults={
                        "aufgabe": data["aufgabe"],
                        "artikel": artikel,
                        "status": JobStatus.WARTEND,
                    },
                )
                if not created:
                    raise Conflict("Diese Idempotenz-Schlüssel ist bereits vergeben.")
            else:
                job = Job.objects.create(
                    aufgabe=data["aufgabe"], artikel=artikel, status=JobStatus.WARTEND
                )
        return Response(
            {"count": 1, "results": [V1JobSerializer(job).data]},
            status=201,
        )


class JobDetailView(JobBaseView):
    """``GET /api/v1/jobs/{job_id}/`` (Job-Detail) **und**
    ``PATCH /api/v1/jobs/{job_id}/`` (Ergebnis melden) in einer View —
    dieselbe URL, zwei HTTP-Methoden.

    - GET: 404 bei unbekannter id; abgelaufene Leases werden lazy auf
      ``wartend`` zurückgesetzt.
    - PATCH: ``status=vollzogen`` + optional ``posts[]``;
      ``status=fehlgeschlagen`` verlangt ``fehlermeldung``; nur aus
      ``angemeldet`` (sonst 409); abgelaufene Lease ⇒ 409, denn der
      Claim gilt als verloren.

    T5.4 + T5.5 — fertig (2026-12-02).
    """

    @extend_schema(
        responses=V1JobSerializer,
        summary="Job-Detail abrufen.",
        operation_id="job_detail",
    )
    def get(self, request, job_id: int, *args, **kwargs):
        job = self._get_job(job_id)
        return Response(V1JobSerializer(job).data)

    @extend_schema(
        request=V1JobErgebnisMeldenSerializer,
        responses=V1JobSerializer,
        summary="Ergebnis für einen angemeldeten Job melden.",
        operation_id="job_ergebnis_melden",
    )
    def patch(self, request, job_id: int, *args, **kwargs):
        ser = V1JobErgebnisMeldenSerializer(data=request.data)
        if not ser.is_valid():
            raise exceptions.ValidationError(ser.errors)
        data = ser.validated_data
        # Abgelaufener Lease: Claim ist verloren → Ergebnis melden nicht mehr
        # erlaubt (409). Der Reset auf ``wartend`` muss **vor** der Transaktion
        # geschehen: wäre er im atomic-Block, würde die 409-Ausnahme die
        # Transaktion (und damit den Reset) zurückrollen.
        job_vorher = Job.objects.filter(pk=job_id).first()
        if (
            job_vorher is not None
            and job_vorher.status == JobStatus.ANGEMELDET
            and job_vorher.ist_lease_abgelaufen
        ):
            self._lease_auf_wartend_resetten(job_vorher.pk)
            raise Conflict("Lease abgelaufen — Job ist nicht mehr angemeldet.")
        try:
            with transaction.atomic():
                job = Job.objects.select_for_update().filter(pk=job_id).first()
                if job is None:
                    raise exceptions.NotFound("Job nicht gefunden.")
                if job.status != JobStatus.ANGEMELDET:
                    raise Conflict("Job wurde bereits ausgeführt oder ist nicht mehr angemeldet.")
                job.status = data["status"]
                meldet_fehler = (data.get("fehlermeldung") or "").strip()
                if meldet_fehler:
                    job.fehlermeldung = meldet_fehler
                job.save(update_fields=["status", "fehlermeldung", "geaendert_am"])
                posts = data.get("posts") or []
                if posts:
                    JobPost.objects.bulk_create(
                        [
                            JobPost(
                                job=job,
                                plattform=p["plattform"],
                                account_handle=p["account_handle"],
                                post_id=p["post_id"],
                                url=p["url"],
                                status=p.get("status", JobPostStatus.OK),
                            )
                            for p in posts
                        ]
                    )
        except exceptions.APIException:
            raise
        except IntegrityError:
            # UniqueConstraint ``ein_post_pro_job_plattform_account`` verletzt.
            raise Conflict("Duplizierte Post-Einträge.") from None
        job = self._get_job(job.pk)
        return Response(V1JobSerializer(job).data)


class JobClaimView(JobBaseView):
    """``POST /api/v1/jobs/{job_id}/claim/`` — atomares Claimen: setzt
    ``angemeldet`` + ``angemeldet_am`` + ``ablauf_zeit (=jetzt + 10 min)``;
    404 / 409 (nicht claimbar). T5.3 — fertig (2026-12-02)."""

    @extend_schema(
        request=None,
        responses=V1JobSerializer,
        summary="Job claimen (angemeldet + 10-min-Lease).",
        operation_id="job_claim",
    )
    def post(self, request, job_id: int, *args, **kwargs):
        try:
            with transaction.atomic():
                job = Job.objects.select_for_update().filter(pk=job_id).first()
                if job is None:
                    raise exceptions.NotFound("Job nicht gefunden.")
                if job.status == JobStatus.ANGEMELDET and job.ist_lease_abgelaufen:
                    # Lazy-Sauberung: abgelaufenes Lease → zurück zu ``wartend``,
                    # dann kann der Job in derselben Anfrage neu angemeldet werden.
                    self._lease_auf_wartend_resetten(job.pk)
                    job.refresh_from_db()
                if job.status != JobStatus.WARTEND:
                    # Bereits gemeldet / abgeschlossen / zurückgezogen → 409.
                    raise Conflict("Job ist bereits gemeldet oder nicht mehr verfügbar (status ≠ wartend).")
                # Artikel muss noch claimbar sein: nicht verkauft ∧ rest > 0.
                if not _artikel_claimbar(job.artikel):
                    raise Conflict("Artikel nicht mehr verfügbar (verkauft oder Bestand null).")
                job.status = JobStatus.ANGEMELDET
                job.angemeldet_am = timezone.now()
                job.ablauf_zeit = timezone.now() + datetime.timedelta(minutes=LEASE_MINUTEN)
                job.save(update_fields=["status", "angemeldet_am", "ablauf_zeit", "geaendert_am"])
        except exceptions.APIException:
            raise
        except IntegrityError:
            raise Conflict("Artikel/Job nicht mehr verfügbar (gleiche Zeit Änderung).") from None
        # Frischer Ladezyklus (inkl. Posts; für den Claim nicht zwingend nötig,
        # aber nützlich als konsistenten Ausgangspunkt).
        job = self._get_job(job.pk)
        return Response(V1JobSerializer(job).data)


# v1-Artikel-Status (Q5): abgeleitet, kein DB-Feld.
_ARTIKEL_STATUSES = ("verfuegbar", "verkauft")


def _artikelfilter(status: str, qs) -> list[Artikel]:
    """Q5-Regel als QuerySet-Filter:
    ``verkauft`` = verkauft-Flag ODER rest=0; ``verfuegbar`` = Negation."""
    # rest = anzahl_verfügbar - anzahl_verkauft; Field-to-Field-Lookup (Property
    # ist nicht ansprechbar, F()-Kombinationen nicht vergleichbar — aber F()
    # als Lookup-Ziel ist unterstützt).
    if status == "verkauft":
        return qs.filter(Q(verkauft=True) | Q(anzahl_verfügbar__lte=F("anzahl_verkauft")))
    return qs.filter(verkauft=False, anzahl_verfügbar__gt=F("anzahl_verkauft"))


class V1ArtikelListeView(JobBaseView):
    """``GET /api/v1/artikel/`` — Katalog als Fallback/Dry-Run (API-JOBS §3).

    - ``?status=verfuegbar|verkauft``: Filter über das abgeleitete Statusfeld
      (Q5: verkauft-Flag ODER rest=0 → ``verkauft``); ungültiger Wert → 400.
    - ``?limit=N``: max. Ergebnisse (positive Ganzzahl; ungültig → 400).
    - Ausgabe: ``{count, results[]}`` mit ``V1ArtikelSerializer`` (wie beim
      Job-Detail), Bearer-Token Pflicht, RFC 9457-Fehler.

    T5.6 — fertig (2026-12-07).
    """

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="status",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
                description="Statusfilter: ``verfuegbar`` oder ``verkauft`` (Q5).",
                required=False,
            ),
            OpenApiParameter(
                name="limit",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.INT,
                description="Maximale Anzahl der zurückgegebenen Einträge.",
                required=False,
            ),
        ],
        responses=_V1_ARTIKEL_LISTE_RESPONSE,
        summary="Artikel-Katalog auflisten (optional gefiltert, limitiert).",
        operation_id="artikel_listen",
    )
    def get(self, request, *args, **kwargs):
        qs = (
            Artikel.objects.select_related("kategorie", "pp_option")
            .prefetch_related("bilder")
            .order_by("created_at", "pk")
        )
        status_raw = (request.query_params.get("status") or "").strip()
        if status_raw:
            if status_raw not in _ARTIKEL_STATUSES:
                raise exceptions.ValidationError(
                    f"``status`` muss einer von: {', '.join(_ARTIKEL_STATUSES)} sein."
                )
            qs = _artikelfilter(status_raw, qs)
        limit_raw = (request.query_params.get("limit") or "").strip()
        count = len(qs)  # Trefferzahl VOR dem Limit (§3: count ist nicht limit-abhängig)
        if limit_raw:
            try:
                limit = int(limit_raw)
            except ValueError:
                raise exceptions.ValidationError("``limit`` muss eine positive Ganzzahl sein.") from None
            if limit <= 0:
                raise exceptions.ValidationError("``limit`` muss eine positive Ganzzahl sein.")
            qs = qs[:limit]
        return Response({"count": count, "results": [V1ArtikelSerializer(a).data for a in qs]})


class V1ArtikelDetailView(JobBaseView):
    """``GET /api/v1/artikel/{sku}/`` — Einzelartikel nach SKU (API-JOBS §3).

    Unbekannte SKU → 404; Bearer-Token Pflicht. T5.6 — fertig (2026-12-07)."""

    @extend_schema(
        responses=V1ArtikelSerializer,
        summary="Einzelartikel nach SKU abrufen.",
        operation_id="artikel_detail",
    )
    def get(self, request, sku: str, *args, **kwargs):
        artikel = (
            Artikel.objects.select_related("kategorie", "pp_option")
            .prefetch_related("bilder")
            .filter(sku=sku)
            .first()
        )
        if artikel is None:
            raise exceptions.NotFound("Artikel nicht gefunden.")
        return Response(V1ArtikelSerializer(artikel).data)


def _artikel_claimbar(artikel: Artikel) -> bool:
    return not artikel.verkauft and artikel.rest_verfügbar > 0
