"""Un giro del modello che finisce senza testo e senza chiamate ("returned no substantive output", 502) e' un campione
sbagliato, non una richiesta fallita: l'agente lo rifa UNA volta (come per il ciclo di ripetizione). Una seconda risposta
vuota nello stesso turno lascia il messaggio di oggi. Gli altri errori non si rilanciano."""
import asyncio
import json

import src.agent_loop as al
from src.llm_core import _is_empty_output_error
from tests.test_agent_rounds_exhausted import _patch_common

VUOTO = 'event: error\ndata: {"error": "All model candidates returned no substantive output", "status": 502}\n\n'
VUOTO_UNO = 'event: error\ndata: {"error": "Model lfm returned no substantive output", "status": 502}\n\n'
RIPETE = 'event: error\ndata: {"status": 502, "error": "Stopped generation: model started repeating tokens"}\n\n'
ALTRO = 'event: error\ndata: {"error": "HTTP 500 from upstream", "status": 500}\n\n'
TESTO = ['data: {"delta": "Ecco la risposta."}\n\n', "data: [DONE]\n\n"]
DOMANDA = "Cosa sta succedendo oggi a Gaza? Dimmi le notizie piu' recenti con l'ora e la fonte."  # non un saluto: un saluto va per la via breve


def _chiamate_e_chunk(monkeypatch, *copioni):
    """Ogni chiamata al modello legge il copione successivo (l'ultimo si ripete)."""
    chiamate = []
    chunk = []

    async def _finto(_candidati, messages, **kwargs):
        chiamate.append(kwargs)
        for c in copioni[min(len(chiamate), len(copioni)) - 1]:
            yield c

    _patch_common(monkeypatch)
    monkeypatch.setattr(al, "stream_llm_with_fallback", _finto, raising=False)

    async def _tutto():
        async for c in al.stream_agent_loop("http://x/v1", "m", [{"role": "user", "content": DOMANDA}],
                                            max_rounds=4, relevant_tools={"bash"}):
            chunk.append(c)
    asyncio.run(_tutto())
    return chiamate, chunk


def _errori(chunk):
    return [c for c in chunk if c.startswith("event: error")]


def _testo(chunk):
    out = ""
    for c in chunk:
        if c.startswith("data: ") and not c.startswith("data: [DONE]"):
            try:
                out += json.loads(c[6:]).get("delta") or ""
            except ValueError:
                pass
    return out


def test_giro_vuoto_poi_testo_si_rifa_una_volta_e_nessun_errore(monkeypatch):
    chiamate, chunk = _chiamate_e_chunk(monkeypatch, [VUOTO], TESTO)
    assert len(chiamate) == 2
    assert not _errori(chunk) and "Ecco la risposta." in _testo(chunk)


def test_seconda_risposta_vuota_lascia_il_messaggio_di_oggi(monkeypatch):
    chiamate, chunk = _chiamate_e_chunk(monkeypatch, [VUOTO], [VUOTO], TESTO)
    assert len(chiamate) == 2                      # una sola volta, niente giri all'infinito
    errori = _errori(chunk)
    assert errori and "returned no substantive output" in errori[0] and "Ecco la risposta." not in _testo(chunk)


def test_il_ciclo_di_ripetizione_resta_com_era(monkeypatch):
    chiamate, chunk = _chiamate_e_chunk(monkeypatch, [RIPETE], TESTO)
    assert len(chiamate) == 2 and not _errori(chunk) and "Ecco la risposta." in _testo(chunk)
    chiamate, chunk = _chiamate_e_chunk(monkeypatch, [RIPETE], [RIPETE], TESTO)
    assert len(chiamate) == 2 and _errori(chunk)


def test_un_solo_rilancio_per_turno_anche_se_i_due_errori_sono_diversi(monkeypatch):
    chiamate, chunk = _chiamate_e_chunk(monkeypatch, [RIPETE], [VUOTO], TESTO)
    assert len(chiamate) == 2 and _errori(chunk)


def test_gli_altri_errori_non_si_rilanciano(monkeypatch):
    chiamate, chunk = _chiamate_e_chunk(monkeypatch, [ALTRO], TESTO)
    assert len(chiamate) == 1 and _errori(chunk)


def test_il_rilancio_e_piu_caldo_del_giro_freddo(monkeypatch):
    chiamate, _ = _chiamate_e_chunk(monkeypatch, [VUOTO], TESTO)
    assert chiamate[1]["temperature"] >= 0.7


def test_riconosce_i_due_testi_del_502_vuoto_e_nient_altro():
    assert _is_empty_output_error(VUOTO) and _is_empty_output_error(VUOTO_UNO)
    assert not _is_empty_output_error(RIPETE) and not _is_empty_output_error(ALTRO) and not _is_empty_output_error(None)
