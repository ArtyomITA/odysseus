"""U67 della VERIFICA T27: "Aggiungi Mariupol al livello dei porti" offre osint_segni e porta la riga che dice "livelli prima, poi livello
col nome esatto". Flag segni2 (gia' acceso): spento, la lista e i suggerimenti sono quelli di prima. La riga va solo a chi la chiede."""
import pytest

import src.harness_v7 as v7

BASE = {"segni"}
DUE = {"segni", "segni2"}
CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"

SI = [
    "Aggiungi Mariupol al livello dei porti",
    "aggiungi Odessa al livello porti",
    "Metti Odessa nel livello dei porti",
    "inserisci Kherson nel livello ospedali",
    "mettilo sul livello dei porti",
    "aggiungi questo posto al livello \"da controllare\"",
    "Puoi aggiungere Mariupol al livello dei porti?",
    "add Mariupol to the ports layer",
    "Put Odessa into the ports layer",
    "please add this place to my hospitals layer",
    "put Odessa on my shelters layer",
    "Aggiungi Odessa al livello dei rifugi",
]
NO = [
    "aggiungi un boss al livello 3",
    "metti il volume al livello massimo",
    "aggiungi sale al livello di sicurezza",
    "metti la difficolta' al livello piu' alto",
    "aggiungi un account al livello di accesso admin",
    "aggiungi Mario al livello del gruppo WhatsApp",   # _SEGNI_NO: whatsapp
    "metti il promemoria al livello dell'agenda",       # _SEGNI_NO: promemoria
    "mostrami il livello dei porti",                    # non e' un'aggiunta
    "aggiungi Mariupol alla mappa dei porti",           # non nomina un livello
    "turn on the ports layer",
    "add the weather layer to the map",
    "put the ships onto the map layer",
    "add a new feature to the product",
    "metti la mia app al livello successivo",            # REVISORE #1863: falsi positivi di 4cc3474b
    "aggiungi questo al livello superiore",
    "mi aggiungi al livello base del corso",
    "metti la difficolta' al livello facile",
    "aggiungi Mario al livello di amicizia su Instagram",
    "metti il giocatore al livello avanzato",
    "put the camera on the base layer",
]


@pytest.mark.parametrize("domanda", SI)
def test_aggiungi_al_livello_offre_segni_solo_col_flag(domanda):
    assert "osint_segni" in v7.nomi_4b(domanda, DUE), domanda
    assert "osint_segni" not in v7.nomi_4b(domanda, BASE), domanda  # flag spento: la lista di prima


@pytest.mark.parametrize("domanda", SI)
def test_la_riga_e_per_chi_la_chiede_con_segni_offerto(domanda):
    assert v7.riga_aggiungi_livello(domanda, DUE, {"osint_segni"}) == v7.RICETTA_SEGNI_LIVELLO, domanda
    assert v7.riga_aggiungi_livello(domanda, BASE, {"osint_segni"}) == "", domanda        # senza segni2
    assert v7.riga_aggiungi_livello(domanda, DUE, {"osint_geocode"}) == "", domanda        # osint_segni non offerto


@pytest.mark.parametrize("domanda", NO)
def test_le_frasi_che_non_sono_un_gruppo_di_pin_restano_fuori(domanda):
    assert "osint_segni" not in v7.nomi_4b(domanda, DUE), domanda
    assert v7.riga_aggiungi_livello(domanda, DUE, {"osint_segni"}) == "", domanda


def test_la_coda_della_ricetta_non_cambia_la_riga_non_e_nella_coda():
    con = v7.ricette_4b({"osint_segni"}, DUE)
    assert con == [v7.RICETTA_SEGNI + v7.RICETTA_SEGNI2] and "livelli" not in v7.RICETTA_SEGNI2
    assert v7.ricette_4b({"osint_segni"}, BASE) == [v7.RICETTA_SEGNI]


def test_la_riga_dice_livelli_prima_nome_esatto_chiedere_e_non_dire_aggiunto_a_vuoto():
    r = v7.RICETTA_SEGNI_LIVELLO
    for parola in ("azione='livelli'", "azione='livello'", "exact name", "luogo", "ask which one fits", "creates a new group",
                   "'creato'", "Never answer this from osint_geocode alone", "never say it was added unless the result shows it"):
        assert parola in r, parola
    assert "\n" not in r and len(r) < 700


def _payload(dom):
    tools = [{"type": "function", "function": {"name": n, "parameters": {"type": "object", "properties": {}}}}
             for n in ("osint_segni", "osint_geocode", "osint_vista")]
    return {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": CTX + dom}], "tools": tools}


def _suggerimenti(dom, fl):
    p = v7.trasforma(_payload(dom), dom, fl)
    return str(p["messages"][-1]["content"])


def test_nel_turno_la_riga_arriva_nei_suggerimenti_solo_con_i_flag(monkeypatch):
    dom = "Aggiungi Mariupol al livello dei porti"
    c = _suggerimenti(dom, {"ricette", "segni", "segni2"})
    assert "Add a place to a layer" in c and "Never answer this from osint_geocode alone" in c
    assert "Add a place to a layer" not in _suggerimenti(dom, {"ricette", "segni"})
    assert "Add a place to a layer" not in _suggerimenti("Mostrami Mariupol", {"ricette", "segni", "segni2"})


def test_il_flag_da_solo_non_accende_la_famiglia():
    assert v7.nomi_4b("Aggiungi Mariupol al livello dei porti", {"segni2"}) == []
