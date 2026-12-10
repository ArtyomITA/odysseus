"""LOTTO 2, flag "radio3": osint_radio entra per i ricevitori pubblici, il piano delle frequenze, una misura di segnale e per
esplorare la radio (camionisti e CB, Morse, radio straniere, radioamatori). Polizia, soccorso ed emergenza si possono ascoltare
(solo ricezione, Adrian 9 dic 20:20): la domanda va allo strumento, mai a un rifiuto del harness.

Spento, il comportamento e' quello di prima; acceso, la ricetta di radio3 prende il posto di quella di base (radio2 resta in coda)
e restano fuori le altre "frequenze" (cuore, processore, schermo, wifi, corrente) e "scrivi in morse".
"""
import pytest

import src.harness_v7 as v7

BASE = {"radio"}
TRE = {"radio", "radio3"}
TUTTI = {"radio", "radio2", "radio3"}
# la coda dei conti con radio3 acceso: senza "listens" (REVISORE #1113 N1)
CODA3 = v7.RICETTA_RADIO2.replace("It never transmits, listens or reads messages.", "'totali' never transmits or reads messages.")

# frasi che entrano solo grazie a radio3
SOLO_RADIO3 = [
    # il piano delle frequenze
    "su che frequenza sento il meteo per gli aerei a Milano?",
    "su che frequenza posso ascoltare il VOLMET",
    "what frequency is the time signal on?",
    "which frequency does the airport tower use",
    "su che frequenza trasmette la torre di Linate",
    "quali sono le onde corte per ascoltare radio Cina",
    "frequenze della marina per il meteo",
    "il piano delle bande radio",
    "dov'e' il segnale orario WWV?",
    "navtex in Mediterraneo",
    "ascolta 10000 kHz",
    "cosa c'e' sui 7,100 MHz?",
    # una misura
    "si sente la stazione dell'ora esatta da Roma?",
    "how strong is WWV on 10000 kHz",
    "quanto forte si sente la stazione di Radio Cina",
    "qual e' il livello del segnale su 5000 kHz",
    "is it audible on 15 MHz from Germany",
    # ricevitori pubblici
    "ricevitori sdr pubblici vicino a Torino",
    "ci sono ricevitori per le onde corte in Germania?",
    "websdr vicino a Parigi",
    # polizia, soccorso, emergenza: si possono ascoltare, vanno allo strumento
    "ascolta la polizia di Bologna",
    "fammi sentire i pompieri di Chicago",
    "frequenze di soccorso in mare",
    "listen to emergency frequencies near Houston",
    "ascolta i soccorsi a Roma",
    "dove sento i messaggi di emergenza in mare?",
    "scanner polizia Houston",
    "ho ascoltato una trasmissione di emergenza ieri sera, su che frequenza?",  # prima persona: nessun veto (REVISORE #1122)
    "ho ascoltato la polizia ieri su una radio, che frequenze usa?",
    "mayday frequency 156.8 MHz",
    "che reti radio ci sono a Kiev?",
    "quali reti radio private ci sono vicino a me",
    # esplorare: camionisti e CB, Morse, radio straniere, radioamatori
    "fammi sentire i camionisti vicino a Milano",
    "dove si ascolta la banda CB 27 MHz",
    "what do the truckers say on CB near Dallas",
    "c'e' qualcuno in Morse adesso?",
    "who is on 7100 kHz in Morse right now",
    "metti una radio francese",
    "tune to a foreign radio station",
    "ascolta una radio straniera",
    "cosa trasmettono i radioamatori qui vicino?",
    "frequenze radioamatori 40 metri",
    "ft8 sui 14 MHz",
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
    "frequenza cardiaca a riposo",
    "la frequenza di campionamento del file audio",
    "RAM 3200 MHz",
    "la frequenza del processore e' 4.5 GHz",
    "il monitor ha 144 Hz di refresh",
    "che frequenza ha la corrente elettrica",
    "con che frequenza devo allenarmi",
    "con che frequenza passa l'autobus",
    "che frequenza ha il mio telefono",
    "il segnale wifi e' debole",
    "frequenza dei treni a Milano",
    "a che frequenza si aggiorna il feed",
    "scrivi ciao in morse",
    "Samuel Morse biografia",
    "come diventare radioamatore, che esame serve",
    "metti radio Italia",
    "la musica della radio fm di roma",
    "chiama la polizia",
    "ascolta, ho un'emergenza in casa",
    "la polizia ha ascoltato il testimone",
    "scanner TAC al pronto soccorso",
    "quanti scanner ci sono al pronto soccorso di Roma",
    "lo scanner antivirus in emergenza",
    "la polizia ha arrestato un uomo",
    "sciopero dei camionisti",
    "sentenza della corte",
    "cosa e' successo oggi a Milano",
]


@pytest.mark.parametrize("domanda", SOLO_RADIO3)
def test_le_parole_nuove_accendono_radio_col_flag(domanda):
    assert "osint_radio" in v7.nomi_4b(domanda, TRE), domanda
    assert "osint_radio" in v7.nomi_4b(domanda, TUTTI), domanda


@pytest.mark.parametrize("domanda", SOLO_RADIO3)
def test_senza_il_flag_il_comportamento_e_quello_di_prima(domanda):
    assert "osint_radio" not in v7.nomi_4b(domanda, BASE), domanda  # il lessico di base non le prendeva


def test_radio3_e_spento_di_serie():
    assert "radio3" not in v7.PREDEFINITI.split(",")  # lo accende solo vergilius.env


