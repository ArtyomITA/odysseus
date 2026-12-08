"""zona2 (LOTTO 1a): osint_zona col flag zona2 legge brief_area (compact, context false) per vicini e notizie sul posto,
entities_near per 'chi c'e' qui', la vista quando il luogo manca. Spento di serie: senza flag resta briefing.zona."""
import json

import pytest

from src import harness_v7 as v7
from src.agent_tools import shadowbroker_tools as T
from src.shadowbroker import schemi
from src.shadowbroker.store import get_store

VISTA = {"view": {"center": {"lat": 49.99, "lng": 36.23}, "bounds": [35.9, 49.8, 36.6, 50.2], "zoom": 10},
         "layers_on": ["ships_cargo"], "age_s": 3}
VICINI = {"results": [{"source_layer": "private_jets", "label": "N851TM", "lat": 35.7135, "lng": -84.0583,
                       "distance_km": 47.75, "type": "private_jet", "id": "abacc4"},
                      {"source_layer": "ships", "label": "SEA STAR", "lat": 35.6, "lng": -83.7, "distance_km": 52.1,
                       "type": "ship", "id": "mmsi1"}],
          "version": 4344, "truncated": False, "total_in_radius": 4}
BRIEF = {"center": {"lat": 49.99, "lng": 36.23}, "radius_km": 50.0, "nearby": {"results": [], "truncated": False},
         "topic_news": {"results": [{"source_layer": "gdelt", "title": "Kharkiv", "kind": "place",
                                     "pub_date": "2026-12-08T06:00:00Z", "source": "GDELT"}]}}


class ClienteFinto:
    def __init__(self, risposte):
        self.chiamate, self.risposte = [], risposte

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args))
        r = self.risposte.get(cmd)
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def zona(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "zona2")
    locale = {"vicino": {"earthquakes": {"quanti": 1, "primi": [{"id": "earthquakes:aa11bb", "etichetta": "M3.1"}]},
                         "ships": {"quanti": 2, "primi": []}}}
    monkeypatch.setattr("src.shadowbroker.briefing.zona", lambda **k: locale)

    def _fai(risposte):
        c = ClienteFinto(risposte)
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
        return c, T.ZonaTool()
    return _fai


def _dati(esito):
    assert esito.get("exit_code") == 0, esito
    return json.loads(esito["output"])


def test_brief_area_compatto_senza_contesto(zona):
    c, t = zona({"brief_area": BRIEF})
    d = _dati(t.run({"luogo": "49.99,36.23", "raggio_km": 30}, {}))
    assert c.chiamate == [("brief_area", {"lat": 49.99, "lng": 36.23, "radius_km": 30.0, "limit": 15, "compact": True,
                                          "context": False})]
    assert d["vicini"] == [] and "NOT 'quiet area'" in d["leggi_cosi"] and "30 km" in d["leggi_cosi"]
    n = d["notizie_sul_posto"][0]
    assert n["n"] == 1 and n["data"].startswith("2026-12-08") and n["fonte"] == "GDELT" and "place name" in n["nota"]
    assert list(d["livelli_locali"]) == ["earthquakes"]  # navi gia' in vicini


def test_nome_va_in_query(zona, monkeypatch):
    monkeypatch.setattr(T, "_punto_da", lambda a: (49.99, 36.23))
    c, t = zona({"brief_area": BRIEF})
    t.run({"luogo": "Kharkiv"}, {})
    assert c.chiamate[0][1]["query"] == "Kharkiv" and c.chiamate[0][1]["radius_km"] == 50.0


def test_qui_legge_la_vista(zona):
    c, t = zona({"get_view_state": VISTA, "brief_area": BRIEF})
    d = _dati(t.run({"luogo": "qui"}, {}))
    assert [x[0] for x in c.chiamate] == ["get_view_state", "brief_area"]
    assert c.chiamate[1][1]["lat"] == 49.99 and "query" not in c.chiamate[1][1] and d["da_vista"] is True


def test_mappa_chiusa_lo_dice(zona):
    c, t = zona({"get_view_state": RuntimeError("no dashboard connected")})
    e = t.run({}, {})
    assert e["exit_code"] == 1 and "Ask the user which place" in e["error"]
    c, t = zona({"get_view_state": {**VISTA, "stale": True}})
    assert "closed" in t.run({"luogo": "qui"}, {})["error"]


def test_chi_ce_qui_entities_near(zona):
    c, t = zona({"entities_near": VICINI})
    d = _dati(t.run({"luogo": "35.5,-83.6", "vicini": True}, {}))
    assert c.chiamate == [("entities_near", {"lat": 35.5, "lng": -83.6, "radius_km": 10.0, "limit": 15,
                                             "compact": True})]
    v = d["vicini"][0]
    assert v["etichetta"] == "N851TM jet privato, 47.8 km" and v["id"].startswith("vicini:") and d["altri"] == 2
    assert get_store().dettaglio(v["id"])["label"] == "N851TM"  # osint_dettaglio / evidenzia lo ritrovano
    assert len(v7.liste_json(json.dumps(d))[0]) == 2 and d["vicini"][1]["etichetta"].startswith("SEA STAR nave")
    assert "10 km" in d["leggi_cosi"]


def test_schema_solo_col_flag():
    base = next(s for s in schemi.OSINT_TOOL_SCHEMAS if s["function"]["name"] == "osint_zona")
    assert v7.con_v2([base], fl=set()) == [base]
    nuovo = v7.con_v2([base], fl={"zona2"})[0]
    assert "vicini" in nuovo["function"]["parameters"]["properties"] and "qui" in nuovo["function"]["description"]
    assert schemi.con_variante(nuovo, "zona2") == nuovo


def test_spento_di_serie(monkeypatch):
    assert "zona2" not in v7.PREDEFINITI.split(",")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti")
    monkeypatch.setattr("src.shadowbroker.briefing.zona", lambda **k: {"vecchio": k["luogo"]})
    assert _dati(T.ZonaTool().run({"luogo": "Odessa"}, {})) == {"vecchio": "Odessa"}
