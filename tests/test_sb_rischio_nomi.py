"""D1 live (VERIFICA #1187), M9 punto 4: i nomi dei posti nel rischio (q8), la pagina nuova non si riscrive (q9),
'mancano' non e' 'niente' (q3). Client finto, niente rete."""
import copy
import json

import pytest

from src.agent_tools import shadowbroker_tools as T


class Finto:
    def __init__(self, risposte, nomi=None, guasto=None):
        self.risposte, self.nomi, self.guasto = risposte, nomi or {}, guasto
        self.http = []

    def comando(self, nome, args=None, timeout=None):
        return copy.deepcopy(self.risposte[nome])  # come il JSON vero: nuovo a ogni chiamata

    def http_get(self, percorso, parametri=None, timeout=None):
        self.http.append((percorso, dict(parametri or {})))
        if self.guasto:
            raise self.guasto
        return {"label": self.nomi.get((round(parametri["lat"], 2), round(parametri["lng"], 2)), "Unknown")}


class FintoSenzaHttp:  # il finto dei test vecchi: solo `comando`
    def __init__(self, risposte):
        self.risposte = risposte

    def comando(self, nome, args=None, timeout=None):
        return copy.deepcopy(self.risposte[nome])


@pytest.fixture(autouse=True)
def _cache_pulita():
    T._NOMI_VICINI.clear()
    yield
    T._NOMI_VICINI.clear()


def _con(monkeypatch, finto):
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: finto)
    return finto


def _dati(r):
    assert r.get("exit_code") == 0, r
    return json.loads(r["output"])


def _voci(*pt):
    return [{"region": f"{la:.2f},{lo:.2f}", "risk": 0.5, "lat": la, "lng": lo} for la, lo in pt]


CLASSIFICA = {"alerts": _voci((48.0, 31.17), (35.86, 104.19), (1.0, 2.0)), "offset": 0, "shown": 3, "left_out": 0}
NOMI = {(48.0, 31.17): "Arbuzynka, Mykolaiv, UA", (35.86, 104.19): "Yuzhong Chengguanzhen, Gansu Sheng, CN"}


# ── q8: il nome del posto piu' vicino, solo se il geocoder lo sa ─────────────

def test_classifica_ha_il_nome_vicino_e_dice_cosa_e(monkeypatch):
    c = _con(monkeypatch, Finto({"gt_top_alerts": CLASSIFICA}, NOMI))
    d = _dati(T.RischioTool().run({"azione": "classifica"}, {}))
    al = d["top"]["alerts"]
    assert al[0]["vicino_a"] == "Arbuzynka, Mykolaiv, UA" and al[1]["vicino_a"].endswith("CN")
    assert "vicino_a" not in al[2]  # "Unknown": nessun nome, mai uno inventato
    assert all(p == "/api/geocode/reverse" and q["local_only"] == "true" for p, q in c.http)  # solo l'elenco offline
    assert "nearest town of an offline list" in d["leggi_cosi"] and "NOT the region's own name" in d["leggi_cosi"]


def test_un_punto_di_mare_non_e_in_quella_citta(monkeypatch):  # REVISORE #1354: reverse_geocoder da' la citta' piu' vicina anche a mille km
    mare = {"alerts": _voci((30.0, -40.0)), "offset": 0, "shown": 1, "left_out": 0}  # Atlantico aperto: il geocoder risponde Ribeira Grande
    _con(monkeypatch, Finto({"gt_top_alerts": mare}, {(30.0, -40.0): "Ribeira Grande, Azores, PT"}))
    d = _dati(T.RischioTool().run({"azione": "classifica"}, {}))
    assert d["top"]["alerts"][0]["vicino_a"] == "Ribeira Grande, Azores, PT"
    t = d["leggi_cosi"]
    assert "hundreds of km" in t and "at sea" in t and "never 'in <name>'" in t and "la citta' piu' vicina nell'elenco" in t