@pytest.mark.parametrize("domanda", GIA_COPERTE)
def test_il_flag_non_toglie_mai_nulla(domanda):
    assert "osint_radio" in v7.nomi_4b(domanda, BASE)
    assert "osint_radio" in v7.nomi_4b(domanda, TRE)
    assert "osint_radio" in v7.nomi_4b(domanda, TUTTI)


@pytest.mark.parametrize("domanda", NO)
def test_le_frasi_estranee_restano_fuori(domanda):
    assert "osint_radio" not in v7.nomi_4b(domanda, TRE), domanda
    assert "osint_radio" not in v7.nomi_4b(domanda, TUTTI), domanda


def test_il_flag_da_solo_non_accende_la_famiglia():
    assert v7.nomi_4b("su che frequenza sento il meteo per gli aerei?", {"radio3"}) == []


def test_polizia_e_soccorso_non_hanno_nessun_rifiuto_nel_harness():
    for d in ("ascolta la polizia di Bologna", "frequenze di soccorso in mare", "listen to emergency frequencies near Houston"):
        assert v7.nomi_4b(d, TRE) == ["osint_radio"], d
    ric = v7.ricette_4b({"osint_radio"}, TRE)[0]
    assert "never refuse" in ric and "can be listened to" in ric and "avviso_rete" in ric


def test_la_ricetta_di_radio3_prende_il_posto_della_base_e_radio2_resta_in_coda():
    assert v7.ricette_4b({"osint_radio"}, BASE) == [v7.RICETTA_RADIO]
    assert v7.ricette_4b({"osint_radio"}, TRE) == [v7.RICETTA_RADIO3]
    assert v7.ricette_4b({"osint_radio"}, TUTTI) == [v7.RICETTA_RADIO3 + CODA3]
    assert v7.ricette_4b({"osint_radio"}, BASE | {"radio2"}) == [v7.RICETTA_RADIO + v7.RICETTA_RADIO2]  # come prima
    assert v7.ricette_4b(set(), TUTTI) == []


def test_con_radio3_la_coda_dei_conti_non_dice_never_listens():
    # REVISORE #1113 N1: "can be listened to" e "never listens" nella stessa ricetta si leggono come un rifiuto
    conradio3 = v7.ricette_4b({"osint_radio"}, TUTTI)[0]
    assert "never listens" not in conradio3 and "listens or" not in conradio3
    assert "'totali' never transmits or reads messages." in conradio3
    assert conradio3.startswith(v7.RICETTA_RADIO3)
    # senza radio3 la coda e' quella di prima, parola per parola
    assert v7.ricette_4b({"osint_radio"}, BASE | {"radio2"}) == [v7.RICETTA_RADIO + v7.RICETTA_RADIO2]
    assert "It never transmits, listens or reads messages." in v7.RICETTA_RADIO2


def test_la_ricetta_dice_le_cose_che_non_si_possono_perdere():
    r = v7.RICETTA_RADIO3
    for parola in ("RECEIVE ONLY", "never transmits", "azione='ricevitori'", "azione='frequenze'", "azione='misura'",
                   "never what is on the air now", "never 'free'", "one reading of about 2 seconds", "never 'stable'",
                   "'altri N'", "`rete`", "`avviso_rete`", "never refuse", "non classificata", "30 MHz", "VHF/UHF",
                   "never invent a reading", "Truckers", "Morse", "foreign stations", "radio amateurs", "azione='scanner'",
                   "azione='sintonizza'", "azione='reti'"):
        assert parola in r, parola
    # tetto misurato (10 dic): 3018 car. con sintonizza, reti, la riga Ofcom e la riga ISED dentro (2894 prima di ISED, 2672 prima di Ofcom); il tetto serve a non farla
    # crescere senza accorgersene, non a tagliare dati (D3): chi la allunga misura e alza questo numero dicendo cosa e' entrato
    # 10 dic, LEAD #1530: +~200 car. con la riga "rispondi nella lingua della domanda" (la GIF radio: domanda inglese, risposta italiana)
    assert "\n" not in r and len(r) < 3750  # 10 dic, FCC (SB #1713): +~450 car. con la frase "A US row (FCC)"
    assert "language of the user's question" in r


def test_le_altre_famiglie_non_cambiano_col_flag():
    a = v7.ricette_4b({"osint_storico", "osint_rischio"}, {"storico", "rischio"})
    b = v7.ricette_4b({"osint_storico", "osint_rischio"}, {"storico", "rischio", "radio3"})
    assert a == b


def test_estensioni_insieme_non_si_mescolano():
    tutti = {"storico", "storico3", "rischio", "rischio2", "radio", "radio2", "radio3", "sar", "sar2"}
    r = v7.ricette_4b({"osint_storico", "osint_rischio", "osint_radio", "osint_sar"}, tutti)
    assert r == [v7.RICETTA_STORICO + v7.RICETTA_STORICO3, v7.RICETTA_RISCHIO + v7.RICETTA_RISCHIO2,
                 v7.RICETTA_RADIO3 + CODA3, v7.RICETTA_SAR + v7.RICETTA_SAR2]


def test_il_no_proprio_non_tocca_il_lessico_di_base():
    d = "ricevitori kiwisdr vicino a Roma, il monitor non c'entra"
    assert v7.nomi_4b(d, TRE) == v7.nomi_4b(d, BASE) == ["osint_radio"]


def test_radio2_continua_a_prendere_i_conti_con_radio3_acceso():
    for d in ("quante antenne ci sono a Roma?", "quanti nodi meshtastic ci sono a Firenze", "how many receivers near Berlin"):
        assert "osint_radio" in v7.nomi_4b(d, TUTTI), d
