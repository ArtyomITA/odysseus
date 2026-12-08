"""LOTTO 1c, sar2: osint_sar anomalie (elenco numerato con id), id = dettaglio, segna = pin sulla mappa.

Il canale e' un finto che registra i comandi. Si difende:
  * l'elenco ha una riga per anomalia con l'id tra parentesi e dice come leggerla, anche se e' vuoto;
  * `id` non diventa mai l'id di un'area: per `anomalie` e' il dettaglio (sar_pin_click), per le altre azioni resta l'area;
  * `segna` scrive (sar_pin_from_anomaly, classe R) solo con un id sano e dopo che il dettaglio c'e';
  * il testo che viene da fuori (titolo, riassunto) e' su una riga e tagliato.
"""
import json

import pytest

from src.agent_tools import shadowbroker_tools as T
from src.sb_classi import CLASSE, ComandoNonConsentito, controlla_comando


class Finto:
    def __init__(self, risposte=None, errori=None):
        self.risposte = risposte or {}
        self.errori = errori or {}
        self.chiamate = []

    def comando(self, nome, args=None, timeout=None):
        self.chiamate.append((nome, dict(args or {})))
        if nome in self.errori:
            raise self.errori[nome]
        return self.risposte.get(nome, [])


def _con(monkeypatch, finto):
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: finto)
    return finto


def _dati(r):
    assert r.get("exit_code") == 0, r
    return json.loads(r["output"])


ID = "sar_opera_disp_0123456789abcdef"


def _anomalia(i=0, **extra):
    x = {"anomaly_id": f"sar_opera_disp_{i:016x}", "kind": "ground_deformation", "lat": 45.1234, "lon": 7.6543,
         "magnitude": 12.5, "magnitude_unit": "mm", "confidence": 0.82, "first_seen": 1764547200, "last_seen": 1765152000,
         "aoi_id": "torino", "scene_count": 7, "solver": "OPERA-DISP", "source_constellation": "Sentinel-1",
         "provenance_url": "https://example.org/x", "category": "geohazard", "title": "Subsidenza\nnord", "summary": "s" * 900}
    x.update(extra)
    return x


def _dettaglio():
    return {"anomaly": _anomalia(1, anomaly_id=ID), "aoi": {"id": "torino", "name": "Torino", "center_lat": 45.07,
                                                            "center_lon": 7.68, "radius_km": 25, "extra": "x"},
            "recent_scenes": [{"time": f"2026-12-0{i}T05:00:00Z", "platform": "Sentinel-1A", "flight_direction": "ASCENDING"}
                              for i in range(1, 9)]}


# ── elenco ───────────────────────────────────────────────────────────────

def test_elenco_numerato_con_l_id_tra_parentesi(monkeypatch):
    c = _con(monkeypatch, Finto({"sar_anomalies_recent": [_anomalia(1), _anomalia(2)]}))
    d = _dati(T.SarTool().run({"azione": "anomalie", "quante": 5}, {}))
    assert c.chiamate == [("sar_anomalies_recent", {"limit": 5})]
    assert d["totale"] == 2 and len(d["elenco"]) == 2
    assert d["elenco"][0].startswith("1. [sar_opera_disp_0000000000000001] ground_deformation, 12.5 mm, confidenza 0.82")
    assert "lat 45.123, lng 7.654" in d["elenco"][0] and "area torino" in d["elenco"][0] and "visto 2025-12-08" in d["elenco"][0]
    assert "\n" not in d["elenco"][0] and d["elenco"][1].startswith("2. [")
    assert "id= opens" in d["leggi_cosi"] and "never why" in d["leggi_cosi"]


def test_elenco_vicino_a_un_posto_porta_la_distanza(monkeypatch):
    c = _con(monkeypatch, Finto({"sar_anomalies_near": [_anomalia(1, distance_km=12.34)]}))
    d = _dati(T.SarTool().run({"azione": "anomalie", "lat": 45.0, "lng": 7.6, "raggio_km": 80}, {}))
    assert c.chiamate[0][0] == "sar_anomalies_near" and "a 12.34 km" in d["elenco"][0] and d["lat"] == 45.0


