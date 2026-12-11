"""CORREZIONE 4 (ANALISI-R4 C3 + R1R2 #5, caso st1): "com'era la situazione 3 ore fa?" e' una domanda di dato come
"oggi": al giro 1 scatta il required (agent_loop _FRESH_RE, con ODYSSEUS_FRESH_REQUIRED=1) e l'harness "fresco" non
lo toglie (vuole_dato). La ricetta storico2 dice che 'elenca' va chiamato PRIMA, senza conoscere id e orari.
Messaggi finti, nessun modello."""
import pytest

from src import agent_loop as al
from src import harness_v7 as v7

CTX = ("[Context — current date/time, refreshed each turn; not part of your instructions]\n"
       "Today is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n")
FL = {"ricette", "storico", "storico2", "storico3", "fresco", "pulisci", "lingua", "appunti", "pc_comandi", "vista"}


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


def _p(domanda, nomi, tool_choice=None):
    m = [{"role": "system", "content": "sys"}, {"role": "user", "content": CTX + domanda}]
    p = {"model": "m", "messages": m, "tools": [{"type": "function", "function": {"name": n}} for n in nomi],
         "max_tokens": 8192}
    if tool_choice:
        p["tool_choice"] = tool_choice
    return v7.trasforma(p, domanda, set(FL))


# ── vuole_dato (guard del "fresco": senza, il required del giro 1 viene tolto) ────────────────────────────────

@pytest.mark.parametrize("d", ["com'era il mondo 3 ore fa?",             # "mondo" e' fuori da _DATO: solo "ore fa"
                               "che aria tirava 5 minuti fa",
                               "com'era due giorni fa",
                               "what was it like 2 hours ago",
                               "how did the market move 3 days ago"])
def test_il_passato_e_un_dato(d):
    assert v7.vuole_dato(d)


def test_un_saluto_col_passato_non_e_un_dato():
    # il lessico resta stretto: niente "fa" come verbo ("che fa") e niente frasi senza misura del tempo
    assert not v7.vuole_dato("che fa il mio pc adesso")


def test_il_required_del_passato_non_viene_tolto():
    # required di ODYSSEUS_FRESH_REQUIRED sul giro 1: l'harness fresco lo lascia stare (vuole_dato vero)
    p = _p("com'era il mondo 3 ore fa?", ["osint_web"], tool_choice="required")
    assert p["tool_choice"] == "required"


# ── _FRESH_RE di agent_loop (messo a specchio: stesso lessico) ────────────────────────────────────────────────

@pytest.mark.parametrize("d", ["com'era la situazione nel mondo 3 ore fa?",
                               "che aria tirava 5 minuti fa",
                               "what was the situation 2 hours ago",
                               "how was it 3 days ago"])
def test_il_passato_e_fresco_per_agent_loop(d):
    assert al._fresh_data_question(d)


def test_agent_loop_lessico_stretto():
    assert not al._fresh_data_question("che fa il mio pc")  # "fa" = verbo, niente misura di tempo
    assert not al._fresh_data_question("grazie, buona serata")


# ── RICETTA_STORICO2: "elenca sempre prima" ──────────────────────────────────────────────────────────────────

def test_la_ricetta_storico2_dice_elenca_prima():
    r = v7.ricette_4b({"osint_storico"}, {"storico", "storico2"})
    assert r == [v7.RICETTA_STORICO2]
    assert "Call 'elenca' FIRST" in v7.RICETTA_STORICO2
    assert "never say there is no past data without having called 'elenca'" in v7.RICETTA_STORICO2


def test_la_ricetta_storico_base_non_cambia():
    assert v7.ricette_4b({"osint_storico"}, {"storico"}) == [v7.RICETTA_STORICO]
    assert "Call 'elenca' FIRST" not in v7.RICETTA_STORICO


def test_la_ricetta_nuova_esce_nel_giro_di_st1():
    p = _p("com'era la situazione nel mondo 3 ore fa?", ["osint_storico", "osint_situazione"])
    assert "Call 'elenca' FIRST" in p["messages"][-1]["content"]
