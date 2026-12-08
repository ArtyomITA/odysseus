"""cerca2 (LOTTO 1b): osint_cerca col flag cerca2: ripieghi find_entity e search_telemetry (conferma e tetto messi dal
gestore), traccia da get_entity_trail, rotta di un volo da /api/route. Solo client finti."""
import json
import time

import pytest

from src import harness_v7 as v7
from src.agent_tools import shadowbroker_tools as T
from src.shadowbroker import entita, schemi
from src.shadowbroker.store import get_store

PROFILO = {"status": "trail_available", "entity_kind": "aircraft",
           "identity": {"label": "AZA123", "callsign": "AZA123", "icao24": "300abc"},
           "position": {"lat": 45.6, "lng": 9.1}}
ORA = time.time()
SCIA = {"status": "trail_available", "trail": [{"lat": 44.0, "lng": 8.0, "ts": ORA - 5 * 3600},
                                               {"lat": 45.0, "lng": 9.0, "ts": ORA - 1800},
                                               {"lat": 45.6, "lng": 9.1, "ts": ORA - 60}],
        "movement": {"bearing_deg": 31.0, "current_heading_deg": 12.5}}
AFO = {"results": [{"label": "J045KT", "callsign": "J045KT", "owner": "Indonesian Air Force", "source_layer": "military_flights",
                    "lat": -6.1, "lng": 106.8, "altitude": 2735.58, "score": 1000, "confidence": 0.99}]}


class ClienteFinto:
    def __init__(self, risposte):
        self.chiamate, self.risposte = [], risposte

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args))
        r = self.risposte.get(cmd)
        if isinstance(r, Exception):
            raise r
        return r

    def http_get(self, percorso, parametri=None, timeout=None):
        self.chiamate.append((percorso, parametri))
        return self.risposte.get("route")


def _dati(esito):
    assert esito.get("exit_code") == 0, esito
    return json.loads(esito["output"])


@pytest.fixture
def cerca(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "cerca2")

    def _fai(risposte):
        c = ClienteFinto(risposte)
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
        monkeypatch.setattr(entita, "get_client", lambda: c)
        return c, T.CercaTool()
    return _fai


def test_rotta_di_un_volo(cerca):
    c, t = cerca({"get_entity_profile": PROFILO,
                  "route": {"origin_name": "FCO: Rome Fiumicino", "dest_name": "LIN: Milan Linate"}})
    d = _dati(t.run({"query": "AZA123"}, {}))
    assert ("/api/route/AZA123", {"lat": 45.6, "lng": 9.1}) in c.chiamate
    assert d["rotta"]["da"] == "FCO: Rome Fiumicino" and d["rotta"]["a"] == "LIN: Milan Linate"
    assert not any(x[0] in ("find_entity", "search_telemetry", "get_entity_trail") for x in c.chiamate)


def test_niente_rotta_per_navi_o_rotta_vuota(cerca):
    c, t = cerca({"get_entity_profile": dict(PROFILO, entity_kind="ship"), "route": {"x": 1}})
    assert "rotta" not in _dati(t.run({"query": "AZA123"}, {})) and not any("/api/route" in x[0] for x in c.chiamate)
    c, t = cerca({"get_entity_profile": PROFILO, "route": {}})
    assert "rotta" not in _dati(t.run({"query": "AZA123"}, {}))


def test_ripiego_find_entity_numerato_da_verificare(cerca):
    c, t = cerca({"get_entity_profile": {"status": "unresolved"}, "find_flights": {"results": []},
                  "find_ships": {"results": []}, "find_entity": AFO})
    d = _dati(t.run({"query": "Air Force One"}, {}))
    assert ("find_entity", {"query": "Air Force One", "limit": 5, "compact": True}) in c.chiamate
    v = d["candidati"][0]
    assert v["n"] == 1 and v["proprietario"] == "Indonesian Air Force" and v["quota_piedi"] == 2736
    assert get_store().dettaglio(v["id"])["callsign"] == "J045KT"
    assert "da verificare" in d["nota_candidati"]
    assert not any(x[0] == "search_telemetry" for x in c.chiamate)


def test_ultimo_ripiego_search_telemetry_con_tetto(cerca):
    righe = [{"label": f"cam {i}", "source_layer": "cctv", "type": "NULL", "lat": 47.5, "lng": -122.3} for i in range(20)]
    c, t = cerca({"get_entity_profile": {"status": "unresolved"}, "find_entity": {"results": []},
                  "search_telemetry": {"results": righe}})
    d = _dati(t.run({"query": "Boeing"}, {}))
    assert ("search_telemetry", {"query": "Boeing", "limit": 8, "confirm_expensive": True, "compact": True}) in c.chiamate
    assert len(d["testo_in_altri_livelli"]) == 8 and "tipo" not in d["testo_in_altri_livelli"][0]
    c, t = cerca({"get_entity_profile": {"status": "unresolved"}, "find_entity": {"results": []},
                  "search_telemetry": RuntimeError("blocked")})
    assert "Nothing found" in _dati(t.run({"query": "zzqq"}, {}))["nota"]


def test_traccia_con_ore(cerca):
    c, t = cerca({"get_entity_profile": PROFILO, "get_entity_trail": SCIA})
    d = _dati(t.run({"query": "AZA123", "traccia": True}, {}))
    assert d["traccia"]["punti"] == 3 and d["traccia"]["rotta_media_gradi"] == 31.0 and "THIS ShadowBroker" in d["traccia"]["come_leggere"]
    d = _dati(t.run({"query": "AZA123", "traccia": True, "ore": 2}, {}))
    assert d["traccia"]["punti"] == 2 and d["traccia"]["da"] == "45.000,9.000" and "rotta_media_gradi" not in d["traccia"]
    c, t = cerca({"get_entity_profile": PROFILO, "get_entity_trail": {"status": "unresolved"}})
    assert "could not resolve" in _dati(t.run({"query": "x", "traccia": True}, {}))["traccia"]["nota"]


def test_schema_solo_col_flag_e_spento_di_serie(monkeypatch):
    base = next(s for s in schemi.OSINT_TOOL_SCHEMAS if s["function"]["name"] == "osint_cerca")
    assert v7.con_v2([base], fl=set()) == [base]
    assert {"traccia", "ore"} <= set(v7.con_v2([base], fl={"cerca2"})[0]["function"]["parameters"]["properties"])
    assert "cerca2" not in v7.PREDEFINITI.split(",")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti")
    c = ClienteFinto({"get_entity_profile": PROFILO, "route": {"origin_name": "X"}})
    monkeypatch.setattr(entita, "get_client", lambda: c)
    assert "rotta" not in _dati(T.CercaTool().run({"query": "AZA123"}, {}))
    assert [x[0] for x in c.chiamate] == ["get_entity_profile"]


def test_numera_valori_non_numerici_perdono_solo_il_campo():
    from src.agent_tools.shadowbroker_tools import _numera
    r = _numera([{"callsign": "X1", "lat": "n/d", "lng": 1, "altitude": "ground"}, {"name": "Y", "lat": 1, "lng": 2,
                                                                                    "altitude": 3000}], "cerca_candidati")
    assert "dove" not in r[0] and "quota_piedi" not in r[0] and r[0]["etichetta"] == "X1"
    assert r[1]["dove"] == "1.000,2.000" and r[1]["quota_piedi"] == 3000
