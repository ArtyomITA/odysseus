"""Leva ODYSSEUS_DEFAULT_TEMPERATURE (fuori scope stanza 1, 27 set 2026)."""
from src import constants


def test_unset_keeps_upstream_default(monkeypatch):
    monkeypatch.delenv("ODYSSEUS_DEFAULT_TEMPERATURE", raising=False)
    assert constants._temperatura_predefinita() == 1.0


def test_lever_value_and_comma(monkeypatch):
    monkeypatch.setenv("ODYSSEUS_DEFAULT_TEMPERATURE", "0.1")
    assert constants._temperatura_predefinita() == 0.1
    monkeypatch.setenv("ODYSSEUS_DEFAULT_TEMPERATURE", "0,25")
    assert constants._temperatura_predefinita() == 0.25


def test_invalid_values_fall_back(monkeypatch):
    for grezza in ("calda", "-1", "3", "nan?"):
        monkeypatch.setenv("ODYSSEUS_DEFAULT_TEMPERATURE", grezza)
        assert constants._temperatura_predefinita() == 1.0
