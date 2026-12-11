"""LEAD #1996 (c6 con cache_stabile): la stessa chiamata OSINT che fallisce e viene rifatta uguale non gira all'infinito nell'agente
vero. Il freno esiste gia' (`_failed_tool_rounds`, limite 2 nella chat): al secondo giro di soli errori si chiude senza strumenti.
Questo test lo inchioda, perche' il banco ha un suo ciclo e quel freno non lo aveva: il "giro" di c6 era in parte del banco."""
import asyncio
import json

import src.agent_loop as al
from tests.test_agent_rounds_exhausted import _patch_common

ERRORE = {"error": "osint_telecamere: serve un luogo (nome o 'lat,lng')", "exit_code": 1}


def test_stessa_chiamata_fallita_due_giri_di_fila_chiude_il_turno(monkeypatch):
    eseguite, chiamate = [], []

    async def _finto(_cand, messages, **kwargs):
        chiamate.append(len(messages))
        yield "data: " + json.dumps({"type": "tool_calls", "calls": [{
            "id": f"c{len(chiamate)}", "name": "osint_telecamere", "arguments": json.dumps({"luogo": "Golden Gate Bridge"})}]}) + "\n\n"
        yield "data: [DONE]\n\n"

    async def _esegui(block, *a, **k):
        eseguite.append(block.tool_type)
        return block.tool_type, dict(ERRORE)

    _patch_common(monkeypatch)
    monkeypatch.setattr(al, "stream_llm_with_fallback", _finto, raising=False)
    monkeypatch.setattr(al, "execute_tool_block", _esegui, raising=False)
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "ciclo")

    async def _tutto():
        return [c async for c in al.stream_agent_loop("http://x/v1", "m", [{"role": "user", "content": "telecamere al Golden Gate Bridge"}],
                                                       max_rounds=8, relevant_tools={"osint_telecamere"}, forced_tools={"osint_telecamere"})]
    asyncio.run(_tutto())
    assert eseguite == ["osint_telecamere"] * 2   # due errori, poi niente altre esecuzioni: il modello che insiste non viene eseguito
    assert len(chiamate) == 3                     # il terzo giro e' quello senza strumenti (risposta con quello che c'e')
