"""Vergilius: the upstream request authority (src/agent_runtime/authority.py) grants only the tools of the English
intent families. Our tools (osint_/fin_/vista_/pc_, browser adapters, calcola, connected MCP servers such as
Windows-MCP) are chosen by our own routing, so create_request_authority grants them too (_strumenti_vergilius);
without that every call ended in request_authority_denied (merge of 18 Oct 2026)."""

import pytest

from src.agent_runtime import authority as au


class _McpFinto:
    def get_all_tools(self, disabled_map=None):
        return [
            {"qualified_name": "mcp__windows-mcp__Click"},
            {"qualified_name": "mcp__email__send_email"},
        ]


@pytest.fixture
def mcp_finto(monkeypatch):
    import src.tool_utils as tu
    monkeypatch.setattr(tu, "get_mcp_manager", lambda: _McpFinto())


def _ammette(testo, strumento, args):
    a = au.create_request_authority(testo, owner="admin", session_id="s", workspace="")
    return a.permits(au.ExactOperation.normalize(strumento, args))


@pytest.mark.parametrize("testo,strumento,args", [
    ("che succede nel mar nero?", "osint_situazione", '{"zona": "mar nero"}'),
    ("come va il titolo nvidia?", "fin_mercati", '{"simbolo": "NVDA"}'),
    ("centra la mappa su kiev", "osint_mappa", '{"azione": "centra", "luogo": "kiev"}'),
    ("apri youtube nel browser", "browser_open", '{"url": "https://youtube.com"}'),
    ("guarda lo schermo", "vista_schermo", "{}"),
    ("quanto fa 17 per 23?", "calcola", '{"espressione": "17*23"}'),
    ("clicca sul pulsante OK", "mcp__windows-mcp__Click", '{"loc": [10, 10]}'),
])
def test_strumenti_vergilius_ammessi(mcp_finto, testo, strumento, args):
    assert _ammette(testo, strumento, args)


def test_email_resta_alle_famiglie_upstream(mcp_finto):
    # the MCP email server is not ours to widen: it keeps the upstream email family rules
    assert not _ammette("clicca sul pulsante OK", "send_email", '{"to": "a@b.c"}')


def test_leva_spenta_torna_a_upstream(mcp_finto, monkeypatch):
    monkeypatch.setenv("ODYSSEUS_AUTORITA_VERGILIUS", "0")
    assert not _ammette("che succede nel mar nero?", "osint_situazione", '{"zona": "mar nero"}')


def test_policy_e_disattivati_restringono_ancora(mcp_finto):
    a = au.create_request_authority("che succede nel mar nero?", owner="admin", session_id="s", workspace="")
    a = a.restrict(None, {"osint_situazione"})
    assert not a.permits(au.ExactOperation.normalize("osint_situazione", '{"zona": "mar nero"}'))
