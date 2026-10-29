import asyncio
from types import SimpleNamespace
from unittest.mock import patch

from src.mcp_manager import _format_mcp_connection_error, McpManager


def test_playwright_mcp_connection_error_includes_install_hint():
    msg = _format_mcp_connection_error(
        "Browser (Playwright)",
        "npx",
        ["-y", "@playwright/mcp@latest", "--headless"],
        RuntimeError("package not found"),
    )

    assert "package not found" in msg
    assert "Browser MCP could not start" in msg
    assert "npx -y @playwright/mcp@0.0.83 --version" in msg
    assert "restart Odysseus" in msg


def test_generic_mcp_connection_error_preserves_original_error():
    msg = _format_mcp_connection_error(
        "Custom MCP",
        "python",
        ["server.py"],
        RuntimeError("boom"),
    )

    assert msg == "boom"


def test_http_transport_routes_to_start_http_connect():
    mgr = McpManager()

    async def fake_start(server_id, name, url):
        return "ROUTED"

    with patch.object(McpManager, "_start_http_connect", side_effect=fake_start) as m:
        result = asyncio.run(mgr.connect_server("id1", "n", "http", url="https://x/mcp"))
    assert result == "ROUTED"
    m.assert_called_once()


def test_mcp_v2_snake_case_error_is_not_reported_as_success():
    mgr = McpManager()

    class _Session:
        async def call_tool(self, _name, _arguments):
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text="browser failed")],
                is_error=True,
            )

    result = asyncio.run(mgr._do_call(_Session(), "browser_click", {}))
    assert result == {
        "stdout": "",
        "stderr": "browser failed",
        "exit_code": 1,
        # Fork-only: an MCP error body is attacker-influenced text, so it is
        # tagged untrusted like every other external/error tool result.
        "untrusted_content": True,
    }


def test_waitfor_timeout_is_a_normal_negative_result():
    """Vergilius: WaitFor in timeout e' una risposta, non un guasto."""
    import asyncio
    from types import SimpleNamespace

    from src.mcp_manager import McpManager

    testo = "Error executing tool WaitFor: Timed out after 5.00s waiting for 'active_window': active window was 'Blocco note'."

    class _Sessione:
        def __init__(self, nome_errore):
            self.nome_errore = nome_errore

        async def call_tool(self, name, arguments):
            return SimpleNamespace(content=[SimpleNamespace(text=testo)], isError=True)

    mgr = McpManager.__new__(McpManager)
    esito = asyncio.run(mgr._do_call(_Sessione("x"), "WaitFor", {"condition": "window"}))
    assert esito["exit_code"] == 0
    assert "NOT met" in esito["stdout"] and "Blocco note" in esito["stdout"]
    assert esito["untrusted_content"] is True

    altro = asyncio.run(mgr._do_call(_Sessione("x"), "Click", {}))
    assert altro["exit_code"] == 1 and altro["stdout"] == ""
