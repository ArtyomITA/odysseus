"""osint_intorno (D1 MACRO, T38): un giro di batch, UNA lista numerata con fonte e ora, mai 'e' sicuro'.
Solo client e magazzino finti (niente rete)."""
import json

import pytest

from src.agent_tools import shadowbroker_tools as T

KHERSON = (46.64, 32.61)


def _e(layer, n, lat=46.65, lng=32.62, **k):
    return {"_id": f"{layer}:{n}", "lat": lat, "lng": lng, **k}


LIVELLI = {
    "weather_alerts": [_e("weather_alerts", 1, event="Wind", severity="Severe", onset="2026-12-08T10:00:00+00:00")],
    "ukraine_alerts": [_e("ukraine_alerts", 1, region="Khersonska", active=True),
                       _e("ukraine_alerts", 2, region="Odeska", active=False)],
    "earthquakes": [_e("earthquakes", i, mag=2.0 + i, place=f"scossa {i}", time=1765190000000) for i in range(5)]
                   + [_e("earthquakes", 9, lat=10.0, lng=10.0, mag=7.0, place="lontano")],
    "liveuamap": [_e("liveuamap", 1, title="Shelling in Kherson", source="liveuamap", timestamp=1765190000)],
    "crowdthreat": [],
    "gps_jamming": [_e("gps_jamming", 1, lat=0.5, lng=0.5)],
    "firms_fires": [_e("firms_fires", 1, frp=10), _e("firms_fires", 2, frp=120, acq_date="2026-12-08", acq_time=930)],
    "internet_outages": [_e("internet_outages", 1, lat=-30, lng=-30)],
}
BRIEF = {"topic_news": {"results": [
    {"title": "Kherson under fire", "source": "Reuters", "pub_date": "2026-12-08", "lat": 46.6, "lng": 32.6},
    {"title": "Kherson", "kind": "place"},
    {"title": "Aid convoy", "source": "AP"}]}}  # senza data: "ora sconosciuta"
VICINI = {"kinds": {"cameras": {"n": 49, "of": 46527, "near": [{"id": "C1", "name": "Ponte Antonivskyi", "distance_km": 3.1}]},
                    "bases": {"n": 0, "of": 646}},
          "no_data": ["blackout"]}
GT = {"alerts": [{"lat": 46.0, "lng": 33.0, "risk": 0.71, "conflict": 0.8}, {"lat": 0.0, "lng": 1.0, "risk": 0.9}]}


class StoreFinto:
    def __init__(self, livelli, extra):
        self.livelli, self.extra, self.giri, self.registrati = livelli, extra, [], {}

    def istantanea(self, nomi, extra=None, con_riepilogo=True, forza=False):
        self.giri.append((list(nomi), extra, con_riepilogo))
        return {"conteggi": {}, "layer": {n: self.livelli.get(n, []) for n in nomi}, "extra": list(self.extra)}

    def registra(self, layer, righe):
        self.registrati[layer] = righe
        return [f"{layer}:r{i}" for i in range(len(righe))]


class ClienteFinto:
    def __init__(self, vista=None):
        self.vista, self.chiamate = vista, []

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append(cmd)
        if isinstance(self.vista, Exception):
            raise self.vista
        return self.vista


@pytest.fixture
def intorno(monkeypatch):
    def _fai(livelli=LIVELLI, extra=((BRIEF, None), (VICINI, None), (GT, None)), vista=None):
        s, c = StoreFinto(livelli, extra), ClienteFinto(vista)
        monkeypatch.setattr("src.shadowbroker.store.get_store", lambda: s)
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
        return s, c
    return _fai


def _esegui(**a):
    return T.IntornoTool().run(a, {})


def _dati(esito):
    assert esito.get("exit_code") == 0, esito
    return json.loads(esito["output"])


