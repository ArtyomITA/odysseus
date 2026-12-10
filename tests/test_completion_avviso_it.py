"""Vergilius (M9, chunk 3): l'avviso di completamento in italiano per chi scrive in italiano.

Un guasto del fornitore dopo una risposta buona metteva in testa "The task is incomplete: Model
request failed." (sette volte nel banco, domande in italiano). Con l'harness v7 acceso e una
domanda italiana l'avviso e' in italiano e dice cosa resta fuori (il testo puo' essere parziale);
senza v7, con una domanda inglese o vuota resta l'avviso inglese che i test upstream fissano.
"""
import json

import pytest

from src.agent_runtime.completion import with_completion_gate

ERROR = 'event: error\ndata: {"status": 502, "error": "Model request failed (HTTP 502)", "fallback_eligible": false}\n\n'
DONE = 'data: [DONE]\n\n'
RISPOSTA = "Non ho i dati di un prima per confrontare: e' la prima chiamata di osint_quadro."


def _event(payload):
    return 'data: ' + json.dumps(payload) + '\n\n'


async def _turno(domanda):
    @with_completion_gate
    async def stream(messages):
        yield _event({'delta': RISPOSTA})
        yield ERROR
        yield DONE

    chunks = [c async for c in stream([{'role': 'user', 'content': domanda}])]
    testo = ''
    for chunk in chunks:
        if chunk.startswith('data: {'):
            dato = json.loads(chunk[6:])
            if dato.get('type') == 'final_response':
                testo = dato['content']
            elif 'delta' in dato and not dato.get('thinking') and not testo:
                testo += dato['delta']
    return testo, chunks


@pytest.fixture
def v7(monkeypatch):
    monkeypatch.setenv('VERGILIUS_HARNESS', 'v7')


@pytest.mark.asyncio
async def test_domanda_italiana_avviso_italiano_e_risposta_intatta(v7):
    testo, chunks = await _turno("Cosa e' cambiato da stamattina alle otto?")
    assert testo.startswith("Compito incompleto: una richiesta al modello e' fallita")
    assert 'puo\' essere parziale' in testo
    assert 'The task is incomplete' not in testo
    assert RISPOSTA in testo  # il dato resta, l'avviso si aggiunge
    assert ERROR in chunks  # il guasto resta l'ultimo frame, com'era


@pytest.mark.asyncio
@pytest.mark.parametrize('domanda', ["What changed since eight this morning?", ""])
async def test_domanda_inglese_o_vuota_avviso_inglese_di_sempre(v7, domanda):
    testo, _ = await _turno(domanda)
    assert testo.startswith('The task is incomplete: Model request failed.')
    assert RISPOSTA in testo


@pytest.mark.asyncio
async def test_senza_v7_avviso_inglese_anche_in_italiano(monkeypatch):
    monkeypatch.delenv('VERGILIUS_HARNESS', raising=False)
    testo, _ = await _turno("Cosa e' cambiato da stamattina alle otto?")
    assert testo.startswith('The task is incomplete: Model request failed.')


@pytest.mark.asyncio
async def test_follow_up_corto_italiano(v7):
    testo, _ = await _turno('e la prima?')
    assert testo.startswith('Compito incompleto:')
