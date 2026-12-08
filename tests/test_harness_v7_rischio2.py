"""LOTTO 1c, flag "rischio2": il lessico di osint_rischio si allarga a mappa, affidabilita', congela, etichetta.

Spento, il comportamento e' quello di prima (verifica_v7 lo conferma sul banco); acceso, la ricetta ha la sua coda e il _NO della
famiglia vale anche per le parole nuove.
"""
import pytest

import src.harness_v7 as v7

BASE = {"rischio"}
DUE = {"rischio", "rischio2"}

SI_NUOVI = [
    "Fammi vedere la mappa del rischio",
    "mostrami la heatmap del rischio nel mondo",
    "dammi la risk heatmap",
    "la mappa di calore del rischio geopolitico",
    "Quanto è affidabile il modello di rischio?",
    "quanto ci azzecca il rischio calcolato dal vostro modello",
    "il modello di rischio ha mai sbagliato?",
    "How reliable is the risk model?",
    "what is the track record of the risk score",
    "congela la settimana del rischio",
    "freeze this week's risk snapshot",
    "etichetta la regione 35.69,51.39 come falso allarme nel rischio",
    "label that region as a false alarm",
]
# frasi che non devono accendere osint_rischio nemmeno con il flag nuovo
NO = [
    "quanto è affidabile questo modello?",
    "how accurate is the model you are running?",
    "congela la settimana prossima il frigo",
    "etichetta il barattolo della marmellata",
    "label the axes of the chart",
    "la mappa del rischio sismico in Italia",
    "mappa del rischio idrogeologico della Liguria",
    "quanto ci azzecca il meteo?",
    "freeze the pizza dough",
    "la mappa di Roma",
]


@pytest.mark.parametrize("domanda", SI_NUOVI)
def test_le_frasi_nuove_accendono_rischio_solo_col_flag(domanda):
    assert "osint_rischio" in v7.nomi_4b(domanda, DUE)
    # spento: solo se la frase e' gia' coperta dal lessico di prima; il flag non toglie mai nulla
    assert set(v7.nomi_4b(domanda, BASE)) <= set(v7.nomi_4b(domanda, DUE))


@pytest.mark.parametrize("domanda", NO)
def test_le_frasi_estranee_restano_fuori(domanda):
    assert "osint_rischio" not in v7.nomi_4b(domanda, DUE), domanda


def test_senza_il_flag_dei_nuovi_il_lessico_e_quello_di_prima():
    nuove = [d for d in SI_NUOVI if not v7._RISCHIO.search(d)]
    assert nuove  # ce ne sono, e senza flag non entrano
    for d in nuove:
        assert "osint_rischio" not in v7.nomi_4b(d, BASE), d


def test_il_flag_da_solo_non_accende_la_famiglia():
    assert v7.nomi_4b("fammi vedere la mappa del rischio", {"rischio2"}) == []


def test_la_ricetta_ha_la_coda_solo_col_flag_e_resta_un_prefisso():
    senza = v7.ricette_4b({"osint_rischio"}, BASE)
    con = v7.ricette_4b({"osint_rischio"}, DUE)
    assert senza == [v7.RICETTA_RISCHIO]
    assert len(con) == 1 and con[0].startswith(v7.RICETTA_RISCHIO) and con[0].endswith(v7.RICETTA_RISCHIO2)
    for parola in ("azione='mappa'", "azione='affidabilita'", "congela", "etichetta", "user approves"):
        assert parola in con[0]
    assert v7.ricette_4b(set(), DUE) == []
    assert "\n" not in con[0] and len(v7.RICETTA_RISCHIO2) < 900


def test_le_altre_famiglie_non_cambiano_col_flag():
    a =v7.ricette_4b({"osint_radio", "osint_sar"}, {"radio", "sar"})
    b = v7.ricette_4b({"osint_radio", "osint_sar"}, {"radio", "sar", "rischio2"})
    assert a == b == [v7.RICETTA_RADIO, v7.RICETTA_SAR]


def test_nello_schema_ci_sono_i_valori_nuovi_e_la_descrizione_e_corta():
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS
    s = next(x for x in OSINT_TOOL_SCHEMAS if v7._nome(x) == "osint_rischio")
    fn = s.get("function", s)
    enum = fn["parameters"]["properties"]["azione"]["enum"]
    assert {"classifica", "dossier", "ricalcola", "mappa", "affidabilita", "congela", "etichetta"} == set(enum)
    assert len(enum) <= 8 and len(fn["description"]) < 900
    assert {"settimana", "giudizio", "note", "regione", "quante"} <= set(fn["parameters"]["properties"])
    assert fn["parameters"]["properties"]["giudizio"]["enum"] == ["escalation", "falso_allarme", "innocuo"]
