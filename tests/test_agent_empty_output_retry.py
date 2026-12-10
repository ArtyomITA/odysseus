"""Flag v7 "retry_vuoto" (LEAD #1900): un giro del modello che finisce senza testo e senza chiamate ("returned no substantive
output", 502) e' un campione sbagliato, non una richiesta fallita: l'agente lo rifa UNA volta (come per il ciclo di
ripetizione, stesso contatore). Una seconda risposta vuota nello stesso turno ferma il turno e la risposta lo dice, nella
lingua della domanda. Senza la flag il comportamento e' quello di sempre; gli altri errori non si rilanciano mai."""
import asyncio
import json

import src.agent_loop as al
from src import harness_v7 as v7
from src.llm_core import _is_empty_output_error
from tests.test_agent_rounds_exhausted import _patch_common

VUOTO = 'event: error\ndata: {"error": "All model candidates returned no substantive output", "status": 502}\n\n'
VUOTO_UNO = 'event: error\ndata: {"error": "Model lfm returned no substantive output", "status": 502}\n\n'
RIPETE = 'event: error\ndata: {"status": 502, "error": "Stopped generation: model started repeating tokens"}\n\n'
ALTRO = 'event: error\ndata: {"error": "HTTP 500 from upstream", "status": 500}\n\n'
TESTO = ['data: {"delta": "Ecco la risposta."}\n\n', "data: [DONE]\n\n"]
DOMANDA = "Cosa sta succedendo oggi a Gaza? Dimmi le notizie piu' recenti con l'ora e la fonte."  # non un saluto: un saluto va per la via breve
OGGI = "The model provider returned no usable output. No workspace change was made."  # la riga di sempre (l'avviso italiano e' aggiunto a monte)
QUESTION = "What is happening in Gaza today? Give me the latest news with the time and the source."


def _chiamate_e_chunk(monkeypatch, *copioni, flag="retry_vuoto", domanda=DOMANDA):
    """Ogni chiamata al modello legge il copione successivo (l'ultimo si ripete). `flag` = l'insieme delle flag v7 (un turno OSINT)."""
    chiamate = []
    chunk = []

    async def _finto(_candidati, messages, **kwargs):
        chiamate.append(kwargs)
        for c in copioni[min(len(chiamate), len(copioni)) - 1]:
            yield c

    _patch_common(monkeypatch)
    monkeypatch.setattr(al, "stream_llm_with_fallback", _finto, raising=False)
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", flag)

    async def _tutto():
        async for c in al.stream_agent_loop("http://x/v1", "m", [{"role": "user", "content": domanda}],
                                            max_rounds=4, relevant_tools={"bash"}, forced_tools={"osint_zona"}):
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


def _finale(chunk):
    """Il testo della risposta finale di un turno fallito (evento final_response)."""
    for c in chunk:
        if c.startswith("data: ") and not c.startswith("data: [DONE]"):
            try:
                d = json.loads(c[6:])
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("type") == "final_response":
                return d.get("content") or ""
    return ""


def test_giro_vuoto_poi_testo_si_rifa_una_volta_e_nessun_errore(monkeypatch):
    chiamate, chunk = _chiamate_e_chunk(monkeypatch, [VUOTO], TESTO)
    assert len(chiamate) == 2
    assert not _errori(chunk) and "Ecco la risposta." in _testo(chunk)


def test_seconda_risposta_vuota_ferma_il_turno_e_lo_dice_in_italiano(monkeypatch):
    chiamate, chunk = _chiamate_e_chunk(monkeypatch, [VUOTO], [VUOTO], TESTO)
    assert len(chiamate) == 2                      # una sola volta, niente giri all'infinito
    assert _errori(chunk) and "Ecco la risposta." not in _testo(chunk)
    assert _finale(chunk).endswith(v7.frase_giro_vuoto(DOMANDA)) and "nemmeno al secondo tentativo" in _finale(chunk)


def test_la_frase_segue_la_lingua_della_domanda(monkeypatch):
    chiamate, chunk = _chiamate_e_chunk(monkeypatch, [VUOTO], [VUOTO], domanda=QUESTION)
    assert len(chiamate) == 2 and _finale(chunk).endswith(v7.frase_giro_vuoto(QUESTION))
    assert "even on a second try" in _finale(chunk) and "nemmeno al secondo tentativo" not in _finale(chunk)


def test_senza_la_flag_il_vuoto_non_si_rifa_e_il_messaggio_e_quello_di_sempre(monkeypatch):
    chiamate, chunk = _chiamate_e_chunk(monkeypatch, [VUOTO], TESTO, flag="ciclo")
    assert len(chiamate) == 1 and _errori(chunk)
    assert _finale(chunk).endswith(OGGI)


def test_il_ciclo_di_ripetizione_resta_com_era_con_e_senza_la_flag(monkeypatch):
    for flag in ("retry_vuoto", "ciclo"):
        chiamate, chunk = _chiamate_e_chunk(monkeypatch, [RIPETE], TESTO, flag=flag)
        assert len(chiamate) == 2 and not _errori(chunk) and "Ecco la risposta." in _testo(chunk)
        chiamate, chunk = _chiamate_e_chunk(monkeypatch, [RIPETE], [RIPETE], TESTO, flag=flag)
        assert len(chiamate) == 2 and _errori(chunk)
        assert _finale(chunk).endswith(OGGI)  # non e' il vuoto


def test_un_solo_rilancio_per_turno_anche_se_i_due_errori_sono_diversi(monkeypatch):
    chiamate, chunk = _chiamate_e_chunk(monkeypatch, [RIPETE], [VUOTO], TESTO)
    assert len(chiamate) == 2 and _errori(chunk)
    assert _finale(chunk).endswith(v7.frase_giro_vuoto(DOMANDA))    # il secondo giro e' vuoto: lo dice


def test_gli_altri_errori_non_si_rilanciano(monkeypatch):
    chiamate, chunk = _chiamate_e_chunk(monkeypatch, [ALTRO], TESTO)
    assert len(chiamate) == 1 and _errori(chunk)
    assert _finale(chunk).endswith(OGGI)


def test_il_rilancio_e_piu_caldo_del_giro_freddo(monkeypatch):
    chiamate, _ = _chiamate_e_chunk(monkeypatch, [VUOTO], TESTO)
    assert chiamate[1]["temperature"] >= 0.7


def test_riconosce_i_due_testi_del_502_vuoto_e_nient_altro():
    assert _is_empty_output_error(VUOTO) and _is_empty_output_error(VUOTO_UNO)
    assert not _is_empty_output_error(RIPETE) and not _is_empty_output_error(ALTRO) and not _is_empty_output_error(None)


def test_la_flag_e_spenta_di_default_e_non_e_implicata_da_altre():
    assert "retry_vuoto" not in v7.PREDEFINITI.split(",")
    assert "retry_vuoto" not in v7._espandi({"cache_stabile"})
