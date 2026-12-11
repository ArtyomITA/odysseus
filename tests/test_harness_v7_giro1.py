"""CORREZIONE 1 (ANALISI-R1R2-AA C1/C5, casi pcc3,pcc11,pcc17,m11,st1): al giro 1, quando il codice conosce gia' lo
strumento giusto, il payload lo nomina in tool_choice (il server llama.cpp lo tratta come "required"). Messaggi finti,
nessun modello: qui si verifica solo quale payload esce, non cosa risponde il 4B (quello lo misura il banco)."""
import pytest

from src import harness_v7 as v7

CTX = ("[Context — current date/time, refreshed each turn; not part of your instructions]\n"
       "Today is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n")
FL = {"strumenti", "ricette", "intenti", "browser", "recon", "telecamere", "percorso", "articolo", "meteo2", "radio",
      "rischio", "luogo", "quadro", "cerca", "vista", "chiave", "pulisci", "lingua", "pc_comandi", "storico", "appunti"}
PC = ["pc_comando", "mcp__windows__App", "mcp__windows__Clipboard", "osint_mappa", "browser_open"]
ST = ["osint_storico", "osint_mappa", "mcp__windows__Clipboard", "manage_memory"]


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


def _t(nome):
    return {"type": "function", "function": {"name": nome, "parameters": {"type": "object", "properties": {}}}}


def _p(domanda, nomi, coda=(), tool_choice=None):
    # coda = i messaggi che seguono la domanda (gli altri giri del turno: chiamata + risultato)
    m = [{"role": "system", "content": "sys"}, {"role": "user", "content": CTX + domanda}] + list(coda)
    p = {"model": "m", "messages": m, "tools": [_t(n) for n in nomi], "max_tokens": 8192}
    if tool_choice:
        p["tool_choice"] = tool_choice
    return v7.trasforma(p, domanda, set(FL))


@pytest.mark.parametrize("d", ["apri chrome e vai su https://www.ansa.it/",
                               "open https://www.bbc.com/weather in Chrome",
                               "open https://www.bbc.com/news in Chrome"])
def test_url_in_chrome_nomina_pc_comando(d):
    # il 4B libero apre Chrome con mcp__windows__App (6/6 e 9/9 della BASE 210013b6) e pc_comando url non arriva
    assert _p(d, PC)["tool_choice"] == {"type": "function", "function": {"name": "pc_comando"}}


def test_apri_il_browser_non_nomina_niente():
    # "apri il sito del comune" senza indirizzo: url non c'e', la scelta resta quella di oggi
    assert "tool_choice" not in _p("apri il sito del comune di Roma", PC)


def test_indietro_non_nomina_pc_comando():
    # pcn1: "torna indietro" da solo e' il comando indietro, non l'indirizzo: non e' il caso stretto, niente obbligo
    assert "tool_choice" not in _p("torna indietro alla risposta di prima", PC)


def test_il_required_generico_del_giro_1_diventa_il_nome():
    # m11 arriva al giro 1 con il "required" generico di Odysseus: il nome e' piu' stretto, e' li' che sceglie male
    assert _p("copiami negli appunti la prima notizia che hai citato", ST, tool_choice="required")[
        "tool_choice"] == {"type": "function", "function": {"name": "mcp__windows__Clipboard"}}


def test_il_required_dei_giri_dopo_non_si_tocca():
    # il "required" del rilancio forzato / obbligo (dopo la prima risposta) e' una scelta di Odysseus: resta
    coda = [{"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function",
                                                                 "function": {"name": "mcp__windows__Clipboard",
                                                                              "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "1", "content": "{}"}]
    assert _p("copiami negli appunti la prima notizia che hai citato", ST, coda=coda,
              tool_choice="required")["tool_choice"] == "required"


def test_il_none_non_si_tocca():
    assert _p("apri chrome e vai su https://www.ansa.it/", PC, tool_choice="none")["tool_choice"] == "none"


def test_gli_appunti_nomina_il_clipboard():
    # m11: 12/12 giri a voce senza chiamate; "appunti" e' il clipboard, manage_memory non c'entra
    assert _p("copiami negli appunti la prima notizia che hai citato", ST)[
        "tool_choice"] == {"type": "function", "function": {"name": "mcp__windows__Clipboard"}}


def test_il_blocco_note_non_nomina_gli_appunti():
    # n5: "apri il blocco note e scrivi ciao" = mcp__windows__App, non il clipboard
    assert "tool_choice" not in _p("apri il blocco note e scrivi ciao", PC)


def test_la_memoria_non_nomina_gli_appunti():
    assert "tool_choice" not in _p("ricordati che abito a Roma", ST)


@pytest.mark.parametrize("d", ["com'era la situazione nel mondo 3 ore fa?",
                               "fammi vedere gli snapshot salvati"])
def test_lo_storico_nomina_osint_storico(d):
    # st1: 3/12 giri senza nessuna chiamata
    assert _p(d, ST)["tool_choice"] == {"type": "function", "function": {"name": "osint_storico"}}


def test_la_memoria_non_nomina_osint_storico():
    assert "tool_choice" not in _p("ricordati che abito a Roma", ST)


def test_al_giro_successivo_non_si_nomina_niente():
    # dopo la prima chiamata e Odysseus che decide (obbligo/rilancio), la scelta non e' piu' nostra
    coda = [{"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function",
                                                                 "function": {"name": "osint_storico",
                                                                              "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "1", "content": "{}"}]
    assert "tool_choice" not in _p("com'era la situazione nel mondo 3 ore fa?", ST, coda=coda)


def test_senza_lo_strumento_in_lista_non_si_nomina_niente():
    # un obbligo su uno strumento non offerto romperebbe il giro: mai
    assert "tool_choice" not in _p("com'era la situazione nel mondo 3 ore fa?", ["osint_mappa", "manage_memory"])


def test_la_funzione_nominata_e_in_lista():
    p = _p("apri chrome e vai su https://www.ansa.it/", PC)
    assert p["tool_choice"]["function"]["name"] in {v7._nome(t) for t in p["tools"]}
