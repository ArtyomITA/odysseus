"""M9 (VERIFICA D1 dal vivo #1519, REVISORE #1522): la domanda dell'utente a fine giro, sulla lista VERA di stream_agent_loop.

Li' il blocco di data/ora e' un messaggio utente a se' (user_time.current_datetime_context_message), prima della domanda, senza il
"\\n\\n\\n\\n" che c'e' solo dopo che llm_core ha unito i messaggi utente di fila. domanda_del_turno prendeva il blocco (testo
inglese) per la domanda: lingua "en", rete_intorno usciva subito, rete_rischio scriveva in inglese su domanda italiana,
frase_scelta_elenco non trovava l'ordinale. I test di prima usavano il blocco unito alla domanda: la forma che il loop non ha.
Nessun modello, nessuna rete."""
import json

import pytest

from src import harness_v7 as v7
from src.user_time import current_datetime_context_message

FL = {"ricette", "strumenti", "storia", "intorno", "rischio", "vista", "rete_rischio", "rete_intorno"}
BASI = {"n": 1, "cosa": "basi militari: 2 entro 50 km, la piu' vicina \"Catania\" a 0.7 km", "fonte": "ShadowBroker", "quando": "adesso"}
TABELLA = ("**Cosa succede a Catania (raggio 50 km)**\n\n| Numero | Cosa | Fonte | Quando |\n|---|---|---|---|\n"
           "| **1** | Basi militari: 2 entro 50 km | ShadowBroker | adesso |\n\n"
           "Vuoi esaminare una voce specifica? Dimmi il numero (es. \"la 1\", \"la prima\").")
CATANIA = {
    "luogo": "Catania", "centro": "37.502,15.087", "raggio_km": 50.0, "elenco": [BASI],
    "niente_entro": ["allerte meteo", "terremoti", "conflitto (liveuamap)", "notizie", "telecamere"],
    "mancano": ["allarmi aerei", "segnalazioni", "disturbi GPS", "incendi"],
    "da_dire": "Controllato, niente entro 50 km: allerte meteo, terremoti, conflitto (liveuamap), notizie, telecamere. NON "
               "controllabile ora, la fonte non da' dati (non vuol dire che non ci sia niente): allarmi aerei, segnalazioni, "
               "disturbi GPS, incendi.",
}
RISP_CATANIA = """**Cosa succede a Catania (raggio 50 km)**

| Numero | Cosa | Fonte | Quando |
|--------|------|-------|---------|
| **1** | Basi militari: 2 entro 50 km | ShadowBroker | adesso |

**Cosa manca:**
- Allarmi aerei
- Segnalazioni
- Disturbi GPS
- Incendi

**Niente entro 50 km:** allerte meteo, terremoti, conflitto (liveuamap), notizie, telecamere. Non è possibile controllare ora.

Quale numero vuoi esaminare?"""
RISP_RISCHIO = ("1. **15.55°, 48.52°** – rischio 0.2873\n\nIl sistema segue solo le prime 10 delle 500 regioni tracciate; "
                "restano 486 regioni non mostrate.\n\nVuoi che le dettagli?")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


def _chiamata(nome):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": nome, "arguments": "{}"}}]}


def _tool(nome, esito):
    return {"role": "tool", "tool_call_id": "c1", "content": f"### registry: {nome} {{}}\n" + json.dumps(esito, ensure_ascii=False, indent=1)}


def _con_blocco(prima, dom):
    """La lista di stream_agent_loop: la storia, il blocco di data come messaggio a se', la domanda."""
    return [{"role": "system", "content": "s"}, *prima, current_datetime_context_message(), {"role": "user", "content": dom}]


def _giro(dom, nome, esito):
    """Il turno in corso a fine giro: blocco di data, domanda, chiamata, esito."""
    return _con_blocco([], dom) + [_chiamata(nome), _tool(nome, esito)]


def _classifica(left_out=490, shown=10):
    return {"azione": "classifica", "leggi_cosi": "x",
            "top": {"alerts": [{"region": "15.55,48.52", "risk": 0.2873}] * shown, "left_out": left_out, "offset": 0, "shown": shown}}


def _dopo_elenco(dom):
    return _con_blocco([{"role": "user", "content": "che sta succedendo a Catania?"}, _chiamata("osint_intorno"),
                        _tool("osint_intorno", CATANIA), {"role": "assistant", "content": TABELLA}], dom)


# ── domanda_giro ────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_il_blocco_di_data_a_parte_non_e_la_domanda():
    m = _con_blocco([], "che sta succedendo a Catania?")
    assert "\n\n\n\n" not in m[1]["content"] and m[1]["content"].startswith("[Context")  # la forma vera: nessun separatore
    d = v7.domanda_giro(m, "che sta succedendo a Catania?")
    assert d == "che sta succedendo a Catania?" and v7.lingua(d) == "it"


