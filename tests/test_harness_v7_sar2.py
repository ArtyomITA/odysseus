"""LOTTO 1c, flag "sar2": osint_sar entra anche quando la domanda porta un id di anomalia radar (sar_<solver>_<hex>).

Spento, il comportamento e' quello di prima (verifica_v7 lo conferma sul banco); acceso, la ricetta ha la sua coda e il _NO della
famiglia vale anche per le parole nuove.
"""
import pytest

import src.harness_v7 as v7

BASE = {"sar"}
DUE = {"sar", "sar2"}

# frasi che entrano solo grazie a sar2: l'id dell'elenco incollato nella domanda
SOLO_SAR2 = [
    "apri sar_opera_disp_00000000000000ab",
    "dammi la scheda di sar_opera_disp_0123456789abcdef",
    "segna sulla mappa sar_opera_disp_0000000000000001",
    "pin sar_dswx_hls_00ff00ff00ff00ff on the map",
]
# frasi gia' coperte da _SAR: sar2 non le toglie
GIA_COPERTE = [
    "Dammi i dettagli dell'anomalia radar sar_opera_disp_0123456789abcdef",
    "mostrami la scheda dell'anomalia SAR numero 2",
    "segna sulla mappa l'anomalia radar numero 3",
    "show me the detail of that SAR anomaly",
    "pin the radar anomaly on the map",
]
# frasi che non devono accendere osint_sar nemmeno con il flag nuovo
NO = [
    "segna sulla mappa il ristorante",
    "dettagli dell'anomalia nel mio codice",
    "pin the location of the hotel",
    "scheda dell'anomalia del bilancio",
    "ricerca e soccorso SAR dettagli della missione",
    "mark the anomaly in the chart",
    "dettagli del radar meteo",
    "SAR 150 euro",
    "il file sar_report.txt e' vuoto",
    "sar_ok",
]


@pytest.mark.parametrize("domanda", SOLO_SAR2)
def test_l_id_dell_elenco_accende_sar_solo_col_flag(domanda):
    assert "osint_sar" in v7.nomi_4b(domanda, DUE), domanda
    assert "osint_sar" not in v7.nomi_4b(domanda, BASE), domanda


@pytest.mark.parametrize("domanda", GIA_COPERTE)
def test_il_flag_non_toglie_mai_nulla(domanda):
    assert "osint_sar" in v7.nomi_4b(domanda, BASE)
    assert "osint_sar" in v7.nomi_4b(domanda, DUE)


@pytest.mark.parametrize("domanda", NO)
def test_le_frasi_estranee_restano_fuori(domanda):
    assert "osint_sar" not in v7.nomi_4b(domanda, DUE), domanda


def test_il_flag_da_solo_non_accende_la_famiglia():
    assert v7.nomi_4b("apri sar_opera_disp_00000000000000ab", {"sar2"}) == []


def test_il_no_della_famiglia_vale_anche_per_il_lessico_nuovo():
    # "soccorso" e' nelle _NO di sar: un id che compare in una frase di soccorso non accende il radar
    assert "osint_sar" not in v7.nomi_4b("soccorso: apri sar_opera_disp_00000000000000ab", DUE)


def test_la_ricetta_ha_la_coda_solo_col_flag_e_resta_un_prefisso():
    senza = v7.ricette_4b({"osint_sar"}, BASE)
    con = v7.ricette_4b({"osint_sar"}, DUE)
    assert senza == [v7.RICETTA_SAR]
    assert len(con) == 1 and con[0].startswith(v7.RICETTA_SAR) and con[0].endswith(v7.RICETTA_SAR2)
    for parola in ("id=that id", "segna=true", "Never invent", "never why"):
        assert parola in con[0]
    assert v7.ricette_4b(set(), DUE) == []
    assert "\n" not in con[0] and len(v7.RICETTA_SAR2) < 900


def test_le_altre_famiglie_non_cambiano_col_flag():
    a = v7.ricette_4b({"osint_radio", "osint_rischio"}, {"radio", "rischio"})
    b = v7.ricette_4b({"osint_radio", "osint_rischio"}, {"radio", "rischio", "sar2"})
    assert a == b == [v7.RICETTA_RISCHIO, v7.RICETTA_RADIO]


def test_rischio2_e_sar2_insieme_non_si_mescolano():
    tutti = {"rischio", "rischio2", "sar", "sar2"}
    r = v7.ricette_4b({"osint_rischio", "osint_sar"}, tutti)
    assert r == [v7.RICETTA_RISCHIO + v7.RICETTA_RISCHIO2, v7.RICETTA_SAR + v7.RICETTA_SAR2]


def test_nello_schema_ci_sono_id_e_segna_e_l_elenco_delle_azioni_non_cresce():
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS
    s = next(x for x in OSINT_TOOL_SCHEMAS if v7._nome(x) == "osint_sar")
    fn = s.get("function", s)
    props = fn["parameters"]["properties"]
    assert {"id", "segna"} <= set(props)
    assert props["segna"]["type"] == "boolean"
    assert len(props["azione"]["enum"]) <= 9 and "anomalie" in props["azione"]["enum"]
    assert len(fn["description"]) < 900
