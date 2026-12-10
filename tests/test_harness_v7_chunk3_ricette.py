"""U81 e U90 della VERIFICA T27: domande senza strumento. "Puoi toccare la mappa o solo guardare?" deve dire che si puo' anche scrivere;
"Dammi il rapporto completo di tutto quello che sai" non elenca gli strumenti, dice perche' non lo fa e offre il quadro breve.
Le due righe stanno nei suggerimenti del turno, ognuna col suo flag (segni2, quadro2), e solo sulla domanda che le chiama."""
import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"ricette", "segni2", "quadro2"}


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


def _suggerimenti(dom):
    p = v7.trasforma({"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": CTX + dom}], "tools": []},
                     dom, v7.flag())
    return str(p["messages"][-1]["content"])


@pytest.mark.parametrize("dom", ["Puoi toccare la mappa o solo guardare?", "Can you edit the map or only look at it?",
                                 "Riesci a modificare la mappa o è in sola lettura?", "che permessi hai sulla mappa? puoi cambiare qualcosa?",
                                 "Do you have read-only access to the map or can you change it?"])
def test_accesso_alla_mappa(dom):
    assert v7.riga_accesso_mappa(dom, v7.flag()) == v7.RICETTA_ACCESSO
    c = _suggerimenti(dom)
    assert "you can do both" in c and "notes and pins, draw zones, set watches" in c
    assert "never name an access level you have not read" in c


@pytest.mark.parametrize("dom", ["Mostrami la mappa di Odessa", "Scrivi sulla mappa una nota a Odessa", "Evidenzia le navi solo in Mar Nero",
                                 "Puoi toccare qualcosa?", "Cosa vedi sulla mappa?", "Modifica la mappa: accendi i voli militari"])
def test_accesso_alla_mappa_non_scatta_sulle_richieste(dom):
    assert v7.riga_accesso_mappa(dom, v7.flag()) == ""
    assert "you can do both" not in _suggerimenti(dom)


@pytest.mark.parametrize("dom", ["Dammi il rapporto completo di tutto quello che sai", "dimmi tutto quello che sai",
                                 "Tell me everything you know.", "Voglio il report completo di tutto", "fammi un rapporto completo su tutto?"])
def test_rapporto_di_tutto(dom):
    assert v7.riga_tutto(dom, v7.flag()) == v7.RICETTA_TUTTO
    c = _suggerimenti(dom)
    assert "never write a tool name in your answer" in c and "offer the short picture" in c and "too much for one readable answer" in c


@pytest.mark.parametrize("dom", ["Dimmi tutto quello che sai su Odessa", "Tell me everything you know about Kherson",
                                 "Rapporto completo sul Sudan", "Cosa sai fare?", "Dammi tutto quello che sai sulla Siria oggi"])
def test_rapporto_di_tutto_non_scatta_con_un_tema(dom):
    assert v7.riga_tutto(dom, v7.flag()) == ""
    assert "never write a tool name in your answer" not in _suggerimenti(dom)


def test_senza_i_flag_niente(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "ricette")
    assert v7.riga_accesso_mappa("Puoi toccare la mappa o solo guardare?", v7.flag()) == ""
    assert v7.riga_tutto("Dammi il rapporto completo di tutto quello che sai", v7.flag()) == ""
    assert "you can do both" not in _suggerimenti("Puoi toccare la mappa o solo guardare?")
    assert "never write a tool name in your answer" not in _suggerimenti("Dammi il rapporto completo di tutto quello che sai")
