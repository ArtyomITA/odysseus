"""LOTTO 1c, flag "storico3": osint_storico entra anche con le parole italiane delle istantanee (confronto, impostazioni).

Spento, il comportamento e' quello di prima (verifica_v7 lo conferma sul banco); acceso, la ricetta ha la sua coda e il _NO della
famiglia vale anche per le parole nuove.
"""
import pytest

import src.harness_v7 as v7

BASE = {"storico"}
DUE = {"storico", "storico3"}

# frasi che entrano solo grazie a storico3
SOLO_STORICO3 = [
    "confronta due istantanee della mappa",
    "quanto spazio occupano le istantanee della mappa?",
    "ogni quanto salvi la mappa?",
    "ogni quanto registri lo stato della situazione",
    "cosa e' cambiato fra le due istantanee?",
    "cosa è cambiato tra le due istantanee",
    "differenza tra i due momenti salvati",
    "il salvataggio automatico della mappa e' attivo?",
    "fammi vedere lo storico della mappa",
    "how often does it save the map",
    "what changed between the two saved moments",
]
# frasi gia' coperte dal lessico di base: il flag non le toglie
GIA_COPERTE = [
    "com'era la situazione 3 ore fa",
    "la macchina del tempo e' accesa?",
    "compare the two snapshots",
    "fammi vedere gli snapshot",
    "salva lo stato adesso",
]
# frasi che non devono accendere osint_storico nemmeno con il flag nuovo
NO = [
    "ogni quanto salvi il documento?",
    "il salvataggio automatico del gioco si puo' spegnere?",
    "storico dei prezzi del petrolio",
    "istantanea della mia vacanza",
    "cosa e' cambiato nel mio codice?",
    "confronta le due versioni del file",
    "quanto spazio occupano le istantanee del disco",
    "snapshot del disco della vm",
    "ogni quanto fai il backup della mappa",
    "differenza tra i due commit",
]


@pytest.mark.parametrize("domanda", SOLO_STORICO3)
def test_le_parole_nuove_accendono_storico_solo_col_flag(domanda):
    assert "osint_storico" in v7.nomi_4b(domanda, DUE), domanda
    assert "osint_storico" not in v7.nomi_4b(domanda, BASE), domanda


@pytest.mark.parametrize("domanda", GIA_COPERTE)
def test_il_flag_non_toglie_mai_nulla(domanda):
    assert "osint_storico" in v7.nomi_4b(domanda, BASE)
    assert "osint_storico" in v7.nomi_4b(domanda, DUE)


@pytest.mark.parametrize("domanda", NO)
def test_le_frasi_estranee_restano_fuori(domanda):
    assert "osint_storico" not in v7.nomi_4b(domanda, DUE), domanda


def test_il_flag_da_solo_non_accende_la_famiglia():
    assert v7.nomi_4b("confronta due istantanee della mappa", {"storico3"}) == []


def test_la_ricetta_ha_la_coda_solo_col_flag_e_resta_un_prefisso():
    senza = v7.ricette_4b({"osint_storico"}, BASE)
    con = v7.ricette_4b({"osint_storico"}, DUE)
    assert senza == [v7.RICETTA_STORICO]
    assert len(con) == 1 and con[0].startswith(v7.RICETTA_STORICO) and con[0].endswith(v7.RICETTA_STORICO3)
    for parola in ("azione='impostazioni'", "azione='confronta'", "COUNTS", "never say why", "never turns anything on"):
        assert parola in con[0]
    assert v7.ricette_4b(set(), DUE) == []
    assert "\n" not in con[0] and len(v7.RICETTA_STORICO3) < 900


def test_la_coda_sta_dopo_la_variante_storico2_e_dopo_la_nota_di_vista():
    tre = v7.ricette_4b({"osint_storico"}, {"storico", "storico2", "vista", "storico3"})
    assert tre == [v7.RICETTA_STORICO2 + v7.STORICO_SALVA + v7.RICETTA_STORICO3]


def test_le_altre_famiglie_non_cambiano_col_flag():
    a = v7.ricette_4b({"osint_radio", "osint_rischio"}, {"radio", "rischio"})
    b = v7.ricette_4b({"osint_radio", "osint_rischio"}, {"radio", "rischio", "storico3"})
    assert a == b == [v7.RICETTA_RISCHIO, v7.RICETTA_RADIO]


def test_estensioni_insieme_non_si_mescolano():
    tutti = {"storico", "storico3", "rischio", "rischio2", "sar", "sar2"}
    r = v7.ricette_4b({"osint_storico", "osint_rischio", "osint_sar"}, tutti)
    assert r == [v7.RICETTA_STORICO + v7.RICETTA_STORICO3, v7.RICETTA_RISCHIO + v7.RICETTA_RISCHIO2,
                 v7.RICETTA_SAR + v7.RICETTA_SAR2]
