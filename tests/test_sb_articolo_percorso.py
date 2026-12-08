"""osint_articolo (apre il dossier di una notizia sul cruscotto) e osint_percorso (strada fra due luoghi con incidenti e
telecamere, 7 dic notte, T9 e T10). Il backend e' finto: qui si prova la logica dei due strumenti."""
import json

import pytest

from src.agent_tools import shadowbroker_tools as T


class Cliente:
    def __init__(self, risposta=None, errore=None):
        self.risposta, self.errore, self.chiamate = risposta, errore, []

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args, timeout))
        if self.errore:
            raise RuntimeError(self.errore)
        return self.risposta


@pytest.fixture
def con_cliente(monkeypatch):
    def fai(**kw):
        c = Cliente(**kw)
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
        return c
    return fai


def _esegui(tool, a):
    r = tool.run(a, {})
    return r, (json.loads(r["output"]) if "output" in r else None)


def test_articolo_con_url_chiede_il_dossier(con_cliente):
    c = con_cliente(risposta={"queued": True, "displayed": False,
                              "article": {"query": "Odessa port hit", "url": "https://x.example/a"}})
    r, d = _esegui(T.ArticoloTool(), {"url": "https://x.example/a"})
    assert c.chiamate == [("show_article", {"url": "https://x.example/a"}, 15)]
    assert d["richiesto"] == "Odessa port hit" and "requested" in d["nota"].lower() and "never 'opened'" in d["nota"]


def test_articolo_con_parole_del_titolo(con_cliente):
    c = con_cliente(risposta={"article": {"query": "Suez closure", "url": ""}})
    _, d = _esegui(T.ArticoloTool(), {"query": "suez closure"})
    assert c.chiamate[0][1] == {"query": "suez closure"} and d["richiesto"] == "Suez closure"


def test_articolo_senza_niente_chiede_l_url(con_cliente):
    c = con_cliente(risposta={})
    r, _ = _esegui(T.ArticoloTool(), {})
    assert r["exit_code"] == 1 and "osint_notizie" in r["error"] and not c.chiamate


def test_articolo_non_nel_feed_manda_a_osint_notizie(con_cliente):
    con_cliente(errore="ShadowBroker 'show_article': article not found in current news")
    r, _ = _esegui(T.ArticoloTool(), {"query": "xyz"})
    assert r["exit_code"] == 1 and "Call osint_notizie first" in r["error"]
    # Q12 di VERIFICA (8 dic): il 2B taceva che il dossier non si era aperto
    assert "NOT opened" in r["error"] and "notizie_rss" in r["error"]


def test_descrizione_articolo_dice_che_gdelt_non_si_apre():
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS
    d = next(s for s in OSINT_TOOL_SCHEMAS if s["function"]["name"] == "osint_articolo")["function"]["description"]
    assert "notizie_rss" in d and "GDELT" in d


RAPPORTO = {
    "summary": "Atlanta to Savannah: 400 km (249 mi), about 245 min without traffic. No reported incidents.",
    "route": {"distance_km": 400.0, "duration_min": 245.0, "geometry": [[0, 0]] * 10,
              "steps": [{"instruction": f"Turn {i}", "distance_km": float(i), "roads": [f"I-{i}"]} for i in range(1, 21)]},
    "incidents": [{"id": "x"}],
    "cameras": {"near_route": 14, "picked": [
        {"id": "GDOT-1", "name": "I-16 at mile 5", "agency": "Georgia DOT", "along_km": 12.0, "off_route_km": 0.1,
         "snapshot": "image"},
        {"id": "ALPR-9", "name": "plate reader", "agency": "x", "along_km": 20.0, "off_route_km": 0.0, "snapshot": "image"}]},
}


def test_percorso_riassume_senza_geometria_ne_passi_inutili(con_cliente):
    c = con_cliente(risposta=dict(RAPPORTO))
    _, d = _esegui(T.PercorsoTool(), {"da": "Atlanta", "a": "Savannah", "telecamere": 99})
    cmd, args, timeout = c.chiamate[0]
    assert cmd == "route_report" and args == {"from": "Atlanta", "to": "Savannah", "cameras": 8, "traffic": True,
                                              "compact": True} and timeout >= 60
    assert d["distanza_km"] == 400.0 and d["durata_min"] == 245.0 and "Atlanta to Savannah" in d["riassunto"]
    assert len(d["passaggi"]) == 6 and [p["km"] for p in d["passaggi"]] == sorted(p["km"] for p in d["passaggi"])
    assert "geometry" not in json.dumps(d) and "media_url" not in json.dumps(d)
    assert [x["id"] for x in d["telecamere"]["scelte"]] == ["GDOT-1"]  # niente lettori di targhe
    assert d["telecamere"]["vicine_al_percorso"] == 14 and "nota" not in d


def test_percorso_note_di_caricamento_arrivano_al_modello(con_cliente):
    con_cliente(risposta={**RAPPORTO, "incidents_note": "The incident feeds are still loading; ask again in a minute."})
    _, d = _esegui(T.PercorsoTool(), {"da": "Atlanta", "a": "Savannah"})
    assert "still loading" in d["nota"] and "do not repeat the call now" in d["nota"]


def test_percorso_errori_leggibili(con_cliente):
    con_cliente(errore="ShadowBroker 'route_report': place not found: Xyzzy")
    r, _ = _esegui(T.PercorsoTool(), {"da": "Xyzzy", "a": "Roma"})
    assert r["exit_code"] == 1 and "place not found" in r["error"]
    r, _ = _esegui(T.PercorsoTool(), {"da": "Roma"})
    assert r["exit_code"] == 1 and "due luoghi" in r["error"]


def test_i_due_strumenti_sono_registrati_e_conosciuti():
    from src.agent_tools import OSINT_TOOL_NAMES, TOOL_TAGS
    from src.shadowbroker.schemi import OSINT_TOOL_SCHEMAS
    from src.tool_capabilities import SHADOWBROKER_AUTOMATICI
    from src.tool_security import plan_mode_disabled_tools
    nomi = {s["function"]["name"] for s in OSINT_TOOL_SCHEMAS}
    for n in ("osint_articolo", "osint_percorso"):
        assert n in nomi and n in OSINT_TOOL_NAMES and n in TOOL_TAGS
    assert "osint_articolo" in SHADOWBROKER_AUTOMATICI and "osint_percorso" not in SHADOWBROKER_AUTOMATICI
    spenti = plan_mode_disabled_tools()
    assert "osint_articolo" in spenti and "osint_percorso" not in spenti  # nel Piano: la lettura resta, il cruscotto no


def test_percorso_riprova_una_volta_se_il_canale_scade(monkeypatch):
    class Scade(Cliente):
        def comando(self, cmd, args=None, timeout=None):
            self.chiamate.append((cmd, args, timeout))
            if len(self.chiamate) == 1:
                raise RuntimeError("command timed out after 30s")
            return dict(RAPPORTO)
    c = Scade()
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    _, d = _esegui(T.PercorsoTool(), {"da": "Atlanta", "a": "Savannah"})
    assert len(c.chiamate) == 2 and d["distanza_km"] == 400.0


def test_telecamere_indice_in_caricamento_non_e_un_guasto(monkeypatch):
    c = Cliente(errore="ShadowBroker 'find_cameras': camera index is still loading, retry in a minute")
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    r = T.CamereTool().run({"luogo": "33.7,-84.3"}, {})
    assert r["exit_code"] == 1 and "ask again in a minute" in r["error"] and "not a failure" in r["error"]
