"""Bus della mappa di ShadowBroker lato Odysseus (7 dic notte, T15/T19): osint_mappa centra con raggio_km o bounds, seleziona
e deseleziona un aereo o una nave, osint_vista legge cosa guarda l'utente. Il backend e' finto: si prova il contratto verso
ShadowBroker (nome del comando e argomenti) e cio' che il modello rilegge."""
import copy
import json

import pytest

from src.agent_tools import shadowbroker_tools as T
from src.shadowbroker import schemi


class Cliente:
    def __init__(self, risposta=None, errore=None):
        self.risposta, self.errore, self.chiamate = risposta, errore, []

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args, timeout))
        if self.errore:
            raise RuntimeError(self.errore)
        return self.risposta if self.risposta is not None else {"dispatched": True}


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


# ── centra con raggio o riquadro ─────────────────────────────────────────

def test_centra_senza_raggio_resta_come_prima(con_cliente):
    c = con_cliente()
    _, d = _esegui(T.MappaTool(), {"azione": "centra", "lat": 50.45, "lng": 30.52, "zoom": 8})
    assert c.chiamate == [("map_focus", {"lat": 50.45, "lng": 30.52, "zoom": 8.0}, 15)]
    assert "asked the map" not in d["leggi_cosi"]  # il testo di prima non cambia


def test_centra_con_raggio_manda_radius_km_senza_zoom(con_cliente):
    c = con_cliente()
    _, d = _esegui(T.MappaTool(), {"azione": "centra", "lat": 41.9, "lng": 12.5, "raggio_km": 80})
    assert c.chiamate == [("map_focus", {"lat": 41.9, "lng": 12.5, "radius_km": 80.0}, 15)]
    assert d["raggio_km"] == 80.0
    assert "asked the map to frame it" in d["leggi_cosi"]  # richiesta, non "la mappa ora mostra" (vi5)


def test_raggio_fuori_scala_e_tagliato(con_cliente):
    c = con_cliente()
    _esegui(T.MappaTool(), {"azione": "centra", "lat": 0, "lng": 0, "raggio_km": 99999})
    _esegui(T.MappaTool(), {"azione": "centra", "lat": 0, "lng": 0, "raggio_km": 0.2})
    assert [x[1]["radius_km"] for x in c.chiamate] == [2000.0, 1.0]


def test_centra_con_bounds_bastano_i_bounds(con_cliente):
    c = con_cliente()
    _, d = _esegui(T.MappaTool(), {"azione": "centra", "bounds": [10, 40, 14, 44]})
    assert c.chiamate == [("map_focus", {"bounds": [10.0, 40.0, 14.0, 44.0]}, 15)]
    assert d["lat"] == 42.0 and d["lng"] == 12.0 and d["bounds"] == [10.0, 40.0, 14.0, 44.0]


def test_bounds_come_stringa(con_cliente):
    c = con_cliente()
    _esegui(T.MappaTool(), {"azione": "centra", "bounds": "10, 40, 14, 44"})
    assert c.chiamate[0][1] == {"bounds": [10.0, 40.0, 14.0, 44.0]}


def test_bounds_sbagliati_sono_un_errore_senza_chiamata(con_cliente):
    c = con_cliente()
    r, _ = _esegui(T.MappaTool(), {"azione": "centra", "bounds": [1, 2, 3]})
    assert r["exit_code"] == 1 and "four numbers" in r["error"] and c.chiamate == []


def test_bounds_attraverso_l_antimeridiano_hanno_il_centro_giusto():
    assert T._centro_bounds([170, -10, -170, 10]) == (0.0, 180.0)
    assert T._centro_bounds([-170, -10, 170, 10]) == (0.0, 0.0)
    assert T._centro_bounds([10, 40, 14, 44]) == (42.0, 12.0)


def test_raggio_da_bounds_e_mezza_dimensione_maggiore():
    r = T._raggio_da_bounds([10, 41, 12, 43])  # 2 gradi di lat = 222 km, largo ~ 2 * 111 * cos(42)
    assert 105 < r < 115


def test_il_cruscotto_rifiuta_l_area_il_modello_rilegge_il_motivo(con_cliente):
    con_cliente(errore="radius_km out of range")
    r, _ = _esegui(T.MappaTool(), {"azione": "centra", "lat": 1, "lng": 2, "raggio_km": 50})
    assert r["exit_code"] == 1 and "radius_km out of range" in r["error"]


# ── seleziona e deseleziona ──────────────────────────────────────────────

def test_seleziona_con_id(con_cliente):
    c = con_cliente(risposta={"queued": True, "displayed": False, "entity": {"id": "3c6444", "type": "aircraft"}})
    _, d = _esegui(T.MappaTool(), {"azione": "seleziona", "id": "3c6444"})
    assert c.chiamate == [("select_entity", {"id": "3c6444"}, 15)]
    assert d["azione"] == "seleziona" and "never 'opened'" in d["leggi_cosi"]


def test_seleziona_con_nominativo_e_layer(con_cliente):
    c = con_cliente()
    _esegui(T.MappaTool(), {"azione": "apri_scheda", "query": "RFF7001", "layer": "ships"})
    assert c.chiamate == [("select_entity", {"query": "RFF7001", "layer": "ships"}, 15)]


