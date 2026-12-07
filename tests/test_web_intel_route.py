from src import agent_loop as al
from src.tool_policy import WEB_TOOL_NAMES

MODO = {"osint_notizie", "fin_mercati"}


def test_intel_tools_serve_web_turns_only_in_their_mode():
    assert al._web_served_by_intel_tools(set(WEB_TOOL_NAMES), MODO)
    assert not al._web_served_by_intel_tools(set(WEB_TOOL_NAMES), None)
    # 30 nov 2026: anche coi tool web accesi (Vista sommata al profilo) la domanda va agli strumenti del profilo.
    assert al._web_served_by_intel_tools(set(), MODO)
    assert al._web_served_by_intel_tools({"web_search"}, MODO)
    assert not al._web_served_by_intel_tools(set(WEB_TOOL_NAMES) | MODO, MODO)
