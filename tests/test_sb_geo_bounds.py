"""geo.entro con il riquadro `bounds` (LOTTO 1, SB T37): un'allerta di zona (MeteoAlarm Italia: una regione) vale per ogni posto
dentro la regione, non solo vicino al suo centro. Senza riquadro, o con il riquadro rovinato, vale il punto come prima."""
import pytest

from src.shadowbroker import briefing as B
from src.shadowbroker import geo

PIACENZA = (45.05, 9.69)
TORINO = (45.07, 7.69)


def _emilia(**altro):
    # Piacenza sta dentro il riquadro della regione ma a un centinaio di km dal suo centro
    e ={"_id": "meteo:er", "event": "Wind", "headline": "Vento forte Emilia-Romagna", "severity": "Moderate",
         "lat": 44.6, "lng": 11.0,
         "bounds": {"south": 43.7, "west": 9.2, "north": 45.1, "east": 12.8}}
    e.update(altro)
    return e


def test_piacenza_dentro_la_regione_a_zero_km():
    # il centro dell'allerta e' a ~110 km: col solo punto Piacenza a 30 km non la vedrebbe
    assert geo.distanza_km(*PIACENZA, 44.6, 11.0) > 100
    r = geo.entro([_emilia()], *PIACENZA, 30)
    assert [x["_km"] for x in r] == [0]


def test_senza_riquadro_vale_il_punto_come_prima():
    senza = {k: v for k, v in _emilia().items() if k != "bounds"}
    assert geo.entro([senza], *PIACENZA, 30) == []
    r = geo.entro([senza], *PIACENZA, 200)
    assert r[0]["_km"] == round(geo.distanza_km(*PIACENZA, 44.6, 11.0))


def test_fuori_dal_riquadro_si_misura_dal_bordo():
    # riquadro a ovest di Torino (lng 6.6-7.0): il bordo piu' vicino sta a ~54 km, il centro a ~100
    ovest = {"lat": 45.0, "lng": 6.0, "bounds": {"south": 44.5, "west": 6.6, "north": 45.5, "east": 7.0}}
    attesa = geo.distanza_km(*TORINO, TORINO[0], 7.0)
    assert 50 < attesa < 58
    assert geo.entro([ovest], *TORINO, 30) == []
    r = geo.entro([ovest], *TORINO, 60)
    assert r and r[0]["_km"] == round(attesa)


@pytest.mark.parametrize("rotto", [
    {"south": "x", "west": 9.2, "north": 45.1, "east": 12.8},            # non e' un numero
    {"south": 43.7, "west": 9.2, "north": 45.1},                          # manca un lato
    {"south": 46.0, "west": 9.2, "north": 45.1, "east": 12.8},           # sud oltre il nord
    {"south": 43.7, "west": 13.0, "north": 45.1, "east": 12.8},          # ovest oltre l'est
    {"south": float("nan"), "west": 9.2, "north": 45.1, "east": 12.8},
    {"south": None, "west": None, "north": None, "east": None},
    [43.7, 9.2, 45.1, 12.8], "boh", 7, {}])
def test_riquadro_rovinato_vale_il_punto(rotto):
    e = _emilia(bounds=rotto)
    assert geo.entro([e], *PIACENZA, 30) == []
    r = geo.entro([e], *PIACENZA, 200)
    assert r[0]["_km"] == round(geo.distanza_km(*PIACENZA, 44.6, 11.0))


def test_senza_coordinate_resta_escluso_anche_col_riquadro():
    e = {k: v for k, v in _emilia().items() if k not in ("lat", "lng")}
    assert geo.entro([e], *PIACENZA, 30) == []


def test_non_tocca_l_elemento_ricevuto():
    e = _emilia()
    copia = {**e, "bounds": dict(e["bounds"])}
    geo.entro([e], *PIACENZA, 30)
    assert e == copia


@pytest.fixture(autouse=True)
def _senza_rete(monkeypatch):
    # La nota della Protezione Civile legge il timbro di freschezza di SB (HTTP): qui niente rete.
    monkeypatch.setattr(B, "_freschezza_sorgenti", lambda: None)


class _Store:
    def __init__(self, layer):
        self.layer = layer

    def carica_molti(self, nomi, forza=False):
        return {n: list(self.layer.get(n, [])) for n in nomi}

    def carica(self, layer, forza=False, limite=None):
        return list(self.layer.get(layer, []))

    def riepilogo(self):
        return {}


def test_allerte_vicino_a_piacenza_a_30_km_trova_la_regione(monkeypatch):
    monkeypatch.setattr(B, "get_store", lambda: _Store({"weather_alerts": [_emilia()]}))
    r = B.allerte(luogo="45.05, 9.69", raggio_km=30)
    assert r["trovate"] == 1 and r["allerte"][0]["km"] == 0
    assert r["allerte"][0]["fonte"] == "meteo" and "Emilia" in r["allerte"][0]["testo"]


def test_allerte_senza_riquadro_a_30_km_non_la_trova(monkeypatch):
    e = {k: v for k, v in _emilia().items() if k != "bounds"}
    monkeypatch.setattr(B, "get_store", lambda: _Store({"weather_alerts": [e]}))
    assert B.allerte(luogo="45.05, 9.69", raggio_km=30)["trovate"] == 0


def test_allerte_riporta_l_origine_del_dato(monkeypatch):
    # T37: il backend segna da dove viene l'allerta (MeteoAlarm, INGV...), cosi' il modello lo dice
    quake = {"_id": "q1", "mag": 3.1, "place": "Parma", "lat": 44.8, "lng": 10.3, "source": "ingv"}
    monkeypatch.setattr(B, "get_store", lambda: _Store(
        {"weather_alerts": [_emilia(source="meteoalarm")], "earthquakes": [quake]}))
    voci = {v["fonte"]: v for v in B.allerte(luogo="45.05, 9.69", raggio_km=80)["allerte"]}
    assert voci["meteo"]["origine"] == "meteoalarm" and voci["sismico"]["origine"] == "ingv"


def test_sagome_tengono_source_per_allerte_e_terremoti():
    from src.shadowbroker.sagome import SAGOME
    assert "source" in SAGOME["weather_alerts"].tieni and "source" in SAGOME["earthquakes"].tieni


# ── T48: dove si mette il segno di un'allerta di zona ───────────────────────────────────────────────────────────────
def test_punto_piu_vicino_dentro_il_riquadro_e_il_posto_stesso():
    assert geo.punto_piu_vicino(_emilia(), *PIACENZA) == PIACENZA  # dentro: il segno sta dove sei, non al centro (44.6, 11.0)


def test_punto_piu_vicino_fuori_e_il_bordo():
    assert geo.punto_piu_vicino(_emilia(), 46.0, 10.0) == (45.1, 10.0)  # a nord: il bordo nord
    assert geo.punto_piu_vicino(_emilia(), 40.0, 15.0) == (43.7, 12.8)  # fuori da due lati: l'angolo


@pytest.mark.parametrize("b", [None, "x", {}, {"south": 1, "west": 2, "north": "n", "east": 4}, {"south": 5, "west": 2, "north": 4, "east": 9}])
def test_punto_piu_vicino_senza_riquadro_valido_e_none(b):
    assert geo.punto_piu_vicino({"lat": 1, "lng": 2, "bounds": b}, 0, 0) is None
