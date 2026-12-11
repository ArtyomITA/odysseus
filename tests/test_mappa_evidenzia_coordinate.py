"""10 dic, caso Milano (VETRINA): `osint_mappa evidenzia` con soli lat/lng usciva exit_code=1 e costava un giro intero.
Ora la posizione passa dal ramo centra; con un id resta evidenzia; con una sola coordinata l'errore dice cosa fare."""
import json
import types

import pytest

from src.agent_tools import shadowbroker_tools as T


class Mappa:
    def __init__(self):
        self.log = []

    def comando(self, cmd, args=None, timeout=None):
        self.log.append((cmd, args))
        return {"queued": True}


class Store:
    def dettaglio(self, i):
        return {"_id": i, "lat": 46.5, "lng": 30.7, "title": "Strike near Odesa"} if i == "gdelt:1" else None


@pytest.fixture
def mappa(monkeypatch):
    m = Mappa()
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: m)
    monkeypatch.setattr("src.shadowbroker.store.get_store", lambda: Store())
    monkeypatch.setattr("src.shadowbroker.geo.nome_del_posto", lambda lat, lng: "Milano, Lombardia, Italia")
    T._SEGNI_CODICE.update(punti=[], t=0.0, ttl=0)
    T._SCELTA_CODICE.update(ids=frozenset(), t=0.0)
    return m


def test_evidenzia_con_solo_lat_lng_centra_la_mappa(mappa):
    r = T.MappaTool().run({"azione": "evidenzia", "lat": 45.4641943, "lng": 9.1896346}, {})
    assert r.get("exit_code") == 0, r
    d = json.loads(r["output"])
    assert d["azione"] == "centra" and d["lat"] == 45.4641943 and d["lng"] == 9.1896346
    assert mappa.log[0][0] == "map_focus" and mappa.log[0][1]["lat"] == 45.4641943


def test_con_un_id_resta_evidenzia(mappa):
    r = T.MappaTool().run({"azione": "evidenzia", "ids": ["gdelt:1"], "lat": 45.4, "lng": 9.1}, {})
    assert r.get("exit_code") == 0 and json.loads(r["output"])["azione"] == "evidenzia"
    assert mappa.log[0][0] == "highlight"


def test_con_una_sola_coordinata_l_errore_dice_centra(mappa):
    r = T.MappaTool().run({"azione": "evidenzia", "lat": 45.4}, {})
    assert r.get("exit_code") == 1 and "azione='centra' with lat and lng" in r["error"]
    assert mappa.log == []


def test_evidenzia_con_solo_il_nome_del_posto_centra(mappa, monkeypatch):
    # 11 dic, vivo7: "mostrami la 3" = la 3a voce del testo (Sigonella); evidenzia con il solo luogo usciva exit_code=1 e costava un giro.
    p = types.SimpleNamespace(coordinate=(37.4, 14.9), fonte="geocoder", etichetta="Sigonella, Sicilia, Italia", raggio_km=None, ambiguo=None)
    monkeypatch.setattr("src.shadowbroker.geo.trova_posto", lambda t: p)
    r = T.MappaTool().run({"azione": "evidenzia", "luogo": "Sigonella NAS"}, {})
    assert r.get("exit_code") == 0, r
    d = json.loads(r["output"])
    assert d["azione"] == "centra" and (d["lat"], d["lng"]) == (37.4, 14.9)
    assert mappa.log[0][0] == "map_focus"


def test_con_un_id_e_un_luogo_resta_evidenzia(mappa):
    r = T.MappaTool().run({"azione": "evidenzia", "ids": ["gdelt:1"], "luogo": "Odesa"}, {})
    assert r.get("exit_code") == 0 and json.loads(r["output"])["azione"] == "evidenzia"
    assert mappa.log[0][0] == "highlight"
