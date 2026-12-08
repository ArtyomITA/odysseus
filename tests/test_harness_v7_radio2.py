"""LOTTO 1c, flag "radio2": osint_radio entra anche per "quante antenne / ricevitori / nodi ci sono intorno a X" (azione totali).

Spento, il comportamento e' quello di prima (verifica_v7 lo conferma sul banco); acceso, la ricetta ha la sua coda e restano fuori
le antenne della TV, della telefonia, del wifi e degli impianti (_RADIO2_NO), oltre al _NO della famiglia.
"""
import pytest

import src.harness_v7 as v7

BASE = {"radio"}
DUE = {"radio", "radio2"}

# frasi che entrano solo grazie a radio2
SOLO_RADIO2 = [
    "quante antenne ci sono a Roma?",
    "quante antenne radio ci sono vicino a Milano",
    "quanti ricevitori ci sono intorno a Torino",
    "quanti nodi meshtastic ci sono a Firenze",
    "quanti nodi mesh ci sono in zona",
    "quante stazioni radio satnogs ci sono in Italia",
    "quanti radioamatori ci sono a Napoli",
    "ci sono antenne sdr a Roma?",
    "le antenne lora attorno a Bologna",
    "chi sta trasmettendo qui intorno?",
    "chi trasmette nei dintorni di Genova",
    "who is transmitting near Rome",
    "how many antennas are there around Paris",
    "how many receivers near Berlin",
    "how many mesh nodes in London",
    "how many ham radio operators near Madrid",
    "c'e' attivita' radio intorno a Pisa?",
    "segnali radio vicino a Verona",
    "e l'aprs a Roma?",
    "js8call vicino a Bari",
    "psk reporter intorno a Lecce",
    "tinygs in Sicilia",
    "numero di nodi lora a Padova",
    "meshtastic quanti nodi a Trieste",
]
# frasi gia' coperte dal lessico di base: il flag non le toglie
GIA_COPERTE = [
    "ricevitori kiwisdr vicino a Roma",
    "scanner radio della polizia a Milano",
    "messaggi acars del volo AZ123",
    "frequenze della polizia a Torino",
]
# frasi che non devono accendere osint_radio nemmeno con il flag nuovo
NO = [
    "quante antenne 5G ci sono a Roma",
    "quante antenne 4G ci sono a Milano",
    "come installo l'antenna della TV sul tetto",
    "antenna della televisione digitale terrestre",
    "orienta la parabola verso il satellite",
    "quante antenne ha il mio router wifi",
    "antenna interna per il cellulare",
    "le antenne telefoniche fanno male alla salute?",
    "quante antenne ci sono sul condominio",
    "come diventare radioamatore, che esame serve",
    "antenna autoradio che non prende la radio FM",
    "il numero di mesh del modello 3d",
    "il segnale radio viaggia alla velocita' della luce",
    "quante stampanti ci sono a Roma",
    "la musica della radio fm di roma",
]


@pytest.mark.parametrize("domanda", SOLO_RADIO2)
def test_le_parole_nuove_accendono_radio_solo_col_flag(domanda):
    assert "osint_radio" in v7.nomi_4b(domanda, DUE), domanda
    assert "osint_radio" not in v7.nomi_4b(domanda, BASE), domanda


@pytest.mark.parametrize("domanda", GIA_COPERTE)
def test_il_flag_non_toglie_mai_nulla(domanda):
    assert "osint_radio" in v7.nomi_4b(domanda, BASE)
    assert "osint_radio" in v7.nomi_4b(domanda, DUE)


@pytest.mark.parametrize("domanda", NO)
def test_le_frasi_estranee_restano_fuori(domanda):
    assert "osint_radio" not in v7.nomi_4b(domanda, DUE), domanda


def test_il_flag_da_solo_non_accende_la_famiglia():
    assert v7.nomi_4b("quante antenne ci sono a Roma?", {"radio2"}) == []


def test_la_ricetta_ha_la_coda_solo_col_flag_e_resta_un_prefisso():
    senza = v7.ricette_4b({"osint_radio"}, BASE)
    con = v7.ricette_4b({"osint_radio"}, DUE)
    assert senza == [v7.RICETTA_RADIO]
    assert len(con) == 1 and con[0].startswith(v7.RICETTA_RADIO) and con[0].endswith(v7.RICETTA_RADIO2)
    for parola in ("azione='totali'", "ONE call", "according to the data there are N", "never 'I see N points'",
                   "never add the types up", "ask which kind", "not zero", "never transmits, listens or reads messages"):
        assert parola in con[0], parola
    assert v7.ricette_4b(set(), DUE) == []
    assert "\n" not in con[0] and len(v7.RICETTA_RADIO2) < 900


def test_le_altre_famiglie_non_cambiano_col_flag():
    a = v7.ricette_4b({"osint_storico", "osint_rischio"}, {"storico", "rischio"})
    b = v7.ricette_4b({"osint_storico", "osint_rischio"}, {"storico", "rischio", "radio2"})
    assert a == b


def test_estensioni_insieme_non_si_mescolano():
    tutti = {"storico", "storico3", "rischio", "rischio2", "radio", "radio2", "sar", "sar2"}
    r = v7.ricette_4b({"osint_storico", "osint_rischio", "osint_radio", "osint_sar"}, tutti)
    assert r == [v7.RICETTA_STORICO + v7.RICETTA_STORICO3, v7.RICETTA_RISCHIO + v7.RICETTA_RISCHIO2,
                 v7.RICETTA_RADIO + v7.RICETTA_RADIO2, v7.RICETTA_SAR + v7.RICETTA_SAR2]


def test_il_no_proprio_non_tocca_il_lessico_di_base():
    # il _NO dell'estensione vale solo per le sue parole: una frase del lessico di base con "tv" va come prima
    d = "ricevitori kiwisdr vicino a Roma, non la tv"
    assert v7.nomi_4b(d, DUE) == v7.nomi_4b(d, BASE) == ["osint_radio"]
