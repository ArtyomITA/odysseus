"""sorv2 (LOTTO 1b): osint_sorveglianza col flag sorv2 crea le watch di add_watch per tipo (prima finivano in
track_entity) e ogni esito elenca le watch attive. Solo client finti: niente scritture vere."""
import json

import pytest

from src import harness_v7 as v7
from src.agent_tools import shadowbroker_tools as T
from src.shadowbroker import schemi

ATTIVE = {"watches": [{"id": "w1", "type": "keyword", "params": {"keyword": "Rheinmetall"}, "fires": 2},
                      {"id": "w2", "type": "geofence", "params": {"lat": 46.5, "lng": 30.7, "radius_km": 100}}]}


class ClienteFinto:
    def __init__(self, risposte):
        self.chiamate, self.risposte = [], risposte

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args))
        r = self.risposte.get(cmd)
        if isinstance(r, Exception):
            raise r
        return r


def _dati(esito):
    assert esito.get("exit_code") == 0, esito
    return json.loads(esito["output"])


@pytest.fixture
def sorv(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "sorv2")

    def _fai(risposte):
        c = ClienteFinto(dict({"list_watches": ATTIVE}, **risposte))
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
        return c, T.SorveglianzaTool()
    return _fai


@pytest.mark.parametrize("tipo,bersaglio,atteso", [
    ("parola", "Rheinmetall", ("keyword", {"keyword": "Rheinmetall", "include_telegram": True})),
    ("telegram", "Odesa", ("telegram_rhetoric", {"keywords": ["Odesa"], "min_risk_score": 7})),
    ("mercato", "Taiwan", ("prediction_market", {"query": "Taiwan"})),
    ("callsign", "rch 123", ("track_callsign", {"callsign": "RCH123"})),
    ("matricola", "i-abcd", ("track_registration", {"registration": "I-ABCD"})),
])
def test_tipi_su_add_watch(sorv, tipo, bersaglio, atteso):
    c, t = sorv({"add_watch": {"id": "w9", "type": atteso[0], "params": atteso[1], "fires": 0}})
    d = _dati(t.run({"azione": "aggiungi", "tipo": tipo, "bersaglio": bersaglio}, {}))
    assert c.chiamate[0] == ("add_watch", {"type": atteso[0], "params": atteso[1]})
    assert d["creata"]["id"] == "w9" and d["creata"]["tipo"] == tipo
    assert "rimuovi id w9" in d["leggi_cosi"] and "Never promise" in d["leggi_cosi"]
    assert [w["id"] for w in d["attive"]] == ["w1", "w2"]


def test_attive_compatte_e_elenca(sorv):
    c, t = sorv({})
    d = _dati(t.run({}, {}))
    assert d["azione"] == "elenca" and "watch" not in d
    assert d["attive"] == [{"id": "w1", "tipo": "keyword", "cosa": "Rheinmetall", "scatti": 2},
                           {"id": "w2", "tipo": "geofence", "cosa": "46.5,30.7 100 km", "scatti": 0}]


def test_senza_tipo_resta_la_via_vecchia_con_attive(sorv):
    c, t = sorv({"track_entity": {"id": "w5"}})
    d = _dati(t.run({"bersaglio": "Air Force One"}, {}))
    assert c.chiamate[0] == ("track_entity", {"query": "Air Force One"})
    assert "rimuovi id w5" in d["leggi_cosi"] and len(d["attive"]) == 2


def test_errori_dichiarati(sorv):
    c, t = sorv({"add_watch": RuntimeError("403 tier")})
    e = t.run({"tipo": "parola", "bersaglio": "x"}, {})
    assert e["exit_code"] != 0 and "NOT created" in json.dumps(e)
    c, t = sorv({"add_watch": {"ok": False, "detail": "type required"}})
    assert "no watch id" in json.dumps(t.run({"tipo": "mercato", "bersaglio": "x"}, {}))
    c, t = sorv({})
    assert "serve il bersaglio" in json.dumps(t.run({"tipo": "callsign"}, {}))
    assert c.chiamate == []


def test_schema_solo_col_flag_e_spento_di_serie(monkeypatch):
    base = next(s for s in schemi.OSINT_TOOL_SCHEMAS if s["function"]["name"] == "osint_sorveglianza")
    assert v7.con_v2([base], fl=set()) == [base]
    assert "tipo" in v7.con_v2([base], fl={"sorv2"})[0]["function"]["parameters"]["properties"]
    assert "sorv2" not in v7.PREDEFINITI.split(",")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti")
    c = ClienteFinto({"list_watches": ATTIVE})
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    assert _dati(T.SorveglianzaTool().run({}, {})) == {"azione": "elenca", "watch": ATTIVE}
