"""Riflessi, punto 8: pensiero corto nei giri di ROUTINE (leva spenta di fabbrica).

``ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE=1`` da' al giro che deve solo riportare i
risultati di una lettura il budget ``ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE_TOKEN``
(vuoto = 32), sempre il minimo con gli altri budget attivi. La definizione di
"routine" e' una funzione pura (``_giro_di_routine``): qui ogni criterio ha il
suo caso, in coda due prove che guidano ``stream_agent_loop`` con uno stream
finto e leggono il budget davvero passato al modello.
"""

import asyncio
import json

import src.agent_loop as al


_OK = '{"titolo_richiesto": {"simbolo": "AAPL", "disponibile": true, "prezzo": 251.3}}'


def _rec(nome="fin_mercati", testo=_OK, result=None, content='{"titolo": "Apple"}'):
    return {
        "tool_name": nome,
        "content": content,
        "result": result if result is not None else {"output": testo, "exit_code": 0},
        "text": testo,
    }


def _msgs(domanda="quanto sta Apple oggi in borsa?", n_tool=1, coda=None):
    m = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "[Context - current date/time, refreshed each turn; "
                                    "not part of your instructions]\nToday is 2026-09-26."},
        {"role": "user", "content": domanda},
        {"role": "assistant", "content": None,
         "tool_calls": [{"id": f"c{i}", "type": "function",
                         "function": {"name": "fin_mercati", "arguments": "{}"}}
                        for i in range(n_tool)]},
    ]
    m += [{"role": "tool", "tool_call_id": f"c{i}", "content": _OK} for i in range(n_tool)]
    if coda:
        m.append(coda)
    return m


def _routine(messages=None, lotto=None, round_num=2, **kw):
    return al._giro_di_routine(
        messages if messages is not None else _msgs(),
        round_num,
        lotto if lotto is not None else [_rec()],
        **kw,
    )


# ── leva e budget ────────────────────────────────────────────────────────

def test_leva_spenta_di_fabbrica(monkeypatch):
    monkeypatch.delenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE", raising=False)
    assert al._pensiero_routine_attivo() is False
    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE", "0")
    assert al._pensiero_routine_attivo() is False
    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE", "1")
    assert al._pensiero_routine_attivo() is True


def test_budget_predefinito_zero_e_valore_rotto(monkeypatch):
    monkeypatch.delenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE_TOKEN", raising=False)
    assert al._budget_pensiero_routine() == 32
    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE_TOKEN", "0")
    assert al._budget_pensiero_routine() == 0
    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE_TOKEN", "64")
    assert al._budget_pensiero_routine() == 64
    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE_TOKEN", "tanto")
    assert al._budget_pensiero_routine() == 32


# ── la definizione, criterio per criterio ────────────────────────────────

def test_caso_tipico_e_routine():
    assert _routine() == (True, "routine")


def test_solo_il_secondo_giro():
    assert _routine(round_num=1)[0] is False
    assert _routine(round_num=3)[0] is False


def test_niente_dopo_prefetch_approvazione_o_giro_forzato():
    assert _routine(iniettato=True)[0] is False
    assert _routine(forzato=True)[0] is False
    assert _routine(force_answer=True)[0] is False


def test_messaggio_dopo_i_risultati_non_e_routine():
    richiamo = {"role": "user", "content": "[state] Round 1 done. (Automated.)"}
    assert _routine(messages=_msgs(coda=richiamo))[0] is False
    assert _routine(messages=[])[0] is False
    assert _routine(lotto=[])[0] is False


def test_solo_strumenti_di_risposta():
    for nome in ("fin_mercati", "fin_insider", "fin_appalti", "osint_notizie",
                 "osint_dettaglio", "osint_situazione", "calcola"):
        assert _routine(lotto=[_rec(nome)])[0] is True, nome
    for nome in ("fin_archivio", "osint_web", "osint_cerca", "osint_mappa",
                 "web_search", "web_fetch", "browser_open", "bash", ""):
        assert _routine(lotto=[_rec(nome)])[0] is False, nome


def test_lotto_misto_basta_uno_fuori_elenco():
    lotto = [_rec("fin_mercati"), _rec("osint_web")]
    assert _routine(messages=_msgs(n_tool=2), lotto=lotto)[0] is False


def test_chiamata_fallita_non_e_routine():
    for result in ({"error": "timeout", "exit_code": 1}, {"output": "x", "exit_code": 2},
                   {"blocked": True}, {"approval_required": True}, {"success": False}, None, "testo"):
        rec = _rec()
        rec["result"] = result
        assert _routine(lotto=[rec])[0] is False, result


def test_dato_mancante_non_e_routine():
    for testo in (
        '{"titolo_richiesto": {"disponibile": false, "motivo": "nessun simbolo trovato"}}',
        '{"notizie_di_questo_titolo": "nessuna notizia collegata a questo titolo nel feed"}',
        '{"tipo": "zona", "errore": "luogo non riconosciuto: Xyz"}',
        '{"tema_non_trovato": "tema fallito"}',
        "nessun documento per questa ricerca",
        "zero risultati: riprova",
    ):
        assert _routine(lotto=[_rec(testo=testo)])[0] is False, testo


def test_picchi_senza_notizia_non_basta_a_escludere():
    # Chiave presente in quasi ogni risposta di fin_mercati, parla di ALTRI titoli.
    testo = ('{"titolo_richiesto": {"disponibile": true, "prezzo": 1}, '
             '"picchi_senza_notizia": "NFLX: nessuna notizia collegata disponibile."}')
    assert _routine(lotto=[_rec(testo=testo)]) == (True, "routine")


