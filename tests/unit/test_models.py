"""Model-Tests: Artikel-Verhalten, Default-P&P, Symbolbilder, Plattformstatus."""

from decimal import Decimal

import pytest
from django.db import IntegrityError

from project.core.models import Artikel, Bild, BildSource, BildSymbol, PlatformStatus

pytestmark = pytest.mark.django_db


def test_artikel_hat_default_pp_option(artikel, default_pp):
    """Ein frischer Artikel bekommt automatisch die 0-€-Default-Option."""
    assert artikel.pp_option is not None
    assert artikel.pp_option.is_default is True
    assert artikel.pp_kosten == Decimal("0.00")


def test_anzahl_verfuegbar_default(artikel):
    assert artikel.anzahl_verfügbar == 3


def test_anzahl_verfuegbar_auf_null_verkaeuft(artikel):
    """Einzige Mengenangabe: Anzahl 0 = verkauft (manuell gepflegt)."""
    Artikel.objects.filter(pk=artikel.pk).update(anzahl_verfügbar=0)
    artikel.refresh_from_db()
    assert artikel.anzahl_verfügbar == 0


def test_symbol_bild_mit_bezug(artikel):
    """Ein 'symbol'-Bild referenziert zwingend ein Symbol (DB-Constraint)."""
    sym = BildSymbol.objects.create(bezeichnung="Teller-Platzhalter", pfad="teller.svg")
    b = Bild.objects.create(artikel=artikel, source=BildSource.SYMBOL, symbol=sym, position=0)
    assert b.symbol_id == sym.id


def test_symbol_bild_ohne_bezug_fehlt(artikel):
    with pytest.raises(IntegrityError):
        Bild.objects.create(
            artikel=artikel,
            source=BildSource.SYMBOL,
            pfad=None,
            symbol=None,
            position=1,
        )


def test_upload_bild_ohne_symbol_ok(artikel):
    b = Bild.objects.create(
        artikel=artikel, source=BildSource.UPLOAD, pfad="teller-01.jpg", symbol=None, position=0
    )
    assert b.pfad == "teller-01.jpg"


def test_platformstatus_einzig_pro_paar(artikel, plat_kleinanzeigen):
    PlatformStatus.objects.create(artikel=artikel, platform=plat_kleinanzeigen)
    with pytest.raises(IntegrityError):
        PlatformStatus.objects.create(artikel=artikel, platform=plat_kleinanzeigen)


def test_artikel_str(artikel):
    s = str(artikel)
    assert "Vintage" in s
    assert "42.90" in s
