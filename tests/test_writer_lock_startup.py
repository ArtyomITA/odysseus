"""J1: lock di scrittore unico all'avvio (DATA_DIR/odysseus.lock).

Su Windows il lock non e' vincolante (come nel ramo upstream): li' si prova
solo che il file nasce e che un secondo avvio non si blocca. Su Linux/macOS
un secondo processo sullo stesso DATA_DIR deve essere rifiutato.
"""
import asyncio
import os

import pytest

import app as odysseus_app


class _StopStartup(Exception):
    pass


def _stop_at_webhook(loop):
    raise _StopStartup()


def _run_startup_until_webhook(monkeypatch, tmp_path):
    monkeypatch.setattr(odysseus_app, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(odysseus_app.webhook_manager, "set_loop", _stop_at_webhook)
    with pytest.raises(_StopStartup):
        asyncio.run(odysseus_app._startup_event())


def test_startup_creates_the_writer_lock_file(tmp_path, monkeypatch):
    _run_startup_until_webhook(monkeypatch, tmp_path)
    assert (tmp_path / "odysseus.lock").exists()
    holder = getattr(odysseus_app.app.state, "_writer_lock_file", None)
    if holder is not None:
        holder.close()
        odysseus_app.app.state._writer_lock_file = None


def test_startup_keeps_our_readiness_flags_false(tmp_path, monkeypatch):
    _run_startup_until_webhook(monkeypatch, tmp_path)
    assert odysseus_app.app.state.mcp_startup_complete is False
    assert odysseus_app.app.state.tool_index_warmup_complete is False
    assert odysseus_app.app.state.endpoint_warmup_complete is False
    holder = getattr(odysseus_app.app.state, "_writer_lock_file", None)
    if holder is not None:
        holder.close()
        odysseus_app.app.state._writer_lock_file = None


@pytest.mark.skipif(os.name == "nt", reason="flock esiste solo fuori da Windows")
def test_second_writer_on_same_data_dir_is_rejected(tmp_path, monkeypatch):
    import fcntl

    monkeypatch.setattr(odysseus_app, "DATA_DIR", str(tmp_path))
    first = open(tmp_path / "odysseus.lock", "a+b")
    fcntl.flock(first, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        with pytest.raises(RuntimeError) as exc:
            asyncio.run(odysseus_app._startup_event())
        assert "concurrent writer deployment detected" in str(exc.value).lower()
    finally:
        fcntl.flock(first, fcntl.LOCK_UN)
        first.close()
