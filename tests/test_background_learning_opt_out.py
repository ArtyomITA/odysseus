"""`background_learning=off`: suite e banchi non scrivono memorie/skill (27 set 2026)."""
from routes.chat_helpers import senza_apprendimento


def test_default_keeps_prefs_object():
    prefs = {"auto_memory": True, "auto_skills": True, "memory_enabled": True}
    assert senza_apprendimento(prefs, {}, None) is prefs
    assert senza_apprendimento(prefs, {"background_learning": "on"}, None) is prefs


def test_form_off_disables_only_writes():
    prefs = {"auto_memory": True, "auto_skills": True, "memory_enabled": True, "skills_enabled": True}
    out = senza_apprendimento(prefs, {"background_learning": "off"}, None)
    assert out["auto_memory"] is False and out["auto_skills"] is False
    assert out["memory_enabled"] is True and out["skills_enabled"] is True
    assert prefs["auto_memory"] is True  # original untouched


def test_json_body_and_aliases():
    for valore in ("off", "OFF", "false", "0", "no"):
        out = senza_apprendimento({}, None, {"background_learning": valore})
        assert out == {"auto_memory": False, "auto_skills": False}


def test_stream_route_applies_it_after_context():
    import inspect
    from routes import chat_routes

    src = inspect.getsource(chat_routes)
    assert "ctx.uprefs = senza_apprendimento(ctx.uprefs, form_data, body)" in src
