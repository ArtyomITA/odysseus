"""M9 lotto 2, chunk 3 della verifica T27 (VERIFICA): dati e frasi di lettura negli strumenti, senza rete e senza modello.
U76: `osint_mappa evidenzia` dice di che tipo sono gli id accesi (eventi gdelt dette 'navi'); con segni2.
U84/U89/U76: `osint_militare` dice quale conteggio dare, il raggio vero e che non vede il radar; con zona2."""
import json

import pytest

from src.agent_tools import shadowbroker_tools as T
from src.shadowbroker import briefing as B


class Mappa:
    def __init__(self):
        self.log = []

    def comando(self, cmd, args=None, timeout=None):
        self.log.append((cmd, args))
        return {"queued": True}


class Store:
    def __init__(self, dettagli):
        self.dettagli = dettagli

    def dettaglio(self, i):
        return self.dettagli.get(i)


def _dati(r):
    assert r.get("exit_code") == 0, r
    return json.loads(r["output"])


@pytest.fixture(autouse=True)
def _pulito():
    T._SEGNI_CODICE.update(punti=[], t=0.0, ttl=0)
    T._SCELTA_CODICE.update(ids=frozenset(), t=0.0)
    yield
    T._SEGNI_CODICE.update(punti=[], t=0.0, ttl=0)


def _evidenzia(monkeypatch, flag):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", flag)
    dett = {"gdelt:248607": {"_id": "gdelt:248607", "lat": 46.5, "lng": 30.7, "title": "Strike near Odesa"},
            "ships:0f12ab": {"_id": "ships:0f12ab", "lat": 46.4, "lng": 30.9, "name": "CARGO ONE"}}
    monkeypatch.setattr("src.shadowbroker.store.get_store", lambda: Store(dett))
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: Mappa())
    return _dati(T.MappaTool().run({"azione": "evidenzia", "ids": ["gdelt:248607", "ships:0f12ab"]}, {}))


def test_evidenzia_dice_di_che_tipo_sono_gli_id_accesi(monkeypatch):
    d = _evidenzia(monkeypatch, "strumenti,segni2")
    assert [v["tipo"] for v in d["evidenziati"]] == ["gdelt", "ships"]
    assert "never call events 'ships'" in d["leggi_cosi"] and "nothing to highlight" in d["leggi_cosi"]
    assert "does NOT hide, switch off" in d["leggi_cosi"]  # R4 (corr. 2): evidenzia non nasconde, sempre


def test_evidenzia_senza_segni2_resta_quello_di_prima(monkeypatch):
    d = _evidenzia(monkeypatch, "strumenti")
    assert all("tipo" not in v for v in d["evidenziati"])
    # R4 (corr. 2, h1/h3): la frase "evidenzia non nasconde, non chiamare livelli" c'e' SEMPRE, anche senza segni2
    assert "does NOT hide" in d["leggi_cosi"] and "never 'hidden' / 'nascosti'" in d["leggi_cosi"]
    assert "tipo = the layer" not in d["leggi_cosi"]


MIL = {"tipo": "movimenti_militari", "ora_utc": "2026-12-09T13:40:00+00:00",
       "centro": {"nome": "Odessa", "lat": 46.48, "lng": 30.73, "raggio_km": 1000},
       "totali": {"velivoli_notevoli_tracciati": 328, "di_cui_militari_o_governativi": 224, "voli_militari_da_adsb": 112,
                  "navi_militari": 0},
       "navi_civili_escluse": {"quante": 176, "per_tipo": {"cargo": 100}}}


def _militare(monkeypatch, flag, risposta=MIL):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", flag)
    monkeypatch.setattr(B, "militare", lambda **k: dict(risposta))
    return _dati(T.MilitareTool().run({"luogo": "Odessa"}, {}))


def test_militare_dice_il_conteggio_da_dare_il_raggio_e_cosa_non_vede(monkeypatch):
    d = _militare(monkeypatch, "strumenti,zona2")
    t = d["leggi_cosi"]
    assert "THE count to give" in t and "never add the totals together" in t and "ora_utc" in t
    assert "1000 km around Odessa" in t and "quota_m is metres" in t
    assert "say both radii" in t and "never answer 'no radar anomalies'" in t
    assert d["totali"]["di_cui_militari_o_governativi"] == 224  # il dato resta intero


def test_militare_senza_luogo_e_tutto_il_mondo(monkeypatch):
    mondo = {k: v for k, v in MIL.items() if k != "centro"}
    assert "whole world" in _militare(monkeypatch, "strumenti,zona2", mondo)["leggi_cosi"]


def test_militare_senza_flag_o_senza_totali_resta_quello_di_prima(monkeypatch):
    assert "leggi_cosi" not in _militare(monkeypatch, "strumenti")
    assert "leggi_cosi" not in _militare(monkeypatch, "strumenti,zona2", {"tipo": "movimenti_militari", "errore": "x"})
