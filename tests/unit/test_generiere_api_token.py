"""Tests: Management-Command ``generiere_api_token`` (Q7, Token-Rotation).

Überprüft beide Modi:
- ohne ``--ausstellen``: aktueller Status + Hinweis, ändert nichts
- mit ``--ausstellen``: erzeugt jedes Mal ein frisches, zufälliges Token
"""

from io import StringIO

from django.core.management import call_command
from django.test import override_settings


def test_ohne_ausstellen_zeigt_hinweis():
    out = StringIO()
    call_command("generiere_api_token", stdout=out)
    text = out.getvalue()
    assert "--ausstellen" in text
    assert "FLOHMARKT_API_TOKEN" in text


@override_settings(FLOHMARKT_API_TOKEN="bestehendes-token-für-test")
def test_zeigt_aktuelles_token_wenn_gesetzt():
    out = StringIO()
    call_command("generiere_api_token", stdout=out)
    assert "bestehendes-token-für-test" in out.getvalue()


@override_settings(FLOHMARKT_API_TOKEN="")
def test_ohne_token_zeigt_warnung():
    out = StringIO()
    call_command("generiere_api_token", stdout=out)
    assert "Kein Token konfiguriert" in out.getvalue()


def _generiere(nur_token: bool = False) -> str:
    out = StringIO()
    call_command("generiere_api_token", "--ausstellen", stdout=out)
    zeilen = [z.strip() for z in out.getvalue().splitlines() if z.strip()]
    # Das Token ist die längste "reine Zeichenketten"-Zeile (base64url, ≥32 Zeichen).
    token_kandidaten = [z for z in zeilen if len(z) >= 32 and " " not in z]
    assert token_kandidaten, out.getvalue()
    return token_kandidaten[0]


def test_ausstellen_erzeugt_frises_token():
    t1 = _generiere()
    t2 = _generiere()
    assert t1 != t2, "zwei aufeinanderfolgende Erzeugnisse dürfen nicht identisch sein"
    assert len(t1) >= 32


def test_ausstellen_enthalt_env_hint():
    out = StringIO()
    call_command("generiere_api_token", "--ausstellen", stdout=out)
    text = out.getvalue()
    assert "flohmarkt-Env" in text
    assert "socialmedia-Env" in text