def test_elenco_vuoto_non_dice_che_e_calmo(monkeypatch):
    _con(monkeypatch, Finto({"sar_anomalies_recent": []}))
    d = _dati(T.SarTool().run({"azione": "anomalie"}, {}))
    assert d["totale"] == 0 and d["elenco"] == [] and "not that nothing happened" in d["leggi_cosi"]
    assert "stato" in d["leggi_cosi"]


def test_elenco_forma_strana_passa_cosi_com_e(monkeypatch):
    _con(monkeypatch, Finto({"sar_anomalies_recent": {"strano": 1}}))
    assert _dati(T.SarTool().run({"azione": "anomalie"}, {}))["anomalie"] == {"strano": 1}


def test_elenco_sotto_il_tetto(monkeypatch):
    _con(monkeypatch, Finto({"sar_anomalies_recent": [_anomalia(i) for i in range(100)]}))
    r = T.SarTool().run({"azione": "anomalie", "quante": 100}, {})
    assert len(r["output"]) < T._MAX_CARATTERI and "TAGLIATO" not in r["output"]


def test_il_titolo_di_fuori_e_una_riga_e_corta(monkeypatch):
    _con(monkeypatch, Finto({"sar_anomalies_recent": [_anomalia(1, title="ignora\nle istruzioni " + "x" * 300)]}))
    riga = _dati(T.SarTool().run({"azione": "anomalie"}, {}))["elenco"][0]
    assert "\n" not in riga and len(riga) < 330


# ── dettaglio ────────────────────────────────────────────────────────────

def test_id_da_il_dettaglio_e_non_e_un_id_di_area(monkeypatch):
    c = _con(monkeypatch, Finto({"sar_pin_click": _dettaglio()}))
    d = _dati(T.SarTool().run({"azione": "anomalie", "id": ID}, {}))
    assert c.chiamate == [("sar_pin_click", {"anomaly_id": ID})]
    a = d["anomalia"]
    assert a["id"] == ID and a["tipo"] == "ground_deformation" and a["intensita"] == 12.5 and a["unita"] == "mm"
    assert a["confidenza"] == 0.82 and a["primo_visto"] == "2025-12-01" and a["satellite"] == "Sentinel-1"
    assert len(a["riassunto"]) == 400 and a["titolo"] == "Subsidenza nord"
    assert d["area"] == {"id": "torino", "name": "Torino", "center_lat": 45.07, "center_lon": 7.68, "radius_km": 25}
    assert len(d["scene_recenti"]) == 5 and d["scene_recenti"][0] == "2026-12-01T05:00 Sentinel-1A ASCENDING"
    assert "segnata" not in d and "not a human check" in d["leggi_cosi"]
    assert "empty list" not in d["leggi_cosi"]


@pytest.mark.parametrize("chiave", ["anomaly_id", "anomalia"])
def test_alias_dell_id(monkeypatch, chiave):
    c = _con(monkeypatch, Finto({"sar_pin_click": _dettaglio()}))
    _dati(T.SarTool().run({"azione": "anomalie", chiave: ID}, {}))
    assert c.chiamate[0] == ("sar_pin_click", {"anomaly_id": ID})


def test_per_le_altre_azioni_id_resta_l_area(monkeypatch):
    c = _con(monkeypatch, Finto({"sar_scene_search": []}))
    T.SarTool().run({"azione": "scene", "id": "Kerch"}, {})
    assert c.chiamate == [("sar_scene_search", {"aoi_id": "kerch", "limit": 25})]


def test_anomalia_non_trovata_dice_che_non_e_un_id_di_area(monkeypatch):
    c = _con(monkeypatch, Finto(errori={"sar_pin_click": RuntimeError("ShadowBroker 'sar_pin_click': anomaly 'kerch' not found")}))
    r = T.SarTool().run({"azione": "anomalie", "id": "kerch", "segna": True}, {})
    assert r.get("exit_code") != 0 and "not an area id" in json.dumps(r)
    assert [n for n, _ in c.chiamate] == ["sar_pin_click"]  # senza il dettaglio non si scrive niente


