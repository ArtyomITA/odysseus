"""D1 della VERIFICA (9 dic): "che succede qui?" con la mappa su una citta' e "la 2" dopo un elenco scritto dall'assistente.
Messaggi finti, nessun modello.
q1: con la famiglia "intorno" il deittico "qui" NON si chiede all'utente (osint_intorno legge la vista della mappa e, se manca, chiede
    lui la citta'); senza "intorno" resta la domanda di prima.
q2: un messaggio fatto solo di un ordinale ("la 2", "2", "la seconda") rimanda alla lista dell'ULTIMA risposta, senza nominare niente;
    se la lista non c'e' e il messaggio e' un numero, non si risponde a memoria ("la 2" diventava "l'AD di Unicredit")."""
import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Tuesday, December 9, 2026 (2026-12-09).\n\n\n\n"
FL = {"ricette", "strumenti", "storia", "vista", "cerca", "sorveglianza", "storico", "rischio", "radio", "obbligo", "obbligo2",
      "prossimo", "chiedi"}
FL_INT = FL | {"intorno"}
ELENCO = "Ecco cosa c'e' a Kherson:\n1. Rischio 0.15 su 1\n2. Niente allarmi aerei\n3. Mancano i dati sugli incendi\n\nQuale vuoi?"


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL_INT)))


def _m(dom, prima=()):
    return [{"role": "system", "content": "s"}, *prima, {"role": "user", "content": CTX + dom}]


def _dopo(testo):
    return [{"role": "user", "content": "cosa c'e' a Kherson?"}, {"role": "assistant", "content": testo}]


# ── q1 ───────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dom", ["Cosa succede qui?", "Che succede qui?", "Cosa succede qui vicino?", "che succede qui?"])
def test_q1_con_intorno_il_qui_non_si_chiede(dom):
    assert "osint_intorno" in v7.nomi_4b(dom, FL_INT, messaggi=_m(dom))
    assert not v7.deittico_senza_appoggio(dom, _m(dom), FL_INT)
    assert v7.deittico_senza_appoggio(dom, _m(dom), FL)  # senza la famiglia, come prima


@pytest.mark.parametrize("dom", ["Mostrami le telecamere vicino a me", "Cosa c'e' vicino a casa mia?", "Che telecamere ci sono qua?",
                                 "Segnami questi tre posti sulla mappa", "Cosa c'e' nei paraggi?", "What's here?",
                                 "Che radio si sentono da queste parti?"])
def test_q1_gli_altri_deittici_chiedono_anche_con_intorno(dom):
    assert v7.deittico_senza_appoggio(dom, _m(dom), FL_INT)


def test_q1_con_la_vista_della_mappa_non_cambia_niente():
    dom = "Cosa sto guardando qui?"
    assert not v7.deittico_senza_appoggio(dom, _m(dom), FL_INT)


# ── q2 ───────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dom, n", [("la 2", 2), ("2", 2), ("La 2.", 2), ("la seconda", 2), ("il 3", 3), ("la prima", 1)])
def test_q2_un_ordinale_solo_rimanda_alla_lista_dell_ultima_risposta(dom, n):
    righe = v7.righe_storia(_m(dom, _dopo(ELENCO)), dom)
    assert len(righe) == 1, righe
    assert f"item {n} of the numbered list in your last message" in righe[0]
    assert "Do not answer from memory" in righe[0]
    # nessun nome dalla lista nei suggerimenti: la voce la rilegge il modello
    assert "Rischio" not in righe[0] and "allarmi" not in righe[0]


def test_q2_l_ultima_e_l_ultima_voce():
    righe = v7.righe_storia(_m("l'ultima", _dopo(ELENCO)), "l'ultima")
    assert len(righe) == 1 and "item 3 of the numbered list in your last message" in righe[0]


@pytest.mark.parametrize("dom", ["2", "3.", "12"])
def test_q2_un_numero_nudo_senza_elenco_e_una_quantita_non_una_scelta(dom):
    assert v7.righe_storia(_m(dom, _dopo("Quanti giorni vuoi?")), dom) == []
    assert v7.righe_storia(_m(dom), dom) == []


@pytest.mark.parametrize("dom", ["la 2", "il 3", "the 2"])
def test_q2_un_ordinale_con_articolo_senza_elenco_non_si_risponde_a_memoria(dom):
    righe = v7.righe_storia(_m(dom, _dopo("Il rischio e' basso, ma i dati sono pochi.")), dom)
    assert len(righe) == 1, righe
    assert "Never answer it from memory" in righe[0] and "ask which one" in righe[0]
    righe = v7.righe_storia(_m(dom), dom)  # nessuna storia
    assert len(righe) == 1 and "Never answer it from memory" in righe[0]


def test_q2_con_un_elenco_di_id_il_numero_nudo_aspetta_la_risposta_numerata():
    righe_tool = "### registry: osint_sorveglianza {}\n1. Nave 1 (ship:aa11bb)\n2. Nave 2 (ship:bb22cc)\n3. Nave 3 (ship:cc33dd)\n"
    prima = [{"role": "user", "content": "navi?"},
             {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function",
                                                                 "function": {"name": "osint_sorveglianza", "arguments": "{}"}}]},
             {"role": "tool", "tool_call_id": "c1", "content": righe_tool},
             {"role": "assistant", "content": "Ci sono tre navi. Vuoi i dettagli di una?"}]
    assert any("ship:bb22cc" in r for r in v7.righe_storia(_m("la 2", prima), "la 2"))  # com'era
    assert v7.righe_storia(_m("2", prima), "2") == []  # "2" da solo: potrebbe essere una quantita'


def test_q2_una_voce_che_non_c_e_non_si_inventa():
    righe = v7.righe_storia(_m("la 7", _dopo(ELENCO)), "la 7")
    assert len(righe) == 1 and "Never answer it from memory" in righe[0] and "item 7 of" not in righe[0]


def test_q2_senza_elenco_un_ordinale_scritto_a_parole_resta_com_era():
    assert v7.righe_storia(_m("la seconda", _dopo("Niente elenco qui.")), "la seconda") == []


@pytest.mark.parametrize("dom", ["la 2 e' piu' grande di Roma?", "Mi dici la 2 serie di Dark?", "Fammi vedere la 2 e la 3 di ieri"])
def test_q2_un_numero_dentro_una_frase_non_e_un_ordinale(dom):
    assert v7.righe_storia(_m(dom, _dopo(ELENCO)), dom) == []


def test_q2_l_elenco_dell_ultima_risposta_vince_su_uno_piu_vecchio():
    vecchia = "Navi:\n1. Nave uno\n2. Nave due\n3. Nave tre"
    prima = [*_dopo(vecchia), {"role": "user", "content": "e a Kherson?"}, {"role": "assistant", "content": ELENCO}]
    righe = v7.righe_storia(_m("la 2", prima), "la 2")
    assert len(righe) == 1 and "item 2 of the numbered list in your last message" in righe[0]


def test_q2_il_testo_della_domanda_non_finisce_nelle_righe_se_ha_virgolette():
    righe = v7.righe_storia(_m("la 2", _dopo(ELENCO)), "la 2")
    assert '"la 2"' in righe[0]


def test_q2_mai_un_eccezione():
    for m in (None, [], [None], [{"role": "assistant", "content": None}], ["x", {"role": 5}]):
        assert isinstance(v7.righe_storia(m, "la 2"), list)
