from django.urls import include, path
from rest_framework.routers import DefaultRouter

from project.api import views

router = DefaultRouter()
router.register("artikel", views.ArtikelViewSet, basename="artikel")
router.register("pp-options", views.PPOptionViewSet, basename="ppoption")
router.register("plattformen", views.PlattformViewSet, basename="plattform")

urlpatterns = [
    path("healthz/", views.HealthzView.as_view(), name="healthz"),
    # v1 (Shared-Secret-Bearer-Token, §API-JOBS.md) — Jobs-API für den socialmedia-Client.
    # GET+POST auf derselben URL (DRF-Dispatch entscheidet pro HTTP-Methode);
    # analog GET+PATCH-Detail.
    path("v1/jobs/", views.JobListAnstellenView.as_view(), name="v1_job_list_anstellen"),  # GET, POST
    path("v1/jobs/<int:job_id>/", views.JobDetailView.as_view(), name="v1_job_detail"),  # GET, PATCH
    path("v1/jobs/<int:job_id>/claim/", views.JobClaimView.as_view(), name="v1_job_claim"),  # POST
    # Artikel-Katalog (socialmedia-Fallback/Dry-Run), Bearer-Token Pflicht (§3).
    path("v1/artikel/", views.V1ArtikelListeView.as_view(), name="v1_artikel_liste"),  # GET
    path("v1/artikel/<str:sku>/", views.V1ArtikelDetailView.as_view(), name="v1_artikel_detail"),  # GET
    path("", include(router.urls)),
]