def test_un_giro_e_lista_ordinata(intorno):
    s, _c = intorno()
    d = _dati(_esegui(luogo="46.64,32.61"))
    assert len(s.giri) == 1 and s.giri[0][2] is False  # un solo giro di batch, senza riepilogo
    cmd = [x["cmd"] for x in s.giri[0][1]]
    assert cmd == ["brief_area", "near_summary", "gt_top_alerts"]
    assert s.giri[0][1][0]["args"]["radius_km"] == 50 and "query" not in s.giri[0][1][0]["args"]
    el = d["elenco"]
    assert [v["n"] for v in el] == list(range(1, len(el) + 1)) and len(el) <= 10
    cosa = [v["cosa"] for v in el]
    # allerte prima, poi terremoti (i 3 piu' forti, non quello lontano), conflitto, incendio grande, notizie, rischio
    assert cosa[0].startswith("allerta meteo: Wind (Severe)") and cosa[1] == "allarme aereo: Khersonska"
    assert cosa[2:5] == ["terremoto M6.0: scossa 4", "terremoto M5.0: scossa 3", "terremoto M4.0: scossa 2"]
    assert cosa[5] == "conflitto: Shelling in Kherson" and cosa[6] == "incendio, potenza 120 MW"
    assert cosa[7] == "notizia: Kherson under fire"
    assert "lontano" not in json.dumps(d)
    assert "Odeska" not in json.dumps(d)  # allarme finito
    # fonte e ora su ogni voce del livello; ora leggibile anche da epoch e da FIRMS
    assert el[0]["quando"].startswith("2026-12-08T10") and el[2]["quando"] == "2025-12-08 10:33 UTC"
    assert el[6]["quando"] == "2026-12-08 09:30 UTC" and el[5]["fonte"] == "liveuamap"
    assert el[0]["id"] == "weather_alerts:1" and el[7]["id"].startswith("intorno:")  # evidenzia li ritrova
    assert len(json.dumps(el, ensure_ascii=False)) <= 1500
    assert "segnalazioni" in d["mancano"] and "blackout elettrico" in d["mancano"]
    assert "basi militari" in d["niente_entro"] and "disturbi GPS" in d["niente_entro"]
    assert "never say a place is safe" in d["leggi_cosi"] and "evidenzia" in d["leggi_cosi"]
    assert d["elenco"][7]["quando"] == "2026-12-08"
    assert all(v["quando"] for v in el)  # mai vuota: "ora sconosciuta" se il livello non la porta
    assert "da_vista" not in d


def test_rischio_e_telecamere_quando_c_e_posto(intorno):
    s, _c = intorno(livelli={})
    d = _dati(_esegui(luogo="46.64,32.61", raggio_km=20))
    cosa = [v["cosa"] for v in d["elenco"]]
    assert cosa[0] == "notizia: Kherson under fire" and cosa[1] == "notizia: Aid convoy"
    assert cosa[2].startswith("rischio (modello, regione a ") and "0.71 su 1" in cosa[2]
    assert cosa[3] == "telecamere: 49 entro 20 km, la piu' vicina \"Ponte Antonivskyi\" a 3.1 km"
    assert d["elenco"][1]["quando"] == "ora sconosciuta"
    assert "id" not in d["elenco"][1] and "id" not in d["elenco"][3]  # senza posizione / conteggio: niente id
    assert len(s.registrati["intorno"]) == 3
    assert set(d["mancano"]) >= {"allerte meteo", "terremoti", "incendi"}


def test_raggio_predefinito_e_tetto(intorno, monkeypatch):
    s, _c = intorno()
    monkeypatch.setattr(T, "_punto_da", lambda a: KHERSON)
    _dati(_esegui(luogo="Kherson", raggio_km=1000))
    brief = s.giri[0][1][0]["args"]
    assert brief["radius_km"] == 300 and brief["query"] == "Kherson"


def test_fonti_cadute_dette_non_taciute(intorno):
    errori = ((None, "ShadowBroker 'brief_area': boom"), (None, "x"), (None, "GT off"))
    intorno(livelli={}, extra=errori)
    d = _dati(_esegui(luogo="46.64,32.61"))
    assert d["elenco"] == []
    assert {"notizie", "rischio (modello)", "telecamere", "basi militari", "allerte meteo"} <= set(d["mancano"])
    assert "NON controllabile ora" in d["da_dire"] and "basi militari" in d["da_dire"].partition("NON controllabile")[2]


def test_da_dire_separa_controllato_e_non_controllabile(intorno):
    """D1 q3 (VERIFICA #1187): il 2B metteva le fonti di 'mancano' nella frase 'niente ...'. Le due frasi arrivano pronte."""
    intorno()
    d = _dati(_esegui(luogo="46.64,32.61"))
    controllato, _, non = d["da_dire"].partition("NON controllabile")
    assert controllato.startswith("Controllato, niente entro 50 km:") and "basi militari" in controllato
    assert "blackout elettrico" in non and "blackout elettrico" not in controllato  # una fonte senza dati non e' un "niente"
    assert d["mancano"] and d["niente_entro"]  # le chiavi di prima restano
    assert "da_dire" in d["leggi_cosi"] and "never write 'niente <source>'" in d["leggi_cosi"]


@pytest.mark.parametrize("vista", [RuntimeError("ShadowBroker 'get_view_state': no dashboard connected"),
                                   {"view": {"center": {"lat": 41.9, "lng": 12.5}}, "stale": True},
                                   {"view": {}}])
def test_qui_senza_mappa_chiede_la_citta(intorno, vista):
    s, _c = intorno(vista=vista)
    e = _esegui(luogo="vicino a me")
    assert e["exit_code"] == 1 and "in che citta' sei?" in e["error"] and "default map center" in e["error"]
    assert s.giri == []  # niente giro senza un posto


