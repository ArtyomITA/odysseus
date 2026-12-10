"""Flag "segni2" (REVISORE #1249 a, 10 dic): "cancella la nota 3" e simili accendono osint_segni, cosi' il modello legge la frase
della scheda dalla 2a cancellazione (RICETTA_SEGNI). Spento, il comportamento e' quello di prima (verifica_v7 lo conferma)."""
import pytest

import src.harness_v7 as v7

BASE = {"segni"}
DUE = {"segni", "segni2"}

SOLO_SEGNI2 = [
    "cancella la nota 3",
    "Cancella la nota numero 2",
    "elimina la nota n. 4",
    "togli la nota dalla mappa",
    "elimina la nota con id abc123",
    "cancella la seconda nota",
    "rimuovi l'ultima nota che ho messo sulla mappa",
    "cancella la zona di analisi 2",
    "cancella la zona di analisi",
    "toglimi la nota sulla mappa",
    "delete note 3",
    "delete the second note from the map",
    "remove the last note",
    "erase the analysis zone",
]
GIA_COPERTE = ["cancella i quadrati", "togli tutti i quadrati dalla mappa", "pulisci le zone", "segnami qui"]
NO = [
    "cancella la nota spese",
    "prendi nota che domani ho la visita",
    "metti una nota sul frigo",
    "la nota musicale del la",
    "cancella la nota dal calendario",       # _SEGNI_NO: calendario
    "cancella la nota del promemoria 3",     # _SEGNI_NO: promemoria
    "elimina la nota che ho nel telefono",
    "delete the note about the meeting",
    "who is the last note writer",
    "annota che la riunione e' alle 3",
    "quante note ci sono sulla mappa?",      # una domanda, non una cancellazione
]


@pytest.mark.parametrize("domanda", SOLO_SEGNI2)
def test_le_cancellazioni_di_una_nota_accendono_segni_solo_col_flag(domanda):
    assert "osint_segni" in v7.nomi_4b(domanda, DUE), domanda
    assert "osint_segni" not in v7.nomi_4b(domanda, BASE), domanda


@pytest.mark.parametrize("domanda", GIA_COPERTE)
def test_il_flag_non_toglie_mai_nulla(domanda):
    assert "osint_segni" in v7.nomi_4b(domanda, BASE)
    assert "osint_segni" in v7.nomi_4b(domanda, DUE)


@pytest.mark.parametrize("domanda", NO)
def test_le_note_che_non_sono_della_mappa_restano_fuori(domanda):
    assert "osint_segni" not in v7.nomi_4b(domanda, DUE), domanda


def test_il_flag_da_solo_non_accende_la_famiglia():
    assert v7.nomi_4b("cancella la nota 3", {"segni2"}) == []


def test_la_ricetta_ha_la_coda_solo_col_flag_e_resta_un_prefisso():
    senza = v7.ricette_4b({"osint_segni"}, BASE)
    con = v7.ricette_4b({"osint_segni"}, DUE)
    assert senza == [v7.RICETTA_SEGNI]
    assert len(con) == 1 and con[0].startswith(v7.RICETTA_SEGNI) and con[0].endswith(v7.RICETTA_SEGNI2)
    for parola in ("by its id", "azione='note'", "approval card", "nothing is deleted until the user approves"):
        assert parola in con[0], parola
    # la frase della scheda dalla 2a e' nella ricetta di base: il flag la porta a chi chiede una nota sola
    assert "from the second on the user gets an approval card" in con[0]
    assert "\n" not in con[0] and len(v7.RICETTA_SEGNI2) < 700
