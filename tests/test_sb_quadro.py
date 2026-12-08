"""osint_quadro (LOTTO 1a): il quadro senza un luogo su what_changed, run_playbook, get_correlations, get_fetch_health.

Cliente finto: nessuna chiamata vera. Verifica comandi e argomenti, liste numerate con id che S2 (liste_json) legge,
la nota "leggi_cosi", il primo controllo onesto (nessun "prima") e il secondo con gli id nuovi.
"""
import json

import pytest

from src import harness_v7 as v7
from src.agent_tools import shadowbroker_tools as T
from src.shadowbroker import schemi


class ClienteFinto:
    def __init__(self, risposte=None, errore=None):
        self.chiamate = []
        self._risposte = risposte or {}
        self._errore = errore

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args or {}))
        if self._errore is not None:
            raise self._errore
        r = self._risposte.get(cmd, {})
        return r(args or {}) if callable(r) else r


@pytest.fixture
def quadro(monkeypatch):
    monkeypatch.setattr(T, "_QUADRO_VISTO", {})

    def _fai(cliente):
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: cliente)
        return T.QuadroTool()
    return _fai


def _dati(esito):
    assert esito.get("exit_code") == 0, esito
    return json.loads(esito["output"])


def _notizia(titolo, rischio=1):
    return {"title": titolo, "link": f"https://x.example/{titolo.replace(' ', '-')}", "risk_score": rischio,
            "source": "Reuters"}


def test_registrato_con_schema():
    assert "osint_quadro" in T.SHADOWBROKER_TOOL_HANDLERS and "osint_quadro" in T.OSINT_TOOL_NAMES
    s = next(s for s in schemi.OSINT_TOOL_SCHEMAS if s["function"]["name"] == "osint_quadro")
    p = s["function"]["parameters"]
    assert p["required"] == ["azione"] and len(s["function"]["description"]) < 900
    assert set(p["properties"]["azione"]["enum"]) == {"cambiato", "buongiorno", "caldo", "controllo", "anomalie",
                                                       "freschezza"}


def test_cambiato_prima_volta_onesto_poi_solo_i_nuovi(quadro):
    giro = {"n": 0}

    def what_changed(args):
        giro["n"] += 1
        notizie = [_notizia("a"), _notizia("b")] + ([_notizia("c", 9)] if giro["n"] > 1 else [])
        return {"layer_versions": {"news": giro["n"], "earthquakes": 4}, "layers": {"news": notizie}, "truncated": {}}

    c = ClienteFinto({"what_changed": what_changed})
    t = quadro(c)
    d1 = _dati(t.run({"azione": "cambiato", "livelli": ["news", "earthquakes"]}, {}))
    assert d1["prima_volta"] is True and "FIRST" in d1["leggi_cosi"] and "cambi" not in d1
    assert c.chiamate[0] == ("what_changed", {"layers": ["news", "earthquakes"], "limit_per_layer": 25})

    d2 = _dati(t.run({"azione": "cambiato", "livelli": "news, earthquakes"}, {}))
    assert c.chiamate[1][1]["since_layer_versions"] == {"news": 1, "earthquakes": 4}
    assert [x["livello"] for x in d2["cambi"]] == ["news"] and d2["cambi"][0]["non_visti_prima"] == 1
    voce = d2["cambi"][0]["voci"][0]
    assert voce["n"] == 1 and voce["etichetta"] == "c" and voce["id"].startswith("news:")
    assert d2["invariati"] == ["earthquakes"] and "since the last check" in d2["leggi_cosi"]


def test_livelli_strani_scartati(quadro):
    c = ClienteFinto({"what_changed": {}})
    quadro(c).run({"azione": "cambiato", "livelli": ["news", "DROP TABLE", "x;y"]}, {})
    assert c.chiamate[0][1]["layers"] == ["news"]


@pytest.mark.parametrize("azione,ricetta", [("buongiorno", "morning_brief"), ("controllo", "status_check"),
                                            ("caldo", "hot_snapshot")])
def test_playbook_riassunto_compatto(quadro, azione, ricetta):
    risposta = {"playbook": ricetta, "results": [
        {"cmd": "channel_status", "ok": True, "data": {}},
        {"cmd": "get_summary", "ok": True, "data": {"counts": {"news": 40, "ships": 900, "strano": 1},
                                                    "last_updated": "2026-12-08T08:00:00Z"}},
        {"cmd": "get_layer_slice", "ok": True, "data": {"layers": {
            "news": [_notizia(f"n{i}", i) for i in range(8)],
            "earthquakes": [{"id": "us7000", "place": "Crete", "mag": 4.2}]}}}]}
    c = ClienteFinto({"run_playbook": risposta})
    d = _dati(quadro(c).run({"azione": azione}, {}))
    assert c.chiamate == [("run_playbook", {"name": ricetta})]
    assert d["canale"] == "ok" and d["conteggi"] == {"ships": 900, "news": 40}
    assert [x["etichetta"] for x in d["news"]] == ["n7", "n6", "n5", "n4", "n3"]  # i 5 a rischio piu' alto
    assert [x["n"] for x in d["news"]] == [1, 2, 3, 4, 5] and all(x["id"] for x in d["news"])
    assert d["earthquakes"][0]["id"].startswith("earthquakes:")
    assert "NO probability of war" in d["leggi_cosi"]