def test_senza_la_domanda_del_loop_o_con_la_forma_unita_vale_domanda_del_turno():
    unita = [{"role": "system", "content": "s"},
             {"role": "user", "content": current_datetime_context_message()["content"] + "\n\n\n\n" + "e le altre?"}]
    assert v7.domanda_giro(unita, "") == v7.domanda_del_turno(unita) == "e le altre?"
    assert v7.domanda_giro(unita, unita[1]["content"]) == "e le altre?"  # la domanda del loop e' lei il blocco: non vale
    assert v7.domanda_giro([], "") == ""


def test_la_domanda_del_loop_perde_la_confine_e_gli_allegati():
    m = _con_blocco([], "la 2")
    assert v7.domanda_giro(m, v7.CONFINE + "la 2") == "la 2"
    assert v7.domanda_giro(m, "la 2\n\n[Attached file: x.pdf]") == "la 2"


# ── le due reti, sulla lista vera ───────────────────────────────────────────────────────────────────────────────────────
def test_rete_intorno_dal_vivo_su_domanda_italiana_dice_le_frasi_del_codice():
    dom = "che sta succedendo a Catania?"
    m = _giro(dom, "osint_intorno", CATANIA)
    out = v7.rete_esiti(m, v7.domanda_giro(m, dom), RISP_CATANIA, FL)
    assert CATANIA["da_dire"] in out and "Cosa manca" not in out and "Non è possibile controllare" not in out
    assert "| **1** | Basi militari: 2 entro 50 km" in out  # la voce resta
    assert out.rstrip().endswith("Quale numero vuoi esaminare?")


def test_rete_rischio_dal_vivo_su_domanda_italiana_scrive_in_italiano_col_numero_vero():
    dom = "quali sono le regioni più a rischio adesso?"
    m = _giro(dom, "osint_rischio", _classifica())
    out = v7.rete_esiti(m, v7.domanda_giro(m, dom), RISP_RISCHIO, FL)
    assert "altre 490 regioni restano fuori: chiedimi le altre per vederle." in out
    assert "I read" not in out and "486" not in out
    assert out.rstrip().endswith("Vuoi che le dettagli?") and "1. **15.55°, 48.52°**" in out


def test_rete_rischio_dal_vivo_su_domanda_inglese_resta_in_inglese():
    dom = "which regions are at the highest risk right now?"
    m = _giro(dom, "osint_rischio", _classifica())
    out = v7.rete_esiti(m, v7.domanda_giro(m, dom), "1. 15.55,48.52 - risk 0.2873\n\nWant more detail?", FL)
    assert "I read the top 10" in out and "490 more are left out" in out


# ── la frase del codice, sulla lista vera ───────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dom,inizio", [("la 2", "La voce 2 non c'e' nell'ultima lista, che mostra solo la voce 1."),
                                        ("e la prima?", "La voce 1 non ha un punto sulla mappa"),
                                        ("the second one", "Item 2 is not in the last list")])
def test_frase_scelta_elenco_dal_vivo(dom, inizio):
    m = _dopo_elenco(dom)
    assert v7.frase_scelta_elenco(m, v7.domanda_giro(m, dom), FL).startswith(inizio)


def test_serve_obbligo_dal_vivo_non_rilancia_se_la_risposta_e_la_frase_del_codice():
    dom = "Mostrami la prima"
    m = _dopo_elenco(dom)
    frase = v7.frase_scelta_elenco(m, v7.domanda_giro(m, dom), FL)
    assert frase and v7.serve_obbligo(dom, frase, esteso=True, messaggi=m, fl=FL) is False
    assert v7.serve_obbligo(dom, frase, esteso=True, messaggi=None, fl=FL) is True  # senza la storia, la regola di prima


# ── gli aggiganci in agent_loop ─────────────────────────────────────────────────────────────────────────────────────────
def test_agent_loop_passa_la_domanda_del_loop_non_domanda_del_turno_sulla_lista():
    import pathlib
    src = (pathlib.Path(__file__).resolve().parent.parent / "src" / "agent_loop.py").read_text(encoding="utf-8")
    assert "_harness_v7.domanda_del_turno(" not in src  # la lista del loop ha il blocco di data a parte
    assert "_harness_v7.frase_scelta_elenco(messages, _harness_v7.domanda_giro(messages, _last_user), _v7_fl)" in src
    assert "_harness_v7.rete_esiti(messages, _harness_v7.domanda_giro(messages, _last_user), full_response, _v7_fl)" in src
