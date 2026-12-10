"""'citta', paese' (REVISORE #1525, 10 dic): "Milan, Italy" andava a Roma, "Aleppo, Syria" a Damasco.

Il dizionario conosce il paese e non la citta': il pezzo prima della virgola, se
il dizionario non lo sa, va prima al geocoder. Nessuna rete: il geocoder e' finto
(e vietato dove non deve essere chiamato).
"""
import json

import pytest

from src.agent_tools import shadowbroker_tools as T
from src.shadowbroker import geo


class GeocoderFinto:
    def __init__(self, risposte=None, errore=None):
        self.risposte, self.errore, self.chiamate = risposte or {}, errore, []

    def __call__(self, testo):
        self.chiamate.append(testo)
        if self.errore is not None:
            raise self.errore
        return list(self.risposte.get(testo, []))


@pytest.fixture(autouse=True)
def _pulito(monkeypatch):
    geo._cache_geocoder.clear()

    def _vietato(testo):
        raise AssertionError(f"geocoder chiamato senza finto: {testo!r}")

    monkeypatch.setattr(geo, "_cerca_geocoder", _vietato)
    yield
    geo._cache_geocoder.clear()


def _geocoder(monkeypatch, risposte=None, errore=None):
    g = GeocoderFinto(risposte, errore)
    monkeypatch.setattr(geo, "_cerca_geocoder", g)
    return g


def _r(label, lat, lng, rango=16):
    return {"label": label, "lat": lat, "lng": lng, "place_rank": rango}


# (scritto, risposta di Nominatim, coordinate attese): le 8 frasi di REVISORE.
CASI = [
    ("Milan, Italy", _r("Milan, Lombardy, Italy", 45.46, 9.19), (45.46, 9.19)),
    ("Milano, Italia", _r("Milano, Lombardia, Italia", 45.46, 9.19), (45.46, 9.19)),
    ("Catania, Italy", _r("Catania, Sicily, Italy", 37.5, 15.09), (37.5, 15.09)),
    ("Brescia, Italy", _r("Brescia, Lombardy, Italy", 45.54, 10.22), (45.54, 10.22)),
    ("Pavia, Italy", _r("Pavia, Lombardy, Italy", 45.19, 9.16), (45.19, 9.16)),
    ("Mashhad, Iran", _r("Mashhad, Razavi Khorasan, Iran", 36.3, 59.6), (36.3, 59.6)),
    ("Aleppo, Syria", _r("Aleppo, Syria", 36.2, 37.16), (36.2, 37.16)),
    ("Haifa, Israel", _r("Haifa, Haifa District, Israel", 32.79, 34.99), (32.79, 34.99)),
]


@pytest.mark.parametrize("scritto,risposta,atteso", CASI)
def test_la_citta_vince_sul_paese(monkeypatch, scritto, risposta, atteso):
    g = _geocoder(monkeypatch, {scritto: [risposta]})
    p = geo.trova_posto(scritto)
    assert p.fonte == "geocoder" and p.coordinate == atteso, p
    assert g.chiamate == [scritto]


def test_citta_non_trovata_ripiega_sul_paese_e_lo_dice(monkeypatch):
    g = _geocoder(monkeypatch, {})
    p = geo.trova_posto("Milan, Italy")
    assert p.fonte == "dizionario" and p.nome == "italy" and p.coordinate == geo.POSTI["italy"]
    assert "'Milan' was not found" in p.ambiguo and "not the town" in p.ambiguo
    assert g.chiamate == ["Milan, Italy"]


def test_geocoder_giu_ripiega_sul_paese_e_lo_dice(monkeypatch):
    _geocoder(monkeypatch, errore=OSError("giu"))
    p = geo.trova_posto("Aleppo, Syria")
    assert p.nome == "syria" and "'Aleppo' was not found" in p.ambiguo


def test_senza_rete_resta_il_dizionario_senza_chiamate():
    # rete=False non chiama il geocoder (quello finto dell'attrezzo esplode se chiamato)
    p = geo.trova_posto("Milan, Italy", rete=False)
    assert p.nome == "italy" and p.ambiguo is None
    assert geo.risolvi_posto("Milan, Italy") == geo.POSTI["italy"]


@pytest.mark.parametrize("scritto", [
    "Odessa, Ukraine", "Kyiv, Ukraine", "Black Sea, near Odessa", "Mar Nero", "Odessa",
    "43.4, 34.3", "(43.4,34.3)", "Italy", "Iran", "navi in Siria",
])
def test_quello_che_il_dizionario_sapeva_resta_senza_geocoder(scritto):
    p = geo.trova_posto(scritto)
    assert p is not None and p.fonte != "geocoder" and p.ambiguo is None, (scritto, p)


@pytest.mark.parametrize("scritto,risposta", [
    ("Milan", _r("Milan, Lombardy, Italy", 45.46, 9.19)),
    ("Lyon, France", _r("Lyon, Auvergne-Rhone-Alpes, France", 45.76, 4.83)),
    ("Seville, Spain", _r("Seville, Andalusia, Spain", 37.39, -6.0)),
    ("Hamburg, Germany", _r("Hamburg, Germany", 53.55, 10.0)),
    ("Atlanta, Georgia", _r("Atlanta, Fulton County, Georgia, United States", 33.75, -84.39)),
])
def test_quello_che_andava_al_geocoder_ci_va_ancora(monkeypatch, scritto, risposta):
    g = _geocoder(monkeypatch, {scritto: [risposta]})
    p = geo.trova_posto(scritto)
    assert p.fonte == "geocoder" and p.coordinate == (risposta["lat"], risposta["lng"])
    assert g.chiamate == [scritto]


class ClienteFinto:
    def __init__(self):
        self.chiamate = []

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args or {}))
        return {"ok": True}


class StoreFinto:
    def riepilogo(self):
        return {}

    def dettaglio(self, ident):
        return None


def test_centra_milan_italy_va_a_milano_non_a_roma(monkeypatch):
    _geocoder(monkeypatch, {"Milan, Italy": [_r("Milan, Lombardy, Italy", 45.46, 9.19)]})
    c = ClienteFinto()
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    monkeypatch.setattr("src.shadowbroker.store.get_store", lambda: StoreFinto())
    monkeypatch.setattr(geo, "nome_del_posto", lambda lat, lng: "Milano, Lombardia, IT")
    r = T.MappaTool().run({"azione": "centra", "luogo": "Milan, Italy"}, {})
    assert r.get("exit_code") == 0, r
    assert (c.chiamate[0][1]["lat"], c.chiamate[0][1]["lng"]) == (45.46, 9.19)
    assert json.loads(r["output"])["luogo_verificato"] == "Milan, Lombardy, Italy"