def test_anomalie_celle_calcolate(quadro):
    celle = [{"lat": 50, "lng": 30, "score": 40, "type": "outage", "severity": "medium", "drivers": ["a", "b"]},
             {"lat": 31, "lng": 34, "score": 90, "type": "conflict", "severity": "high", "drivers": ["c"]}]
    d = _dati(quadro(ClienteFinto({"get_correlations": celle})).run({"azione": "anomalie"}, {}))
    assert [x["id"] for x in d["celle"]] == ["cella:31_34", "cella:50_30"]
    assert "NOT confirmed" in d["leggi_cosi"]


def test_freschezza_solo_feed_malati(quadro):
    salute = {"tasks": {"news": {"condition": "healthy"},
                        "ships": {"condition": "failing", "error_count": 7, "ok_count": 1, "last_duration_ms": 120000}}}
    d = _dati(quadro(ClienteFinto({"get_fetch_health": salute})).run({"azione": "freschezza"}, {}))
    assert d["sani"] == "1 of 2" and d["in_difficolta"][0]["id"] == "ships"
    assert "120 s timeout" in d["in_difficolta"][0]["etichetta"]


def test_azione_ignota_ed_errore_del_backend(quadro):
    assert quadro(ClienteFinto()).run({"azione": "boh"}, {})["exit_code"] != 0
    e = quadro(ClienteFinto(errore=RuntimeError("down"))).run({"azione": "caldo"}, {})
    assert e["exit_code"] != 0 and "down" in e["error"]


def test_le_liste_si_leggono_con_liste_json(quadro):
    """S2 deve poter risolvere "la seconda" sugli esiti di osint_quadro."""
    risposta = {"results": [{"cmd": "get_layer_slice", "data": {"layers": {"news": [_notizia("a"), _notizia("b", 5)]}}}]}
    d = _dati(quadro(ClienteFinto({"run_playbook": risposta})).run({"azione": "caldo"}, {}))
    voci = v7.liste_json(json.dumps(d))
    assert voci and [v[0] for v in voci[0]][:2] == ["b", "a"]


FL = {"quadro"}


@pytest.mark.parametrize("domanda", ["cosa è cambiato dalle otto?", "what changed since this morning?",
                                     "cosa c'è di nuovo?", "fammi il punto della mattina",
                                     "cosa sta succedendo di importante?", "ci sono anomalie correlate?",
                                     "quali feed sono fermi?", "cos'e' cambiato dalle otto?",  # REVISORE #923
                                     # U51 (LEAD #1000): dopo il saluto c'e' una richiesta, non una ricerca sul web
                                     "Buongiorno, che e' successo stanotte?", "cosa è successo nella notte?",
                                     "what happened overnight?"])
def test_lessico_si(domanda):
    assert v7.nomi_4b(domanda, fl=FL) == ["osint_quadro"], domanda


@pytest.mark.parametrize("domanda", ["cosa è cambiato nel prezzo del bitcoin?", "ci sono anomalie radar su Odessa?",
                                     "cosa sta succedendo nel mondo?", "ciao", "cosa c'è di nuovo nel meteo?",
                                     # VERIFICA #853: fuori dominio e con un luogo (quello e' osint_storico)
                                     "Cosa è cambiato nel mio codice dalla scorsa settimana?",
                                     "What changed in the Python 3.13 release?", "what's new in the markets",
                                     "ci sono anomalie nei dati del mio foglio excel?", "Cos'è cambiato a Kherson?",
                                     "Cosa è cambiato nel Mar Nero dalla mattina?", "cos'e' cambiato a Kherson?",
                                     # REVISORE #1036 b): "stanotte" con un luogo o un fatto non e' il riassunto generale
                                     "che e' successo stanotte a Kiev?", "cosa e' successo stanotte alla partita?",
                                     "what happened overnight in Kyiv?", "cosa e' successo nella notte vicino a Odessa?"])
def test_lessico_no(domanda):
    assert v7.nomi_4b(domanda, fl=FL) == [], domanda


def test_spento_di_serie():
    assert "quadro" not in v7.PREDEFINITI.split(",") and v7.nomi_4b("cosa è cambiato?", fl=set()) == []