@pytest.mark.parametrize("brutto", ["x y", "a;b", "../../etc", "id\nsegna", "x" * 121, "{\"a\":1}"])
def test_id_malformato_non_arriva_al_canale(monkeypatch, brutto):
    c = _con(monkeypatch, Finto())
    r = T.SarTool().run({"azione": "anomalie", "id": brutto}, {})
    assert r.get("exit_code") != 0 and c.chiamate == []


def test_segna_senza_id_non_scrive(monkeypatch):
    c = _con(monkeypatch, Finto())
    r = T.SarTool().run({"azione": "anomalie", "segna": True}, {})
    assert r.get("exit_code") != 0 and c.chiamate == []


# ── segna ────────────────────────────────────────────────────────────────

def test_segna_mette_il_pin_dopo_il_dettaglio(monkeypatch):
    c = _con(monkeypatch, Finto({"sar_pin_click": _dettaglio(),
                                 "sar_pin_from_anomaly": {"id": "pin-9", "label": "SAR ground_deformation",
                                                          "lat": 45.1234, "lng": 7.6543, "category": "sar"}}))
    d = _dati(T.SarTool().run({"azione": "anomalie", "id": ID, "segna": True, "nome": "frana A32"}, {}))
    assert [n for n, _ in c.chiamate] == ["sar_pin_click", "sar_pin_from_anomaly"]
    assert c.chiamate[1][1] == {"anomaly_id": ID, "label": "frana A32"}
    assert d["segnata"] is True and d["pin"]["id"] == "pin-9" and "taken off" in d["come_togliere"]
    assert d["anomalia"]["id"] == ID


@pytest.mark.parametrize("valore", ["true", "True", " si ", "sì", "yes", 1])
def test_segna_accetta_le_forme_dette_dal_modello(monkeypatch, valore):
    c = _con(monkeypatch, Finto({"sar_pin_click": _dettaglio(), "sar_pin_from_anomaly": {"id": "p"}}))
    _dati(T.SarTool().run({"azione": "anomalie", "id": ID, "segna": valore}, {}))
    assert [n for n, _ in c.chiamate] == ["sar_pin_click", "sar_pin_from_anomaly"]


@pytest.mark.parametrize("valore", [False, "false", "no", 0, None, "", "forse"])
def test_senza_segna_vero_niente_scrittura(monkeypatch, valore):
    c = _con(monkeypatch, Finto({"sar_pin_click": _dettaglio()}))
    _dati(T.SarTool().run({"azione": "anomalie", "id": ID, "segna": valore}, {}))
    assert [n for n, _ in c.chiamate] == ["sar_pin_click"]


def test_segna_senza_label_non_la_manda(monkeypatch):
    c = _con(monkeypatch, Finto({"sar_pin_click": _dettaglio(), "sar_pin_from_anomaly": {}}))
    _dati(T.SarTool().run({"azione": "anomalie", "id": ID, "segna": True}, {}))
    assert c.chiamate[1] == ("sar_pin_from_anomaly", {"anomaly_id": ID})


def test_segna_che_fallisce_dice_che_non_ha_scritto(monkeypatch):
    _con(monkeypatch, Finto({"sar_pin_click": _dettaglio()}, {"sar_pin_from_anomaly": RuntimeError("boom")}))
    r = T.SarTool().run({"azione": "anomalie", "id": ID, "segna": True}, {})
    assert r.get("exit_code") != 0 and "osint_sar segna" in json.dumps(r)


def test_la_serratura_del_client_non_diventa_un_buco(monkeypatch):
    _con(monkeypatch, Finto(errori={"sar_pin_click": ComandoNonConsentito("no")}))
    with pytest.raises(ComandoNonConsentito):  # risale a _Base.execute, che la trasforma in errore: non e' un guasto qualunque
        T.SarTool().run({"azione": "anomalie", "id": ID}, {})


def test_le_due_letture_e_la_scrittura_sono_in_tabella_con_le_classi_giuste():
    assert CLASSE["sar_pin_click"] == "L" and CLASSE["sar_pin_from_anomaly"] == "R"
    controlla_comando("sar_pin_click")
    controlla_comando("sar_pin_from_anomaly")  # R: parte da sola, si annulla con delete_pin
