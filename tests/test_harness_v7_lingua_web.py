"""CORREZIONE 13 (ANALISI-R4 C9, caso g5; anche m10/m11): dopo i risultati web in inglese il 2B rispondeva in
inglese a domanda italiana ("Reply language: Italian" sta prima della domanda, lontano dalla risposta). La riga di
lingua viene ripetuta in coda ai risultati di osint_web/osint_cerca. Messaggi finti, nessun modello."""
import pytest

from src import harness_v7 as v7

CTX = ("[Context — current date/time, refreshed each turn; not part of your instructions]\n"
       "Today is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n")
FL = {"ricette", "lingua", "pulisci"}


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


def _p(domanda, nome_strumento, esito='{"results": ["Mountain View, California"]}'):
    m = [{"role": "system", "content": "sys"},
         {"role": "user", "content": CTX + domanda},
         {"role": "assistant", "content": "", "tool_calls": [
             {"id": "c1", "type": "function", "function": {"name": nome_strumento, "arguments": "{}"}}]},
         {"role": "tool", "tool_call_id": "c1", "content": esito}]
    p = {"model": "m", "messages": m,
         "tools": [{"type": "function", "function": {"name": nome_strumento}}], "max_tokens": 8192}
    return v7.trasforma(p, domanda, set(FL))


def _esito(p):
    return next(x for x in p["messages"] if x["role"] == "tool")["content"]


def test_domanda_italiana_riceve_la_riga_in_italiano():
    assert _esito(_p("che via è l'IP 8.8.8.8?", "osint_web")).endswith("\n\n(Rispondi in italiano.)")


def test_domanda_in_inglese_riceve_la_riga_in_inglese():
    assert _esito(_p("what street is the IP 8.8.8.8 in?", "osint_cerca")).endswith("\n\n(Reply in English.)")


def test_gli_altri_strumenti_non_prendono_la_riga():
    esito = '{"count": 12}'
    assert _esito(_p("che via è l'IP 8.8.8.8?", "osint_mappa", esito)) == esito


def test_la_riga_non_si_ripete():
    # il payload rigioca la storia gia' trasformata: il marcatore deve restare uno solo
    p1 = _p("che via è l'IP 8.8.8.8?", "osint_web")
    p2 = v7.trasforma(p1, "che via è l'IP 8.8.8.8?", set(FL))
    esito = _esito(p2)
    assert esito.count("(Rispondi in italiano.") == 1


def test_senza_flag_lingua_non_si_tocca_niente():
    m = [{"role": "system", "content": "sys"}, {"role": "user", "content": CTX + "che via è l'IP 8.8.8.8?"},
         {"role": "assistant", "content": "", "tool_calls": [
             {"id": "c1", "type": "function", "function": {"name": "osint_web", "arguments": "{}"}}]},
         {"role": "tool", "tool_call_id": "c1", "content": '{"results": []}'}]
    p = v7.trasforma({"model": "m", "messages": m, "tools": [], "max_tokens": 8192},
                     "che via è l'IP 8.8.8.8?", {"ricette", "pulisci"})
    assert "(Rispondi in italiano" not in next(x for x in p["messages"] if x["role"] == "tool")["content"]
