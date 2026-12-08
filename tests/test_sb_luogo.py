"""osint_luogo (LOTTO 1a): geocodifica + /api/region-dossier, senza i campi finti (0, "Unknown", liste vuote)."""
import json

import pytest

from src import harness_v7 as v7
from src.agent_tools import shadowbroker_tools as T
from src.shadowbroker import schemi

DOSSIER = {
    "coordinates": {"lat": 46.64, "lng": 32.61},
    "location": {"city": "Kherson", "country": "Ukraine", "display_name": "Kherson, Kherson Oblast, Ukraine"},
    "country": {"name": "Ukraine", "official_name": "", "source": "wikidata", "leader": "Unknown",
                "government_type": "Unknown", "population": 0, "capital": "Kyiv", "languages": ["Ukrainian"],
                "currencies": [], "region": "Europe", "subregion": "", "area_km2": 603628, "flag_emoji": "x"},
    "local": {"name": "Kherson", "state": "Kherson Oblast", "description": "city in southern Ukraine",
              "summary": "parola " * 200, "thumbnail": "https://img"},
}


class ClienteFinto:
    def __init__(self, risposta=None, errore=None):
        self.get = []
        self._r, self._e = risposta, errore

    def http_get(self, percorso, parametri=None, timeout=None):
        self.get.append((percorso, parametri))
        if self._e:
            raise self._e
        return self._r


@pytest.fixture
def luogo(monkeypatch):
    def _fai(cliente):
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: cliente)
        return T.LuogoTool()
    return _fai


def _dati(esito):
    assert esito.get("exit_code") == 0, esito
    return json.loads(esito["output"])


def test_registrato_con_schema():
    assert "osint_luogo" in T.SHADOWBROKER_TOOL_HANDLERS and "osint_luogo" in T.OSINT_TOOL_NAMES
    s = next(s for s in schemi.OSINT_TOOL_SCHEMAS if s["function"]["name"] == "osint_luogo")
    assert s["function"]["parameters"]["required"] == ["luogo"] and len(s["function"]["description"]) < 900


def test_scheda_senza_campi_finti(luogo):
    c = ClienteFinto(DOSSIER)
    d = _dati(luogo(c).run({"luogo": "46.64, 32.61"}, {}))
    assert c.get == [("/api/region-dossier", {"lat": 46.64, "lng": 32.61})]
    p = d["paese"]
    assert p["name"] == "Ukraine" and p["capital"] == "Kyiv" and p["languages"] == ["Ukrainian"]
    for finto in ("leader", "government_type", "population", "currencies", "official_name", "subregion", "flag_emoji"):
        assert finto not in p, finto
    assert "thumbnail" not in d["posto"] and len(d["posto"]["summary"]) <= 604
    assert d["dove"].startswith("Kherson") and d["lat"] == 46.64
    assert "COUNTRY" in d["leggi_cosi"] and "never fill it in" in d["leggi_cosi"]


def test_mare_aperto(luogo):
    d = _dati(luogo(ClienteFinto({"coordinates": {}, "location": {}, "country": None, "local": None,
                                  "error": "No country data"})).run({"luogo": "0,0"}, {}))
    assert d["lat"] == 0.0 and d["lng"] == 0.0 and "No country data" in d["leggi_cosi"]


def test_senza_luogo_ed_errore(luogo):
    assert luogo(ClienteFinto(DOSSIER)).run({}, {})["exit_code"] != 0
    e = luogo(ClienteFinto(errore=RuntimeError("timeout"))).run({"luogo": "1,2"}, {})
    assert e["exit_code"] != 0 and "timeout" in e["error"]


FL = {"luogo", "rischio"}


@pytest.mark.parametrize("domanda", ["parlami di questo posto", "che posto è Kherson?", "dammi il dossier di Tartus",
                                     "in che paese è Goma?", "che lingua si parla a Goma?",
                                     "tell me about this place", "country profile of Niger", "Scheda di Roma"])
def test_lessico_si(domanda):
    assert "osint_luogo" in v7.nomi_4b(domanda, fl=FL), domanda


@pytest.mark.parametrize("domanda", ["dossier di rischio del Sahel", "dammi il profilo LinkedIn di Mario Rossi",
                                     "parlami di questo progetto", "che posto è questo ristorante?", "ciao",
                                     "cosa succede a Kherson?", "apri la scheda di quell'aereo",
                                     "apri la scheda della nave", "scheda tecnica del drone"])
def test_lessico_no(domanda):
    assert "osint_luogo" not in v7.nomi_4b(domanda, fl=FL), domanda


def test_spento_di_serie():
    assert "luogo" not in v7.PREDEFINITI.split(",")
