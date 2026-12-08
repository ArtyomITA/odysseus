"""satellite2 (LOTTO 1b): osint_satellite impara 'immagini' (GET /api/ai/satellite-images) e 'mostra' (show_satellite o
show_sentinel). Il gestore le accetta sempre; lo schema le dichiara solo col flag satellite2 (con_v2). 'mostra' e' R."""
import json

import pytest

from src import harness_v7 as v7
from src import tool_capabilities as tc
from src.agent_tools import shadowbroker_tools as T
from src.shadowbroker import schemi


class ClienteFinto:
    def __init__(self, get=None, cmd=None):
        self.chiamate = []
        self._get, self._cmd = get, cmd or {}

    def http_get(self, percorso, parametri=None, timeout=None):
        self.chiamate.append(("GET", percorso, parametri))
        return self._get

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append(("CMD", cmd, args))
        return self._cmd


@pytest.fixture
def sat(monkeypatch):
    def _fai(cliente):
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: cliente)
        return T.SatelliteTool()
    return _fai


def _dati(esito):
    assert esito.get("exit_code") == 0, esito
    return json.loads(esito["output"])


SCENE = {"ok": True, "scenes": [
    {"scene_id": "S2B_MSIL2A_20261203T0923", "datetime": "2026-12-03T09:23:29Z", "cloud_cover": 4.2,
     "platform": "Sentinel-2B", "thumbnail_url": "https://x/sig?very-long", "fullres_url": "https://y"},
    {"scene_id": None, "datetime": None, "cloud_cover": None, "platform": "Esri World Imagery", "fallback": True}]}


def test_immagini_lista_numerata_con_data(sat):
    c = ClienteFinto(get=SCENE)
    d = _dati(sat(c).run({"azione": "immagini", "luogo": "47.1,37.5", "quante": 9}, {}))
    assert c.chiamate == [("GET", "/api/ai/satellite-images", {"lat": 47.1, "lng": 37.5, "count": 5})]
    a, b = d["scene"]
    assert a == {"n": 1, "id": "S2B_MSIL2A_20261203T0923", "etichetta": "Sentinel-2B 2026-12-03, clouds 4%",
                 "data": "2026-12-03"}
    assert b["id"] == "scena:2" and "undated" in b["etichetta"]
    assert "NOT today" in d["leggi_cosi"] and "url" not in json.dumps(d)
    assert len(v7.liste_json(json.dumps(d))[0]) == 2  # S2 risolve "la seconda"


def test_mostra_satellite_e_sentinel(sat):
    c = ClienteFinto(cmd={"displayed": True, "scene": {"datetime": "2026-12-01T10:00:00Z", "platform": "Sentinel-2A"}})
    d = _dati(sat(c).run({"azione": "mostra", "luogo": "34.9,35.9"}, {}))
    assert c.chiamate == [("CMD", "show_satellite", {"lat": 34.9, "lng": 35.9})]
    assert d["richiesto"] is True and d["data_scena"] == "2026-12-01" and "REQUESTED" in d["leggi_cosi"]

    c = ClienteFinto(cmd={"displayed": True, "note": "No Copernicus keys on the server"})
    d = _dati(sat(c).run({"azione": "mostra", "luogo": "34.9,35.9", "fonte": "sentinel", "preset": "NDVI"}, {}))
    assert c.chiamate == [("CMD", "show_sentinel", {"lat": 34.9, "lng": 35.9, "preset": "NDVI"})]
    assert d["nota"].startswith("No Copernicus") and "data_scena" not in d


def test_schema_solo_col_flag():
    base = next(s for s in schemi.OSINT_TOOL_SCHEMAS if s["function"]["name"] == "osint_satellite")
    assert base["function"]["parameters"]["properties"]["azione"]["enum"] == ["termico", "passaggi"]
    assert v7.con_v2([base], fl=set()) == [base]
    nuovo = v7.con_v2([base], fl={"satellite2"})[0]
    p = nuovo["function"]["parameters"]["properties"]
    assert p["azione"]["enum"] == ["termico", "passaggi", "immagini", "mostra"] and "quante" in p and "fonte" in p
    assert len(nuovo["function"]["description"]) < 900
    assert schemi.con_variante(nuovo, "satellite2") == nuovo  # idempotente
    assert base["function"]["parameters"]["properties"]["azione"]["enum"] == ["termico", "passaggi"]  # copia


def test_strumenti_fissi_col_flag(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,satellite,satellite2")
    lista = v7.strumenti_fissi(domanda="ci sono foto satellitari recenti di Mariupol?")
    s = [t for t in lista if v7._nome(t) == "osint_satellite"]
    assert len(s) == 1 and "mostra" in s[0]["function"]["parameters"]["properties"]["azione"]["enum"]


@pytest.mark.parametrize("domanda", ["ci sono foto satellitari recenti di Mariupol?",
                                     "fammi vedere il porto di Tartus dal satellite",
                                     "show me satellite imagery of Gaza port", "immagini satellitari di Kherson"])
def test_lessico_si(domanda):
    assert v7.nomi_4b(domanda, fl={"satellite2"}) == ["osint_satellite"], domanda
    assert v7.nomi_4b(domanda, fl={"satellite", "satellite2"}).count("osint_satellite") == 1


@pytest.mark.parametrize("domanda", ["dammi la foto da Google Earth di casa mia", "foto satellitari del meteo di domani",
                                     "immagini dal satellite Sky non arrivano al decoder", "ciao"])
def test_lessico_no(domanda):
    assert v7.nomi_4b(domanda, fl={"satellite2"}) == [], domanda


def test_mostra_e_r_il_resto_l():
    c = lambda az: json.dumps({"azione": az, "luogo": "Roma"})
    assert tc.classe_azione_sb("osint_satellite", c("mostra")) == "R"
    for az in ("termico", "passaggi", "immagini"):
        assert tc.classe_azione_sb("osint_satellite", c(az)) == "L"
    assert tc.classe_azione_sb("osint_satellite", json.dumps({"luogo": "Roma"})) == "L"  # assente = termico
    eff = tc.capabilities_for_action("osint_satellite", c("mostra")).effects
    assert tc.ToolEffect.UI_SIDE_EFFECT in eff
    eff = tc.capabilities_for_action("osint_satellite", c("termico")).effects
    assert tc.ToolEffect.UI_SIDE_EFFECT not in eff


def test_spento_di_serie():
    assert "satellite2" not in v7.PREDEFINITI.split(",")