def test_classifica_senza_nomi_resta_quella_di_prima(monkeypatch):
    for finto in (FintoSenzaHttp({"gt_top_alerts": CLASSIFICA}), Finto({"gt_top_alerts": CLASSIFICA}, guasto=OSError("giu'"))):
        T._NOMI_VICINI.clear()
        _con(monkeypatch, finto)
        d = _dati(T.RischioTool().run({"azione": "classifica"}, {}))
        assert not any("vicino_a" in x for x in d["top"]["alerts"])
        assert "offline list" not in d["leggi_cosi"] and "never guess a country" in d["leggi_cosi"]


def test_un_guasto_ferma_le_chiamate_e_non_rompe_la_risposta(monkeypatch):
    c = _con(monkeypatch, Finto({"gt_top_alerts": CLASSIFICA}, guasto=TimeoutError("lento")))
    d = _dati(T.RischioTool().run({"azione": "classifica"}, {}))
    assert len(c.http) == 1 and len(d["top"]["alerts"]) == 3  # una sola prova, poi basta


def test_lo_stesso_punto_si_chiede_una_volta_sola(monkeypatch):
    c = _con(monkeypatch, Finto({"gt_top_alerts": CLASSIFICA}, NOMI))
    T.RischioTool().run({"azione": "classifica"}, {})
    T.RischioTool().run({"azione": "classifica"}, {})
    assert len(c.http) == 3


def test_la_mappa_ha_i_nomi_e_il_global_no(monkeypatch):
    mappa = {"enabled": True, "heatmap": {"shown": 2, "of": 9, "features": [
        {"region": "48.00,31.17", "risk": 0.31, "lat": 48.0, "lng": 31.17},
        {"region": "global", "risk": 0.2961}]}}
    c = _con(monkeypatch, Finto({"gt_risk_heatmap": mappa}, NOMI))
    d = _dati(T.RischioTool().run({"azione": "mappa"}, {}))
    assert "(lat 48.0, lng 31.17, vicino_a Arbuzynka, Mykolaiv, UA)" in d["regioni"][0]
    assert "vicino_a" not in d["regioni"][1] and len(c.http) == 1  # "global" non e' un punto: nemmeno una chiamata
    assert "offline list" in d["leggi_cosi"] and "never guess a country" in d["leggi_cosi"]
    assert len(json.dumps(d)) < 4000


def test_i_nomi_sono_al_massimo_trenta(monkeypatch):
    tante = {"alerts": _voci(*[(i / 10, i / 10) for i in range(40)]), "offset": 0, "shown": 40, "left_out": 0}
    c = _con(monkeypatch, Finto({"gt_top_alerts": tante}, {}))
    T.RischioTool().run({"azione": "classifica"}, {})
    assert len(c.http) == T._NOMI_VICINI_TETTO


# ── q9: la pagina dopo la prima riparte da li' e non si riscrive ──────────────

def test_pagina_nuova_dice_da_dove_parte_e_di_non_riscrivere(monkeypatch):
    seconda = {"alerts": _voci((9.0, 9.0)), "offset": 10, "shown": 1, "left_out": 4}
    _con(monkeypatch, FintoSenzaHttp({"gt_top_alerts": seconda}))
    d = _dati(T.RischioTool().run({"azione": "classifica", "da": 10}, {}))
    assert "starts at rank 11" in d["leggi_cosi"] and "never write '(vari)'" in d["leggi_cosi"]
    assert "Say nothing about their scores" in d["leggi_cosi"]  # le 4 non lette: niente "tutte uguali"
    assert "da=11" in d["leggi_cosi"]


def test_prima_pagina_senza_frase_della_pagina_nuova(monkeypatch):
    _con(monkeypatch, FintoSenzaHttp({"gt_top_alerts": CLASSIFICA}))
    d = _dati(T.RischioTool().run({"azione": "classifica"}, {}))
    assert "starts at rank" not in d["leggi_cosi"]

# q3 ('mancano' non e' 'niente') sta in tests/test_sb_intorno.py, accanto ai suoi finti.
