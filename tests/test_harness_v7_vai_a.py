"""REVISORE #1602 (b), 10 dic: "Portami sulla mappa a Catania" prendeva 4 notizie GDELT e le evidenziava. Con `zona_mappa` il codice centra
la mappa dentro osint_zona: "portami a LUOGO" ora va li'. La riga di ricetta e' la prima dei suggerimenti, la riga "Map requests" (evidenzia)
non c'e', mostra_sulla_mappa non e' offerta. Lessico stretto: area/zona/radar/telecamere e le richieste di dati da evidenziare restano sul loro percorso."""
import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"strumenti", "ricette", "intenti", "zona_mappa"}
MAPPA_RIGA = "azione='evidenzia'"


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


def _nomi(lista):
    return {(t.get("function") or {}).get("name") for t in lista}


def _suggerimenti(dom, tools=None):
    tools = v7.strumenti_fissi(domanda=dom) if tools is None else tools
    p = v7.trasforma({"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": CTX + dom}], "tools": tools},
                     dom, v7.flag())
    c = str(p["messages"][-1]["content"])
    return c[c.find("Hints for this request:"):] if "Hints for this request:" in c else "", p


SI = ["Portami sulla mappa a Catania", "Portami a Catania sulla mappa", "Vai a Catania sulla mappa", "Portaci in Sicilia sulla mappa",
      "portami sulla mappa a Kherson", "Sposta la mappa su Catania", "Muovi la mappa a Odessa", "Porta la mappa in Ucraina",
      "Take me to Catania on the map", "Take me on the map to Kherson", "Go to Catania on the map", "Move the map to Odessa",
      "Pan the map to Taiwan", "Bring me to Rome on the map", "Vai in Giappone sulla mappa", "Andiamo a Milano sulla mappa",
      "Portami sul cruscotto a Napoli", "portami a catania sulla mappa", "portami sulla mappa a catania", "take me to catania on the map",
      "Portami a Catania sulla mappa e dimmi cosa c'è", "Portami sulla mappa a Hong Kong", "vai a taiwan sulla mappa", "Go to Tel Aviv on the map"]
NO = ["Portami a Roma da Milano", "Portami a casa", "Vai avanti", "Portami le notizie su Kherson sulla mappa",
      "Mostrami Catania sulla mappa", "Show me Pentagon contracts on the map", "Take me to the map", "Mostrami le navi a Catania sulla mappa",
      "Centra la mappa su Catania", "Portami all'area radar di Kherson sulla mappa", "Portami sulla mappa alla telecamera di Roma",
      "Cosa succede a Catania?", "What is happening in Catania right now?", "Go to sleep", "Vai a Catania",
      "Portami la mappa di Catania", "Dammi le notizie di Catania e portami sulla mappa a vedere", "Evidenzia le navi a Catania",
      "Move to Catania", "Zoom to Catania", "Puoi andare a Catania?", "Segnami sulla mappa Catania",
      "portami sulla mappa a vedere le navi", "portami sulla mappa dove ci sono le navi", "Sposta la mappa a nord", "sposta la mappa verso sud",
      "Pan the map to the left", "Portami a Catania e evidenzia le navi sulla mappa", "Take me to Catania and show me the ships on the map",
      "go to the map", "portami sulla mappa a guardare", "portami sulla mappa qui", "Portami nella zona di Catania sulla mappa",
      "portami sulla mappa a Catania con le notizie"]


@pytest.mark.parametrize("dom", SI)
def test_lessico_riconosce_portami_a_luogo(dom):
    assert v7.vuole_andare_a(dom, v7.flag())


@pytest.mark.parametrize("dom", NO)
def test_lessico_non_scatta_sul_resto(dom):
    assert not v7.vuole_andare_a(dom, v7.flag())


@pytest.mark.parametrize("dom", ["Portami sulla mappa a Catania", "Take me to Catania on the map", "portami a catania sulla mappa"])
def test_percorso_zona_riga_prima_e_senza_evidenzia(dom):
    assert "mostra_sulla_mappa" not in _nomi(v7.strumenti_fissi(domanda=dom))
    assert "osint_zona" in _nomi(v7.strumenti_fissi(domanda=dom))
    sugg, p = _suggerimenti(dom)
    righe = [r for r in sugg.split("\n")[1:] if r.startswith("- ")]
    assert righe[0] == v7.RICETTA_VAI_A and "osint_zona(luogo=X)" in righe[0] and "mappa.centrata" in righe[0]
    assert not any(MAPPA_RIGA in r for r in righe)


@pytest.mark.parametrize("dom", ["Mostrami le navi a Catania sulla mappa", "Evidenzia le notizie di Catania sulla mappa",
                                 "Show me Pentagon contracts on the map", "cosa sto guardando sulla mappa?"])
def test_le_altre_domande_di_mappa_restano_come_prima(dom):
    assert "mostra_sulla_mappa" in _nomi(v7.strumenti_fissi(domanda=dom))
    sugg, _ = _suggerimenti(dom)
    assert v7.RICETTA_VAI_A not in sugg


def test_senza_osint_zona_offerto_niente(monkeypatch):
    dom = "Portami sulla mappa a Catania"
    assert "mostra_sulla_mappa" not in _nomi(v7.strumenti_fissi(domanda=dom))
    assert "mostra_sulla_mappa" in _nomi(v7.strumenti_fissi(disabilitati={"osint_zona"}, domanda=dom))  # profilo senza osint_zona: come prima
    sugg, _ = _suggerimenti(dom, tools=[{"type": "function", "function": {"name": "osint_geocode", "parameters": {}}}])
    assert v7.RICETTA_VAI_A not in sugg


@pytest.mark.parametrize("senza", ["zona_mappa", "ricette"])
def test_senza_i_flag_niente(monkeypatch, senza):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL - {senza})))
    dom = "Portami sulla mappa a Catania"
    assert not v7.vuole_andare_a(dom, v7.flag())
    assert "mostra_sulla_mappa" in _nomi(v7.strumenti_fissi(domanda=dom))
    sugg, _ = _suggerimenti(dom)
    assert v7.RICETTA_VAI_A not in sugg