def test_testo_mancante_si_guarda_il_risultato():
    rec = _rec()
    rec["text"] = None
    rec["result"] = {"output": '{"disponibile": false}', "exit_code": 0}
    assert _routine(lotto=[rec])[0] is False


def test_domanda_con_un_conto_non_e_routine():
    for d in ("se compro 10 azioni Apple al prezzo di adesso, quanto spendo?",
              "qual e' la differenza di prezzo tra Lockheed Martin e Boeing?",
              "quanto vale un Bitcoin in euro con il cambio di oggi?",
              "calcola il totale del portafoglio"):
        assert _routine(messages=_msgs(domanda=d))[0] is False, d


def test_domanda_su_un_periodo_non_e_routine():
    for d in ("come e' andata Leonardo in borsa questa settimana?",
              "com'era Apple ieri?",
              "chi guida Unicredit e da quando?",
              "how did Apple do last week?"):
        assert _routine(messages=_msgs(domanda=d))[0] is False, d


def test_una_chiamata_per_ogni_nome_proprio():
    d = "Come sono andate Leonardo, Unicredit ed Eni in borsa oggi?"
    assert _routine(messages=_msgs(domanda=d), lotto=[_rec()]) == (False, "1 chiamate per 3 nomi")
    assert _routine(messages=_msgs(domanda=d, n_tool=3), lotto=[_rec()] * 3)[0] is True


def test_nomi_propri_senza_prima_parola_di_frase():
    d = ("Fammi il quadro di oggi sul settore difesa: prezzi e variazioni di Lockheed Martin, "
         "RTX, Northrop Grumman e General Dynamics. Poi dimmi chi va meglio.")
    assert al._nomi_propri(d) == {"Lockheed Martin", "RTX", "Northrop Grumman", "General Dynamics"}
    assert al._nomi_propri("che novita' ci sono oggi sui mercati?") == set()
    assert al._nomi_propri("cosa dice l'MSPR su RTX?") == {"MSPR", "RTX"}


def test_il_contesto_data_ora_non_e_la_domanda():
    # Il messaggio di contesto contiene cifre: se fosse letto come domanda,
    # ogni giro risulterebbe "con un conto".
    assert _routine() == (True, "routine")


# ── dentro il ciclo agente ───────────────────────────────────────────────

def _corri(monkeypatch, domanda="quanto sta Apple oggi in borsa?", uscita=_OK):
    monkeypatch.setattr(al, "get_setting", lambda key, default=None: default, raising=False)
    monkeypatch.setattr(al, "get_mcp_manager", lambda: None, raising=False)
    monkeypatch.setattr(al, "estimate_tokens", lambda *a, **k: 10, raising=False)

    async def _fake_exec(block, *a, **k):
        return (block.tool_type, {"output": uscita, "exit_code": 0})
    monkeypatch.setattr(al, "execute_tool_block", _fake_exec, raising=False)

    budget = []

    async def _fake_stream(_candidates, messages, **kwargs):
        budget.append(kwargs.get("reasoning_budget_tokens"))
        if len(budget) == 1:
            call = {"id": "c0", "name": "fin_mercati", "arguments": '{"titolo": "Apple"}'}
            yield f'data: {json.dumps({"type": "tool_calls", "calls": [call]})}\n\n'
        else:
            yield f'data: {json.dumps({"delta": "Apple quota 251,30 dollari."})}\n\n'
        yield "data: [DONE]\n\n"

    monkeypatch.setattr(al, "stream_llm_with_fallback", _fake_stream, raising=False)
    gen = al.stream_agent_loop(
        "http://127.0.0.1:8012/v1", "lfm",
        [{"role": "system", "content": "s"}, {"role": "user", "content": domanda}],
        max_rounds=3, relevant_tools={"fin_mercati"},
    )

    async def _run():
        return [c async for c in gen]
    asyncio.run(_run())
    return budget


def test_loop_leva_spenta_budget_invariato(monkeypatch):
    monkeypatch.setenv("ODYSSEUS_TOOL_ROUND_REASONING_BUDGET", "256")
    monkeypatch.delenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE", raising=False)
    monkeypatch.delenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE_TOKEN", raising=False)
    assert _corri(monkeypatch) == [256, 256]


def test_loop_leva_accesa_prende_il_minimo(monkeypatch):
    monkeypatch.setenv("ODYSSEUS_TOOL_ROUND_REASONING_BUDGET", "256")
    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE", "1")
    monkeypatch.delenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE_TOKEN", raising=False)
    assert _corri(monkeypatch) == [256, 32], "solo il giro di risposta si accorcia"
    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE_TOKEN", "0")
    assert _corri(monkeypatch) == [256, 0]
    # Budget di routine piu' alto di quello dei giri con strumenti: vince il piu' basso.
    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE_TOKEN", "512")
    assert _corri(monkeypatch) == [256, 256]
    # Senza il budget dei giri con strumenti vale quello di routine da solo.
    monkeypatch.delenv("ODYSSEUS_TOOL_ROUND_REASONING_BUDGET", raising=False)
    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE_TOKEN", "32")
    assert _corri(monkeypatch) == [None, 32]


def test_loop_leva_accesa_ma_giro_non_di_routine(monkeypatch):
    monkeypatch.setenv("ODYSSEUS_TOOL_ROUND_REASONING_BUDGET", "256")
    monkeypatch.setenv("ODYSSEUS_RIFLESSI_PENSIERO_ROUTINE", "1")
    assert _corri(monkeypatch, domanda="se compro 10 azioni Apple quanto spendo?") == [256, 256]
    assert _corri(monkeypatch, uscita='{"disponibile": false}') == [256, 256]
