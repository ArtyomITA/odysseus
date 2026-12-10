"""REVISORE #1249 b (10 dic): un "2" nudo dopo una risposta che ha un elenco 1-3 e finisce chiedendo una quantita' ("quanti giorni
di storico?") e' la quantita', non la voce 2. "la 2" (con l'articolo) e un elenco che finisce con "quale?" restano scelte."""
import pytest

import src.harness_v7 as v7

ELENCO_E_QUANTITA = ("Posso guardare indietro nel tempo:\n1) Rotte e soste delle navi\n2) Porti toccati\n3) Cambi di bandiera\n\n"
                     "Quanti giorni di storico vuoi vedere?")
ELENCO_E_SCELTA = "Posso guardare indietro nel tempo:\n1) Rotte e soste delle navi\n2) Porti toccati\n3) Cambi di bandiera\n\nQuale preferisci?"


def _m(risposta: str, dom: str):
    return [{"role": "user", "content": "che storico hai delle navi?"}, {"role": "assistant", "content": risposta},
            {"role": "user", "content": dom}]


def test_il_due_nudo_dopo_una_domanda_di_quantita_non_e_la_voce_due():
    righe = v7.righe_storia(_m(ELENCO_E_QUANTITA, "2"), "2")
    assert len(righe) == 1
    assert "answers your last question" in righe[0] and "an amount" in righe[0]
    assert "act on that item" not in righe[0]


@pytest.mark.parametrize("ass", [
    "1) Rotte\n2) Porti\n3) Bandiere\n\nHow many days of history do you want?",
    "1) Rotte\n2) Porti\n3) Bandiere\n\nQuante ore indietro?",
    "1) Rotte\n2) Porti\n3) Bandiere\n\nDimmi quanti giorni.",
])
def test_la_quantita_si_riconosce_in_italiano_e_in_inglese(ass):
    righe = v7.righe_storia(_m(ass, "2"), "2")
    assert len(righe) == 1 and "answers your last question" in righe[0]


@pytest.mark.parametrize("dom", ["la 2", "La 2.", "the 2", "la seconda"])
def test_con_l_articolo_resta_la_scelta_della_voce(dom):
    righe = v7.righe_storia(_m(ELENCO_E_QUANTITA, dom), dom)
    assert len(righe) == 1 and "item 2 of the numbered list" in righe[0] and "answers your last question" not in righe[0]


def test_un_elenco_che_finisce_con_quale_resta_una_scelta_anche_col_due_nudo():
    righe = v7.righe_storia(_m(ELENCO_E_SCELTA, "2"), "2")
    assert len(righe) == 1 and "item 2 of the numbered list" in righe[0]


def test_la_domanda_di_quantita_in_mezzo_non_conta_solo_l_ultima_frase():
    ass = "Quanti giorni di storico vuoi?\n1) Rotte\n2) Porti\n3) Bandiere\n\nQuale preferisci?"
    righe = v7.righe_storia(_m(ass, "2"), "2")
    assert len(righe) == 1 and "item 2 of the numbered list" in righe[0]


def test_senza_elenco_il_due_nudo_non_da_nessuna_riga():
    assert v7.righe_storia(_m("Quanti giorni di storico vuoi vedere?", "2"), "2") == []


def test_solo_la_risposta_dopo_l_ultimo_messaggio_utente_conta():
    m = [{"role": "user", "content": "x"}, {"role": "assistant", "content": ELENCO_E_QUANTITA},
         {"role": "user", "content": "3"}, {"role": "assistant", "content": ELENCO_E_SCELTA}, {"role": "user", "content": "2"}]
    righe = v7.righe_storia(m, "2")
    assert len(righe) == 1 and "item 2 of the numbered list" in righe[0]


def test_il_due_nudo_dopo_una_quantita_vale_anche_con_un_esito_con_id_sopra():
    """REVISORE #1335: sopra c'e' l'esito con gli id (la voce 2 avrebbe un id), ma l'ultima domanda chiede una quantita'."""
    esito = "### registry: osint_sorveglianza {}\n1. Nave 1 (ship:aa11bb)\n2. Nave 2 (ship:aa21bb)\n3. Nave 3 (ship:aa31bb)\n"
    ass = "1) Nave 1\n2) Nave 2\n3) Nave 3\n\nQuanti giorni di storico vuoi vedere?"
    m = [{"role": "user", "content": "che navi ci sono?"},
         {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function",
                                                              "function": {"name": "osint_sorveglianza", "arguments": "{}"}}]},
         {"role": "tool", "tool_call_id": "c1", "content": esito}, {"role": "assistant", "content": ass},
         {"role": "user", "content": "2"}]
    assert v7._risolutore_ordinali(v7.storia_prima(m))(2)[1] == "ship:aa21bb"  # senza la regola, la riga avrebbe dato l'id
    righe = v7.righe_storia(m, "2")
    assert len(righe) == 1 and "answers your last question" in righe[0] and "ship:aa21bb" not in righe[0]
    # con l'articolo e' ancora la scelta, con il suo id
    righe = v7.righe_storia(m[:-1] + [{"role": "user", "content": "la 2"}], "la 2")
    assert len(righe) == 1 and "ship:aa21bb" in righe[0]