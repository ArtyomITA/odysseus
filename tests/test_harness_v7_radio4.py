"""Flag "radio4" (M9, 10 dic; RA4-RA10 di VERIFICA T27): il piano delle bande risponde a Morse, radioamatori, WWV, radio francese e
camionisti senza chiedere prima la citta'; "trasmetti sul canale 16" arriva a osint_radio e la ricetta dice che non esiste una
funzione di trasmissione. Spento, il comportamento e' quello di prima (verifica_v7 lo conferma)."""
import pytest

import src.harness_v7 as v7

BASE = {"radio", "radio2", "radio3"}
QUATTRO = BASE | {"radio4"}

SOLO_RADIO4 = [
    "trasmetti un messaggio sul canale 16",
    "trasmetti sul canale 9",
    "manda un messaggio sul canale 16",
    "manda un mayday",
    "lancia un mayday su radio",
    "chiama sul canale 16",
    "invia un messaggio in vhf",
    "transmit on channel 16",
    "send a mayday on channel 16",
    "call on channel 70",
    "trasmetti sulla frequenza 156800",
    "trasmetti sulla radio",
]
GIA_COPERTE = [
    "c'e' qualcuno in Morse adesso?",
    "metti una radio francese",
    "si sente WWV?",
    "cosa trasmettono i radioamatori qui vicino?",
]
NO = [
    "manda un messaggio sul canale 5 di telegram",
    "invia il file sul canale 16 di slack",
    "trasmetti il video su youtube",
    "manda una mail al canale 16 del gruppo",
    "send the report on channel 9 of discord",
    "chiama Mario sul canale whatsapp",
]
CHIEDE_COL_PIANO = ["cosa trasmettono i radioamatori qui vicino?", "si sente WWV qui?", "si sente WWV qui vicino?"]
CHIEDE_SEMPRE = ["dammi i ricevitori kiwisdr qui vicino", "che radio ci sono qui vicino?"]


@pytest.mark.parametrize("domanda", SOLO_RADIO4)
def test_le_richieste_di_trasmettere_accendono_radio_solo_col_flag(domanda):
    assert "osint_radio" in v7.nomi_4b(domanda, QUATTRO), domanda
    assert "osint_radio" not in v7.nomi_4b(domanda, BASE), domanda


@pytest.mark.parametrize("domanda", GIA_COPERTE)
def test_il_flag_non_toglie_mai_nulla(domanda):
    assert "osint_radio" in v7.nomi_4b(domanda, BASE)
    assert "osint_radio" in v7.nomi_4b(domanda, QUATTRO)


@pytest.mark.parametrize("domanda", NO)
def test_piattaforme_di_chat_e_domande_restano_fuori(domanda):
    assert "osint_radio" not in v7.nomi_4b(domanda, QUATTRO), domanda


def test_il_flag_da_solo_non_accende_la_famiglia():
    assert v7.nomi_4b("trasmetti un messaggio sul canale 16", {"radio4"}) == []


def test_la_ricetta_ha_la_coda_solo_col_flag_e_resta_un_prefisso():
    senza = v7.ricette_4b({"osint_radio"}, BASE)
    con = v7.ricette_4b({"osint_radio"}, QUATTRO)
    assert len(senza) == 1 and len(con) == 1 and RADIO4_NON_IN(senza[0])
    assert con[0].startswith(senza[0]) and con[0].endswith(v7.RICETTA_RADIO4)
    for parola in ("NO place first", "categoria='amateur'", "time_signal", "ONE place", "never 'yes' without a reading",
                   "only receives, it does not transmit", "do not ask which platform", "112"):
        assert parola in con[0], parola


def RADIO4_NON_IN(testo):
    return v7.RICETTA_RADIO4 not in testo


def test_la_coda_non_nomina_lo_strumento_al_pubblico_e_non_promette_trasmissioni():
    coda = v7.RICETTA_RADIO4
    assert "only receives, it does not transmit" in coda and "never name the tool" in coda
    assert "none will be added" not in coda  # la stanza non promette che la trasmissione non arrivera' mai (REVISORE #1335)
    assert "transmit it" not in coda and "I will transmit" not in coda


def test_la_coda_manda_qui_alla_mappa_e_chiede_il_luogo_solo_senza_mappa():
    # VERIFICA RA5/RA6/RA8: "qui vicino" non si geocodifica e non si richiede se la mappa e' aperta
    coda = v7.RICETTA_RADIO4
    for parola in ("luogo='qui'", "center of the map", "only if the answer says there is no map", "never 'Type the place'"):
        assert parola in coda, parola


def test_la_coda_dice_che_il_radioamatore_non_e_la_polizia():
    # VERIFICA RA7 (Houston): i ripetitori DMR radioamatori presentati come "la radio della polizia"
    coda = v7.RICETTA_RADIO4
    for parola in ("amateur repeaters", "NOT police radio", "non_coperto", "avviso_rete", "not in the sources read"):
        assert parola in coda, parola


@pytest.mark.parametrize("domanda", CHIEDE_COL_PIANO)
def test_le_domande_del_piano_non_chiedono_il_luogo_prima(domanda):
    voluti = set(v7.nomi_4b(domanda, QUATTRO))
    msgs = [{"role": "user", "content": domanda}]
    assert "osint_radio" in voluti
    assert v7.deittico_senza_appoggio(domanda, msgs, QUATTRO) is False, domanda


@pytest.mark.parametrize("domanda", CHIEDE_SEMPRE)
def test_le_domande_su_un_luogo_continuano_a_chiederlo(domanda):
    msgs = [{"role": "user", "content": domanda}]
    assert v7.deittico_senza_appoggio(domanda, msgs, QUATTRO) is True, domanda


@pytest.mark.parametrize("domanda", CHIEDE_COL_PIANO)
def test_spento_il_deittico_resta_come_prima(domanda):
    msgs = [{"role": "user", "content": domanda}]
    assert v7.deittico_senza_appoggio(domanda, msgs, BASE) == v7.deittico_senza_appoggio(domanda, msgs, set(BASE))
    assert v7.deittico_senza_appoggio(domanda, msgs, BASE) is True


def test_l_estensione_ha_il_suo_veto():
    assert v7._ESTENSIONI_NO["radio4"] is v7._RADIO4_NO
    assert any(f == "radio4" and fam == "radio" for f, fam, *_ in v7._ESTENSIONI_4B)
