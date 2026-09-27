"""Accettazione della bozza DSpark nell'evento usage (fuori scope stanza 1, 27 set 2026)."""
from src.llm_core import _passa_bozza


def test_draft_fields_copied_with_rate():
    dest = {"gen_tps": 30.0}
    _passa_bozza({"draft_n": 40, "draft_n_accepted": 29}, dest)
    assert dest == {"gen_tps": 30.0, "draft_n": 40, "draft_n_accepted": 29, "draft_accept_rate": 0.725}


def test_no_speculation_leaves_usage_untouched():
    for timings in ({}, {"predicted_n": 5}, {"draft_n": 0}, {"draft_n": "x"}, {"draft_n": None}):
        dest = {}
        _passa_bozza(timings, dest)
        assert dest == {}