def test_seleziona_senza_niente_e_un_errore(con_cliente):
    c = con_cliente()
    r, _ = _esegui(T.MappaTool(), {"azione": "seleziona"})
    assert r["exit_code"] == 1 and "icao24" in r["error"] and c.chiamate == []
    # il testo grezzo della domanda non diventa un nominativo da cercare
    r, _ = _esegui(T.MappaTool(), {"azione": "seleziona", "_testo": "quell'aereo la"})
    assert r["exit_code"] == 1 and c.chiamate == []


def test_seleziona_non_trovato_arriva_al_modello(con_cliente):
    con_cliente(errore="entity not found")
    r, _ = _esegui(T.MappaTool(), {"azione": "seleziona", "id": "zzzzzz"})
    assert r["exit_code"] == 1 and "entity not found" in r["error"]


@pytest.mark.parametrize("azione", ["deseleziona", "deselect", "chiudi_scheda"])
def test_deseleziona_chiama_clear_selection(con_cliente, azione):
    c = con_cliente(risposta={"queued": True, "displayed": False})
    _, d = _esegui(T.MappaTool(), {"azione": azione})
    assert c.chiamate == [("clear_selection", {}, 15)] and d["azione"] == "deseleziona"


# ── osint_vista ──────────────────────────────────────────────────────────

_VISTA = {"view": {"bounds": [10.0, 41.0, 14.0, 44.0], "center": {"lat": 42.5, "lng": 12.0}, "zoom": 6.2, "scale_class": "region"},
          "selection": {"id": "3c6444", "type": "aircraft", "name": "RFF7001"},
          "counts": {"military_flights": 3, "ships": 12}, "layers_on": ["military_flights", "ships"], "age_s": 4, "stale": False}


def test_vista_legge_e_indica_come_proseguire(con_cliente):
    c = con_cliente(risposta=copy.deepcopy(_VISTA))
    r, d = _esegui(T.VistaTool(), {})
    assert c.chiamate == [("get_view_state", {}, 15)]
    assert d["selezionato"]["id"] == "3c6444" and d["conteggi_nella_vista"]["ships"] == 12
    assert "osint_zona" in d["leggi_cosi"] and "42.5,12.0" in d["leggi_cosi"] and "osint_cerca" in d["leggi_cosi"]
    assert 150 < d["raggio_zona_km"] < 180  # 3 gradi di lat = 334 km, il riquadro e' un po' piu' stretto in longitudine
    assert "raggio_km=167" in d["leggi_cosi"]
    assert "vecchia" not in d


def test_vista_vecchia_lo_dice(con_cliente):
    v = copy.deepcopy(_VISTA)
    v["stale"] = True
    con_cliente(risposta=v)
    _, d = _esegui(T.VistaTool(), {})
    assert d["vecchia"] is True and "not current" in d["leggi_cosi"]


def test_vista_senza_dashboard_non_inventa(con_cliente):
    con_cliente(errore="no dashboard open: the map has not reported a view")
    r, _ = _esegui(T.VistaTool(), {})
    assert r["exit_code"] == 1 and "no dashboard is open" in r["error"] and "do not guess" in r["error"]


def test_vista_senza_selezione_ne_riquadro(con_cliente):
    con_cliente(risposta={"view": {"center": {"lat": 1, "lng": 2}, "zoom": 3}, "selection": None, "counts": {}, "layers_on": []})
    r, d = _esegui(T.VistaTool(), {})
    assert r["exit_code"] == 0 and d["selezionato"] is None and "osint_cerca" not in d["leggi_cosi"]


# ── schemi e registrazione ───────────────────────────────────────────────

def _mappa(lista):
    return next(s for s in lista if s["function"]["name"] == "osint_mappa")


def test_schema_mappa_standard_ha_gia_il_bus_ed_e_idempotente():
    m = _mappa(schemi.OSINT_TOOL_SCHEMAS)
    pr = m["function"]["parameters"]["properties"]
    assert {"seleziona", "deseleziona"} <= set(pr["azione"]["enum"])
    assert {"raggio_km", "bounds", "query"} <= set(pr)
    assert schemi.mappa_con_bus(m) == m
    assert pr["azione"]["enum"].count("seleziona") == 1


def test_schema_vista_senza_argomenti():
    v = next(s for s in schemi.OSINT_TOOL_SCHEMAS if s["function"]["name"] == "osint_vista")
    assert v["function"]["parameters"]["properties"] == {}
    assert "osint_zona" in v["function"]["description"]


def test_osint_vista_e_registrato_e_classificato():
    from src.agent_tools import OSINT_TOOL_NAMES, TOOL_TAGS
    from src.tool_index import BUILTIN_TOOL_DESCRIPTIONS
    from src.tool_security import PLAN_MODE_READONLY_TOOLS, plan_mode_disabled_tools
    assert "osint_vista" in T.SHADOWBROKER_TOOL_HANDLERS and "osint_vista" in OSINT_TOOL_NAMES and "osint_vista" in TOOL_TAGS
    assert "osint_vista" in BUILTIN_TOOL_DESCRIPTIONS
    assert "osint_vista" in PLAN_MODE_READONLY_TOOLS and "osint_vista" not in plan_mode_disabled_tools()


def test_vista_e_una_lettura_che_non_arma_il_cruscotto():
    from src.tool_capabilities import ToolEffect, capabilities_for_action
    cap = capabilities_for_action("osint_vista", "{}")
    assert ToolEffect.BROKERED_NETWORK_READ in cap.effects and ToolEffect.UI_SIDE_EFFECT not in cap.effects
