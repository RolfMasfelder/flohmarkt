"""Tests für die PPOption-Default-Invariante (A3) und Problem-Details (A6)."""

import pytest
from django.db import transaction
from django.test import override_settings

from project.api.problem_details import problem_details_dict
from project.core.models import PPOption


@pytest.mark.django_db
class TestPPOptionDefaultInvariante:
    def test_zweiter_default_wird_abgelehnt(self):
        PPOption.objects.create(bezeichnung="Selbstabholung", kosten="0.00", is_default=True)
        zweiter = PPOption(bezeichnung="Anderer Default", kosten="1.00", is_default=True)
        with pytest.raises(Exception), transaction.atomic():  # IntegrityError
            zweiter.save()

    def test_mehrere_nicht_defaults_ok(self):
        for i in range(3):
            PPOption.objects.create(bezeichnung=f"Opt{i}", kosten="2.00", is_default=False)
        assert PPOption.objects.count() == 3

    def test_default_aufloesung(self):
        PPOption.objects.create(bezeichnung="Selbstabholung", kosten="0.00", is_default=True)
        from project.core.models import _default_pp_option_pk

        assert _default_pp_option_pk() == PPOption.objects.get().pk


class TestProblemDetailsTypeBasis:
    @override_settings(FLOHMARKT_TYPE_BASE="https://example.org/")
    def test_type_basis_aus_settings(self):
        d = problem_details_dict(http_status=404, fehler_code="nicht_gefunden")
        assert d["type"] == "https://example.org/api/errors/nicht_gefunden.html"

    @override_settings(FLOHMARKT_TYPE_BASE="")
    def test_type_basis_fallback_localhost_ohne_request(self):
        d = problem_details_dict(http_status=404, fehler_code="x")
        assert d["type"] == "http://localhost/api/errors/x.html"