def test_qui_con_mappa_aperta(intorno):
    s, _c = intorno(vista={"view": {"center": {"lat": 46.64, "lng": 32.61}, "bounds": [32, 46, 33, 47]}, "age_s": 3})
    d = _dati(_esegui())
    assert d["centro"] == "46.640,32.610" and "not a GPS position" in d["da_vista"]


@pytest.mark.parametrize("testo", ["che succede qui", "c'e' pericolo vicino a me?", "what is around my location",
                                   "e' sicuro andare a Kherson?"])  # senza luogo: mai la frase al geocoder
def test_frase_col_qui_va_alla_vista_non_al_geocoder(intorno, monkeypatch, testo):
    monkeypatch.setattr(T, "_punto_da", lambda a: pytest.fail("geocoder chiamato"))
    _s, c = intorno(vista={"view": {"center": {"lat": 46.64, "lng": 32.61}}})
    d = _dati(T.IntornoTool().run({"_testo": testo}, {}))
    assert [x for x in c.chiamate if x != "highlight"] == ["get_view_state"] and "da_vista" in d  # highlight: i punti (#1273)


def test_nome_vero_non_e_qui(intorno, monkeypatch):
    s, c = intorno()
    monkeypatch.setattr(T, "_punto_da", lambda a: KHERSON)
    _dati(_esegui(luogo="Mezzaselva"))  # "me" solo come parola intera
    assert [x for x in c.chiamate if x not in ("highlight", "map_focus")] == [] and len(s.giri) == 1  # map_focus: T48, il posto e' nominato


def test_tetto_dieci_voci(intorno):
    pieni = {k: [_e(k, i, event="x", region="r", mag=3, title="t", category="c", frp=100, region_name="z",
                    severity="high") for i in range(5)] for k in T._INTORNO_LIVELLI}
    intorno(livelli=pieni)
    d = _dati(_esegui(luogo="46.64,32.61"))
    assert len(d["elenco"]) == 10 and d["altri"] > 0 and d["per_gli_altri"]["da"] == 10
    assert "altre" in d["leggi_cosi"] and "per_gli_altri" in d["leggi_cosi"] and "quiet" in d["leggi_cosi"]


def test_gli_altri_arrivano_nello_stesso_ordine(intorno):
    """D3 (LEAD #1027): il tetto taglia la vista, non il dato; pagina dopo pagina si vedono tutte, numeri che proseguono."""
    intorno()
    viste, da = [], 0
    while True:
        d = _dati(_esegui(luogo="46.64,32.61", da=da))
        viste += d["elenco"]
        if "per_gli_altri" not in d:
            break
        assert d["per_gli_altri"]["luogo"] == "46.64,32.61" and d["per_gli_altri"]["raggio_km"] == 50
        da = d["per_gli_altri"]["da"]
    assert [v["n"] for v in viste] == list(range(1, len(viste) + 1))
    cosa = [v["cosa"] for v in viste]
    assert {"terremoto M3.0: scossa 1", "terremoto M2.0: scossa 0", "notizia: Aid convoy"} <= set(cosa)
    assert cosa.index("terremoto M3.0: scossa 1") > 9  # i primi dieci restano quelli di prima
    assert "altri" not in d and "quiet" not in d["leggi_cosi"]
    oltre = _dati(_esegui(luogo="46.64,32.61", da=len(viste) + 5))
    assert oltre["elenco"] == [] and oltre["fine_elenco"] is True and "NOT that there is nothing" in oltre["leggi_cosi"]


def test_schema_fuori_dalla_lista_standard_e_sola_lettura():
    from src.shadowbroker import schemi
    from src.tool_capabilities import ToolEffect, capabilities_for_action
    from src.tool_schemas import FUNCTION_TOOL_SCHEMAS
    from src.tool_security import PLAN_MODE_READONLY_TOOLS
    nomi = [(s.get("function") or {}).get("name") for s in FUNCTION_TOOL_SCHEMAS]
    assert "osint_intorno" not in nomi and "osint_zona" in nomi  # a flag spenti lo schema non cambia
    assert any(s["function"]["name"] == "osint_intorno" for s in schemi.OSINT_TOOL_SCHEMAS)
    eff = capabilities_for_action("osint_intorno", "{}").effects
    assert not (eff & {ToolEffect.UI_SIDE_EFFECT, ToolEffect.EXTERNAL_SIDE_EFFECT, ToolEffect.DESTRUCTIVE})
    assert "osint_intorno" in PLAN_MODE_READONLY_TOOLS
    assert "osint_intorno" in T.SHADOWBROKER_TOOL_HANDLERS
