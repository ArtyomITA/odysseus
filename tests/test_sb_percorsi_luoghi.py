"""Percorsi dei dati dopo il caso Mar Nero (sessione 27241775, 27 set 2026).

Nessuna rete, nessun ShadowBroker: store, client e geocoder sono finti.
Quello che si difende:

  * una sola risoluzione dei luoghi (`geo.trova_posto`): dizionario, parola
    intera con le chiavi piu' lunghe prima, aggettivi etnici, poi il geocoder
    di ShadowBroker con cache; i falsi positivi del confronto per pezzo di
    testo (Romania -> Roma, Somalia -> Mali, ...) non tornano;
  * `osint_mappa centra` recupera da solo col geocoder, e se fallisce dice al
    modello come uscirne;
  * il soggetto di `osint_notizie` si confronta a parola intera, tutte le
    parole ("mar" non e' DENMARK, "eni" non e' Armenia);
  * `evidenzia` restituisce le etichette di cio' che ha acceso;
  * militare e zona dichiarano l'ora dei dati quando il layer e' fermo, e le
    navi militari sono solo navi militari.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from src.agent_tools import shadowbroker_tools as T
from src.shadowbroker import briefing as B
from src.shadowbroker import geo


# ── attrezzi ─────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _pulito(monkeypatch):
    """Cache svuotate, e nessun test puo' uscire in rete per sbaglio."""
    geo._cache_geocoder.clear()
    B._freschezza.update({"quando": 0.0, "dati": None})

    def _vietato(testo):
        raise AssertionError(f"geocoder chiamato senza finto: {testo!r}")

    monkeypatch.setattr(geo, "_cerca_geocoder", _vietato)
    monkeypatch.setattr(B, "_freschezza_sorgenti", lambda: None)
    yield
    geo._cache_geocoder.clear()


class GeocoderFinto:
    def __init__(self, risposte=None, errore=None):
        self.risposte = risposte or {}
        self.errore = errore
        self.chiamate = []

    def __call__(self, testo):
        self.chiamate.append(testo)
        if self.errore is not None:
            raise self.errore
        return list(self.risposte.get(testo, []))


def _geocoder(monkeypatch, risposte=None, errore=None) -> GeocoderFinto:
    g = GeocoderFinto(risposte, errore)
    monkeypatch.setattr(geo, "_cerca_geocoder", g)
    return g


class StoreFinto:
    def __init__(self, layer=None, elementi=None):
        self.layer = layer or {}
        self.elementi = elementi or {}
        self.caricati = []

    def carica_molti(self, nomi, forza=False):
        self.caricati.append(list(nomi))
        return {n: list(self.layer.get(n, [])) for n in nomi}

    def carica(self, layer, forza=False, limite=None):
        return list(self.layer.get(layer, []))

    def riepilogo(self):
        return {}

    def dettaglio(self, ident):
        return self.elementi.get(ident)


class ClienteFinto:
    def __init__(self):
        self.chiamate = []

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args or {}))
        return {"ok": True}


def _dati(esito):
    assert esito.get("exit_code") == 0, esito
    return json.loads(esito["output"])


# ── 1. risoluzione dei luoghi ────────────────────────────────────────────

# (scritto, coordinate SBAGLIATE di prima): il confronto per pezzo di testo.
_FALSI_POSITIVI = [
    ("Romania", geo.POSTI["roma"]),
    ("Emilia-Romagna", geo.POSTI["roma"]),
    ("Somalia", geo.POSTI["mali"]),
    ("Nigeria", geo.POSTI["niger"]),
    ("Tirana", geo.POSTI["teheran"]),
    ("South China Sea", geo.POSTI["cina"]),
    ("Oceano Indiano", geo.POSTI["india"]),
    ("base piu' vicina", geo.POSTI["cina"]),
    ("base più vicina", geo.POSTI["cina"]),
    ("notizie dalla Romania", geo.POSTI["roma"]),
    ("navi al largo della Somalia", geo.POSTI["mali"]),
    ("navi nel South China Sea", geo.POSTI["cina"]),
]


@pytest.mark.parametrize("scritto,sbagliato", _FALSI_POSITIVI)
def test_falsi_positivi_spariti(scritto, sbagliato):
    p = geo.posto_locale(scritto)
    assert p is None or p.coordinate != sbagliato, (scritto, p)


@pytest.mark.parametrize("scritto,chiave", [
    ("Romania", "romania"), ("Somalia", "somalia"), ("Nigeria", "nigeria"),
    ("South China Sea", "south china sea"), ("Oceano Indiano", "oceano indiano"),
    ("stretto di Taiwan", "stretto di taiwan"), ("navi nel Mar Cinese Meridionale",
                                                 "mar cinese meridionale"),
    ("notizie sull'Ucraina", "ucraina"), ("base russa in Siria", "siria"),
    ("Iran's navy", "iran"), ("Bab-el-Mandeb", "bab el mandeb"),
    ("Mar d’Azov", "mar d'azov"),
])
def test_parola_intera_chiave_piu_lunga(scritto, chiave):
    p = geo.posto_locale(scritto)
    assert p is not None and p.nome == chiave, (scritto, p)


@pytest.mark.parametrize("scritto,chiave", [
    ("aerei iraniani", "iran"), ("droni ucraini", "ucraina"), ("Turkish navy", "turchia"),
])
def test_aggettivi_etnici_portano_al_paese(scritto, chiave):
    p = geo.posto_locale(scritto)
    assert p is not None and p.nome == chiave and p.fonte == "aggettivo", (scritto, p)


# Revisione del pacchetto C: falsi positivi nuovi del dizionario. Prima davano
# None (geocoder o errore che dice come recuperare): tornano a farlo.
@pytest.mark.parametrize("scritto", [
    "Mar Cinese", "mare cinese", "navi cinesi", "caccia cinesi", "confine russo-ucraino",
    "russa", "navi russe", "costa libica", "Atlanta, Georgia", "Stato della Georgia USA",
    "roast turkey",
])
def test_aggettivi_e_chiavi_ambigue_non_inventano_il_posto(scritto):
    assert geo.posto_locale(scritto) is None, (scritto, geo.posto_locale(scritto))


def test_chiavi_ambigue_da_sole_valgono_il_paese():
    assert geo.posto_locale("Georgia").nome == "georgia"
    assert geo.posto_locale("Turkey").nome == "turkey"


def test_unione_europea_resta_europa():
    for scritto in ("Unione Europea", "sanzioni dell'Unione Europea", "European Union"):
        assert geo.posto_locale(scritto).coordinate == geo.POSTI["europa"], scritto


@pytest.mark.parametrize("nome", [
    "Mar Nero", "Mare Nero", "Black Sea", "Mediterraneo", "Mar Cinese Meridionale",
    "Baltico", "Bosforo", "Kerch", "Azov", "Mar d'Azov", "Istanbul", "Turchia",
    "Sebastopoli", "Sevastopol", "Novorossiysk", "Kaliningrad", "Bulgaria", "Georgia",
    "Mar Caspio", "Mar Egeo", "Mare del Nord", "Barents", "Golfo di Aden", "Suez",
])
def test_posti_che_mancavano(nome):
    assert geo.posto_locale(nome) is not None, nome


def test_mar_nero_centro_e_raggio_della_verifica():
    p = geo.posto_locale("Mar Nero")
    assert p.coordinate == (43.4, 34.3) and p.raggio_km == 650
    # Col raggio predefinito le coste restano dentro, Batumi compresa (632 km).
    for citta in ("sebastopoli", "odessa", "bosforo", "varna", "sochi", "batumi"):
        lat, lng = geo.POSTI[citta]
        assert geo.distanza_km(43.4, 34.3, lat, lng) <= 650, citta


@pytest.mark.parametrize("chiave", sorted(geo.POSTI))
def test_ogni_chiave_si_trova_dentro_una_frase(chiave):
    """Nessuna chiave e' oscurata da un'altra piu' corta dentro una frase."""
    assert geo.posto_locale(chiave).nome == chiave
    dentro = geo.posto_locale(f"cosa succede a {chiave} adesso")
    if chiave in geo._SOLO_ESATTE:
        assert dentro is None          # ambigua: dentro una frase decide il geocoder
    else:
        assert dentro.nome == chiave


def test_coordinate_testuali():
    assert geo.posto_locale("43.4, 34.3").coordinate == (43.4, 34.3)
    assert geo.posto_locale("(43.4,34.3)").fonte == "coordinate"
    assert geo.posto_locale("200, 34") is None


def test_risolvi_posto_resta_locale():
    # Il geocoder finto dell'attrezzo esplode se chiamato.
    assert geo.risolvi_posto("Tirana") is None
    assert geo.risolvi_posto("Mar Nero") == (43.4, 34.3)


def test_madrid_e_quella_di_spagna_senza_chiedere_alla_rete():
    # Prima "Madrid" andava al geocoder, che scelse quella della Colombia (Q10 di VERIFICA, 8 dic).
    assert geo.risolvi_posto("Madrid") == (40.42, -3.7)
    assert geo.posto_locale("telecamera del traffico a Madrid").coordinate == (40.42, -3.7)


def test_riflesso_mappa_riconosce_i_mari_nuovi():
    from src.shadowbroker import riflesso
    assert riflesso.riconosci("Mostrami il Mar Nero sulla mappa") == ("mar nero", (43.4, 34.3))


# ── geocoder ─────────────────────────────────────────────────────────────

_TIRANA = [
    {"label": "Tirana, Albania", "lat": 41.33, "lng": 19.82, "place_rank": 16},
    {"label": "Tirana County, Albania", "lat": 41.25, "lng": 19.9, "place_rank": 12},
]


def test_trova_posto_ripiega_sul_geocoder_con_cache(monkeypatch):
    g = _geocoder(monkeypatch, {"Tirana": _TIRANA})
    p = geo.trova_posto("Tirana")
    assert p.fonte == "geocoder" and p.etichetta == "Tirana, Albania"
    assert p.coordinate == (41.33, 19.82)         # il primo di Nominatim (per importanza), non il rango piu' basso
    assert p.ambiguo is None                      # la Contea di Tirana e' lo stesso posto, non un altro paese
    assert geo.trova_posto("tirana").coordinate == (41.33, 19.82)
    assert g.chiamate == ["Tirana"]               # la seconda viene dalla cache


def _r(label, lat, lng, rango):
    return {"label": label, "lat": lat, "lng": lng, "place_rank": rango}


# Risposte vere di Nominatim via ShadowBroker (8 dic, sonda dal vivo): l'ordine e' per importanza.
_MADRID = [_r("Madrid, Community of Madrid, Spain", 40.42, -3.7, 15),
           _r("Madrid, Boone County, Iowa, United States", 41.88, -93.8, 16),
           _r("Madrid, Cundinamarca, Colombia", 4.73, -74.26, 12)]
_VALENCIA = [_r("Valencia, Comarca de València, Valencian Community, Spain", 39.47, -0.38, 16),
             _r("Valencian Community, Spain", 39.5, -0.75, 8),
             _r("Valencia, Carabobo, Venezuela", 10.16, -68.0, 16)]
_ALEXANDRIA = [_r("Alexandria, Alexandria Governorate, Egypt", 31.2, 29.92, 16),
               _r("Alessandria, Piedmont, Italy", 44.91, 8.61, 16),
               _r("Alexandria, Virginia, United States", 38.8, -77.05, 16)]


def test_madrid_dal_geocoder_vince_la_spagna_e_dice_che_e_ambiguo(monkeypatch):
    # Q10 di VERIFICA: prima vinceva il rango piu' basso, cioe' Madrid della Colombia (12 contro 15).
    _geocoder(monkeypatch, {"Madrid!": _MADRID})
    p = geo.geocodifica("Madrid!")
    assert p.coordinate == (40.42, -3.7) and p.etichetta.endswith("Spain")
    assert "ambiguous" in p.ambiguo and "Madrid, Spain" in p.ambiguo and "Colombia" in p.ambiguo
    assert "Community" not in p.ambiguo


def test_valencia_e_la_citta_non_la_comunita(monkeypatch):
    _geocoder(monkeypatch, {"Valencia": _VALENCIA})
    p = geo.trova_posto("Valencia")
    assert p.coordinate == (39.47, -0.38)
    assert "Venezuela" in p.ambiguo and "Valencian" not in p.ambiguo


def test_alessandria_non_e_alexandria_ma_quella_americana_si(monkeypatch):
    _geocoder(monkeypatch, {"Alexandria": _ALEXANDRIA})
    p = geo.trova_posto("Alexandria")
    assert p.coordinate == (31.2, 29.92)
    assert "Virginia" not in p.ambiguo and "United States" in p.ambiguo and "Italy" not in p.ambiguo


def test_senza_altro_paese_non_c_e_nota(monkeypatch):
    _geocoder(monkeypatch, {"Anduril": [_r("Lyon, Rhone, France", 45.76, 4.84, 16),
                                        _r("Lyon, Rhone Valley, France", 45.7, 4.8, 12)]})
    assert geo.trova_posto("Anduril").ambiguo is None


def test_senza_tetto_si_preferiscono_i_luoghi_ai_locali(monkeypatch):
    _geocoder(monkeypatch, {"Mare Qualunque": [
        _r("Ristorante Mare Qualunque, Roma, Italy", 41.9, 12.5, 30),
        _r("Mare Qualunque", 40.0, 20.0, 2)]})
    assert geo.trova_posto("Mare Qualunque", rango_massimo=None).coordinate == (40.0, 20.0)


def test_centra_dice_che_valencia_ha_un_omonimo(mappa, monkeypatch):
    _geocoder(monkeypatch, {"Valencia": _VALENCIA})
    c = ClienteFinto()
    d = _dati(mappa(c).run({"azione": "centra", "luogo": "Valencia"}, {}))
    assert (c.chiamate[0][1]["lat"], c.chiamate[0][1]["lng"]) == (39.47, -0.38)
    assert "Venezuela" in d["ambiguo"]


def test_gli_strumenti_con_punto_da_portano_l_ambiguita_in_testa(monkeypatch):
    import asyncio
    _geocoder(monkeypatch, {"Valencia": _VALENCIA})
    c = ClienteFinto()
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    r = asyncio.run(T.SarTool().execute(json.dumps({"azione": "anomalie", "luogo": "Valencia"}), {}))
    d = _dati(r)
    assert next(iter(d)) == "ambiguo" and "Venezuela" in d["ambiguo"]
    assert (c.chiamate[0][1]["lat"], c.chiamate[0][1]["lng"]) == (39.47, -0.38)
    # luogo del dizionario o coordinate esplicite: nessuna nota
    r = asyncio.run(T.SarTool().execute(json.dumps({"azione": "anomalie", "luogo": "Odessa"}), {}))
    assert "ambiguo" not in _dati(r)


def test_briefing_porta_l_ambiguita_nella_voce_del_centro(monkeypatch):
    _geocoder(monkeypatch, {"Valencia": _VALENCIA})
    voce = B._voce_centro("Valencia", geo.trova_posto("Valencia"), 50)
    assert "Venezuela" in voce["ambiguo"] and voce["trovato_come"].startswith("Valencia")
    assert "ambiguo" not in B._voce_centro("Odessa", geo.trova_posto("Odessa"), 50)


def test_il_mare_vince_sul_ristorante(monkeypatch):
    _geocoder(monkeypatch, {"Mare Qualunque": [
        {"label": "Ristorante Mare Qualunque, Roma", "lat": 41.9, "lng": 12.5, "place_rank": 30},
        {"label": "Mare Qualunque", "lat": 40.0, "lng": 20.0, "place_rank": 2},
    ]})
    assert geo.trova_posto("Mare Qualunque").coordinate == (40.0, 20.0)


def test_solo_aree_scarta_edifici_e_strade(monkeypatch):
    _geocoder(monkeypatch, {"Anduril": [
        {"label": "Anduril Industries, Costa Mesa", "lat": 33.6, "lng": -117.9, "place_rank": 30},
    ]})
    assert geo.trova_posto("Anduril", rango_massimo=geo.RANGO_AREA) is None
    # Revisione del pacchetto C: il tetto vale anche fuori da notizie; senza
    # tetto solo chi lo chiede esplicitamente.
    assert geo.trova_posto("Anduril") is None
    assert geo.trova_posto("Anduril", rango_massimo=None) is not None


_SOLO_UNA_VIA = {"Via Lontana": [
    {"label": "Via Lontana, Pavia", "lat": 41.8, "lng": 12.4, "place_rank": 26},
    {"label": "Ristorante Via Lontana, Milano", "lat": 45.4, "lng": 9.2, "place_rank": 30},
]}


def test_zona_militare_allerte_non_prendono_una_via(monkeypatch):
    _geocoder(monkeypatch, _SOLO_UNA_VIA)
    monkeypatch.setattr(B, "get_store", lambda: StoreFinto())
    for r in (B.zona("Via Lontana"), B.militare(luogo="Via Lontana"),
              B.allerte(luogo="Via Lontana")):
        assert "errore" in r and "osint_geocode" in r["come_recuperare"], r


def test_centra_e_sorveglianza_non_prendono_una_via(monkeypatch):
    _geocoder(monkeypatch, _SOLO_UNA_VIA)
    c = ClienteFinto()
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    monkeypatch.setattr("src.shadowbroker.store.get_store", lambda: StoreFinto())
    r = T.MappaTool().run({"azione": "centra", "luogo": "Via Lontana"}, {})
    assert r["exit_code"] == 1 and "osint_geocode" in r["error"]
    r = T.SorveglianzaTool().run({"azione": "aggiungi", "luogo": "Via Lontana"}, {})
    assert r["exit_code"] == 1 and "osint_geocode" in r["error"]
    assert c.chiamate == []


def test_errore_di_rete_non_resta_in_cache(monkeypatch):
    g = _geocoder(monkeypatch, errore=OSError("giu"))
    assert geo.trova_posto("Tirana") is None
    assert geo.trova_posto("Tirana") is None
    assert len(g.chiamate) == 2


def test_il_mondo_non_si_geocodifica(monkeypatch):
    g = _geocoder(monkeypatch)
    assert geo.trova_posto("worldwide") is None
    assert geo.e_mondo("tutto il mondo") and g.chiamate == []


# ── 2. osint_mappa centra ────────────────────────────────────────────────

@pytest.fixture
def mappa(monkeypatch):
    def _fai(cliente, store=None):
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: cliente)
        monkeypatch.setattr("src.shadowbroker.store.get_store", lambda: store or StoreFinto())
        monkeypatch.setattr(geo, "nome_del_posto", lambda lat, lng: "Yalta, Crimea, UA")
        return T.MappaTool()
    return _fai


def test_centra_mar_nero_dal_dizionario(mappa):
    c = ClienteFinto()
    d = _dati(mappa(c).run({"azione": "centra", "luogo": "Mar Nero"}, {}))
    assert c.chiamate[0][0] == "map_focus"
    assert (c.chiamate[0][1]["lat"], c.chiamate[0][1]["lng"]) == (43.4, 34.3)
    # Per un mare la citta' piu' vicina sarebbe fuorviante.
    assert d["luogo_verificato"] == "Mar Nero"


def test_centra_recupera_col_geocoder(mappa, monkeypatch):
    g = _geocoder(monkeypatch, {"Tirana": _TIRANA[:1]})
    c = ClienteFinto()
    d = _dati(mappa(c).run({"azione": "centra", "luogo": "Tirana"}, {}))
    assert g.chiamate == ["Tirana"]
    assert (c.chiamate[0][1]["lat"], c.chiamate[0][1]["lng"]) == (41.33, 19.82)
    assert d["luogo_verificato"] == "Tirana, Albania"


def test_centra_fallito_dice_come_recuperare(mappa, monkeypatch):
    _geocoder(monkeypatch, {})
    c = ClienteFinto()
    r = mappa(c).run({"azione": "centra", "luogo": "Posto Inesistente"}, {})
    assert r["exit_code"] == 1 and c.chiamate == []
    assert "osint_geocode" in r["error"] and "lat and lng" in r["error"]
    assert "servono" not in r["error"]            # niente vecchio errore secco
    assert "43.4" not in r["error"]               # niente coordinate da copiare


def test_centra_su_identificativo(mappa):
    store = StoreFinto(elementi={"gdelt:3aadbe": {"lat": 31.83, "lng": 70.9, "name": "DI Khan"}})
    c = ClienteFinto()
    mappa(c, store).run({"azione": "centra", "id": "gdelt:3aadbe"}, {})
    assert (c.chiamate[0][1]["lat"], c.chiamate[0][1]["lng"]) == (31.83, 70.9)


def test_centra_con_lat_lng_non_risolve_niente(mappa):
    c = ClienteFinto()
    d = _dati(mappa(c).run({"azione": "centra", "lat": 43.4, "lng": 34.3, "zoom": 5}, {}))
    assert c.chiamate[0][1] == {"lat": 43.4, "lng": 34.3, "zoom": 5.0}
    assert d["luogo_verificato"] == "Yalta, Crimea, UA"


# ── 4. evidenzia restituisce le etichette ────────────────────────────────

def test_evidenzia_dice_cosa_ha_acceso(mappa):
    store = StoreFinto(elementi={
        "gdelt:3aadbe": {"lat": 31.83, "lng": 70.9, "name": "Dera Ismail Khan, Pakistan"},
    })
    c = ClienteFinto()
    d = _dati(mappa(c, store).run(
        {"azione": "evidenzia", "ids": ["gdelt:3aadbe", "gdelt:ffffff"]}, {}))
    assert d["quanti"] == 1
    assert d["evidenziati"] == [{"id": "gdelt:3aadbe", "etichetta": "Dera Ismail Khan, Pakistan"}]
    assert d["non_trovati"] == ["gdelt:ffffff"]
    assert c.chiamate[0][0] == "highlight"


# ── 3. osint_notizie: soggetto a parola intera ───────────────────────────

# Gli eventi veri del caso Mar Nero (giro 2 del T3), ridotti ai campi che
# facevano combaciare "mar": DENMARK, Mark, Martyred.
_EVENTI_MAR_NERO = [
    {"_id": "gdelt:d6ece0", "name": "Russia", "actors": ["DENMARK", "RUSSIA"],
     "num_articles": 40, "lat": 55.75, "lng": 37.62},
    {"_id": "gdelt:de5213", "name": "London, United Kingdom",
     "_headlines_list": ["Mark Kenny on the new James Bond"], "num_articles": 30,
     "lat": 51.5, "lng": -0.12},
    {"_id": "gdelt:3aadbe", "name": "Dera Ismail Khan, Pakistan",
     "_headlines_list": ["Martyred In Di Khan attack"], "num_articles": 20,
     "lat": 31.83, "lng": 70.9},
    {"_id": "gdelt:5eba51", "name": "Sevastopol, Crimea", "actors": ["RUSSIA"],
     "_headlines_list": ["Drone attack on Sevastopol port"], "num_articles": 5,
     "lat": 44.6, "lng": 33.52},
]
_WIRE = [{"title": "Stock market rallies", "summary": "markets up", "ticker": "SPY"}]


@pytest.fixture
def notizie(monkeypatch):
    def _fai(eventi, wire=(), news=(), telegram=()):
        store = StoreFinto(layer={"gdelt": eventi, "news": list(news),
                                  "telegram_osint": list(telegram),
                                  "finnhub_news": list(wire)})
        monkeypatch.setattr(B, "get_store", lambda: store)
        try:
            import services.search.core as ricerca
            monkeypatch.setattr(ricerca, "searxng_search_results", lambda *a, **k: [])
        except Exception:
            pass
        return store
    return _fai


def test_notizie_mar_nero_ora_e_un_luogo(notizie):
    notizie(_EVENTI_MAR_NERO, wire=_WIRE)
    r = B.notizie(luogo="Mar Nero", con_testo=False)
    assert "luogo_come_soggetto" not in r
    assert r["centro"]["raggio_km"] == 650 and r["centro"]["lat"] == 43.4
    assert [e["id"] for e in r["eventi"]] == ["gdelt:5eba51"]


def test_notizie_soggetto_mar_nero_non_pesca_denmark_mark_martyred(notizie):
    notizie(_EVENTI_MAR_NERO, wire=_WIRE)
    r = B.notizie(soggetto="Mar Nero", con_testo=False)
    assert r["eventi"] == []
    assert "notizie_finanziarie" not in r          # "mar" dentro "market"
    assert "No event" in r["soggetto_non_trovato"]


# Revisione del pacchetto C: "nessun evento nomina X, dillo" solo se nessuna
# fonte lo nomina. Prima bastava GDELT vuoto, anche col wire pieno su X.
_SENZA_RHEINMETALL = [{"name": "Floods in Pakistan", "num_articles": 5,
                       "actors": ["PAKISTAN"], "_headlines_list": ["Floods"]}]


def test_notizie_soggetto_nel_wire_non_e_non_trovato(notizie):
    notizie(_SENZA_RHEINMETALL, wire=[
        {"title": "Rheinmetall wins new ammunition order", "summary": "", "ticker": "RHM"}])
    r = B.notizie(soggetto="Rheinmetall", con_testo=False)
    assert r["eventi"] == [] and r["notizie_finanziarie"]
    assert "soggetto_non_trovato" not in r


def test_notizie_soggetto_nel_web_non_e_non_trovato(notizie, monkeypatch):
    notizie(_SENZA_RHEINMETALL)
    import services.search.core as ricerca
    monkeypatch.setattr(ricerca, "searxng_search_results",
                        lambda *a, **k: [{"title": "Rheinmetall news", "url": "https://x"}])
    r = B.notizie(soggetto="Rheinmetall", con_testo=False)
    assert r["web"] and "soggetto_non_trovato" not in r


def test_notizie_soggetto_in_nessuna_fonte_resta_non_trovato(notizie):
    notizie(_SENZA_RHEINMETALL, wire=_WIRE)
    r = B.notizie(soggetto="Rheinmetall", con_testo=False)
    assert "No event" in r["soggetto_non_trovato"]


def test_notizie_soggetto_di_piu_parole_le_vuole_tutte(notizie):
    notizie([
        {"name": "Poste Italiane results beat estimates", "num_articles": 3},
        {"name": "Aziende italiane in crescita", "num_articles": 9},
        {"name": "Poste francesi in sciopero", "num_articles": 8},
    ])
    r = B.notizie(soggetto="Poste Italiane", con_testo=False)
    assert [e["dove"] for e in r["eventi"]] == ["Poste Italiane results beat estimates"]


def test_notizie_parola_intera_con_maiuscole_e_possessivo(notizie):
    notizie([
        {"name": "Boeing's new tanker", "num_articles": 3},
        {"name": "BOEING strike ends", "num_articles": 2},
        {"name": "Boeingville fair", "num_articles": 9},
    ])
    r = B.notizie(soggetto="Boeing", con_testo=False)
    assert {e["dove"] for e in r["eventi"]} == {"Boeing's new tanker", "BOEING strike ends"}


def test_notizie_rss_e_telegram_filtrati_dal_soggetto(notizie):
    notizie([{"name": "Eni signs deal", "num_articles": 3}],
            news=[{"title": "Earthquake in Chile", "oracle_score": 9},
                  {"title": "Eni profits rise", "oracle_score": 2}],
            telegram=[{"title": "Armenia border clash", "risk_score": 9}])
    r = B.notizie(soggetto="Eni", con_testo=False)
    assert [n["titolo"] for n in r["notizie_rss"]] == ["Eni profits rise"]
    assert "telegram" not in r


def test_notizie_azienda_in_luogo_non_va_al_geocoder(notizie):
    # Il geocoder dell'attrezzo esplode se chiamato: "Leonardo" non ci arriva.
    notizie([{"name": "Leonardo wins contract", "num_articles": 3}])
    r = B.notizie(luogo="Leonardo", con_testo=False)
    assert "luogo_come_soggetto" in r and r["soggetto"] == "Leonardo"
    assert [e["dove"] for e in r["eventi"]] == ["Leonardo wins contract"]


def test_notizie_geocoder_solo_aree(notizie, monkeypatch):
    _geocoder(monkeypatch, {
        "Anduril": [{"label": "Anduril HQ", "lat": 33.6, "lng": -117.9, "place_rank": 30}],
        "Avdiivka": [{"label": "Avdiivka, Donetsk Oblast, Ukraine", "lat": 48.14,
                      "lng": 37.74, "place_rank": 18}],
    })
    notizie([{"name": "Avdiivka shelling", "num_articles": 2, "lat": 48.14, "lng": 37.75}])
    r = B.notizie(luogo="Anduril", con_testo=False)
    assert "luogo_come_soggetto" in r
    r = B.notizie(luogo="Avdiivka", con_testo=False)
    assert r["centro"]["trovato_come"].startswith("Avdiivka") and r["centro"]["raggio_km"] == 400
    assert len(r["eventi"]) == 1


def test_niente_piu_osint_testo_negli_esiti(notizie, monkeypatch):
    notizie([{"name": "Kyiv, Ukraine", "num_articles": 3, "event_date": "20000101"}])
    r = B.notizie(luogo="Kyiv", tema="zzzqqq", con_testo=False)
    assert "osint_testo" not in r["tema_non_trovato"]
    assert "osint_notizie" in r["tema_non_trovato"]
    import services.search.core as ricerca
    monkeypatch.setattr(ricerca, "searxng_search_results",
                        lambda *a, **k: [{"title": "x", "url": "https://example.invalid"}])
    d = _dati(T.WebTool().run({"query": "x"}, {}))
    assert "osint_testo" not in d["nota"] and "osint_notizie" in d["nota"]


# ── 1 bis. militare, allerte, zona: stessa risoluzione ───────────────────

def test_militare_luogo_sconosciuto_e_un_errore_non_il_mondo(monkeypatch):
    _geocoder(monkeypatch, {})
    store = StoreFinto()
    monkeypatch.setattr(B, "get_store", lambda: store)
    r = B.militare(luogo="Posto Inesistente")
    assert "errore" in r and "osint_geocode" in r["come_recuperare"]
    assert "Omit luogo" in r["come_recuperare"] and store.caricati == []


def test_militare_mondo_e_il_luogo_vuoto(monkeypatch):
    monkeypatch.setattr(B, "get_store", lambda: StoreFinto())
    r = B.militare(luogo="worldwide")
    assert "errore" not in r and "centro" not in r


def test_militare_raggio_del_mare_e_raggio_esplicito(monkeypatch):
    monkeypatch.setattr(B, "get_store", lambda: StoreFinto())
    assert B.militare(luogo="Mar Nero")["centro"]["raggio_km"] == 650
    assert B.militare(luogo="Mar Nero", raggio_km=300)["centro"]["raggio_km"] == 300
    assert B.militare(luogo="Kyiv")["centro"]["raggio_km"] == 1000


@pytest.mark.parametrize("luogo", ["Baltico", "Baltic", "Mar Baltico", "Baltic Sea",
                                   "Mar Rosso", "Red Sea", "Golfo Persico", "Persian Gulf"])
def test_i_mari_che_c_erano_tengono_i_raggi_di_prima(monkeypatch, notizie, luogo):
    """Revisione del pacchetto C: il raggio d'area vale solo per le aree
    nuove. Baltico, Mar Rosso e Golfo Persico restano coi predefiniti di ogni
    strumento: prima militare sul Baltico scendeva da 1000 a 600 km e perdeva
    San Pietroburgo."""
    notizie([])
    assert B.militare(luogo=luogo)["centro"]["raggio_km"] == 1000
    assert B.allerte(luogo=luogo)["centro"]["raggio_km"] == 1000
    assert B.zona(luogo)["centro"]["raggio_km"] == 200
    assert B.notizie(luogo=luogo, con_testo=False)["centro"]["raggio_km"] == 400
    lat, lng = geo.POSTI["baltico"]
    assert geo.distanza_km(lat, lng, 59.93, 30.3) <= 1000   # San Pietroburgo


def test_allerte_luogo_sconosciuto_e_un_errore(monkeypatch):
    _geocoder(monkeypatch, {})
    monkeypatch.setattr(B, "get_store", lambda: StoreFinto())
    r = B.allerte(luogo="Posto Inesistente")
    assert "errore" in r and "come_recuperare" in r


def test_zona_mar_nero_e_errore_in_inglese(monkeypatch):
    _geocoder(monkeypatch, {})
    monkeypatch.setattr(B, "get_store", lambda: StoreFinto())
    assert B.zona("Mar Nero")["centro"]["raggio_km"] == 650
    r = B.zona("Posto Inesistente")
    assert r["errore"].startswith("place not found") and "lat,lng" in r["come_recuperare"]


def test_sorveglianza_area_sconosciuta_dice_come_recuperare(monkeypatch):
    _geocoder(monkeypatch, {})
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: ClienteFinto())
    r = T.SorveglianzaTool().run({"azione": "aggiungi", "luogo": "Posto Inesistente"}, {})
    assert r["exit_code"] == 1 and "osint_geocode" in r["error"]


def _sorveglia(monkeypatch, **args):
    c = ClienteFinto()
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    d = _dati(T.SorveglianzaTool().run({"azione": "aggiungi", **args}, {}))
    return c, d


def test_sorveglianza_di_aerei_militari_chiede_solo_i_militari(monkeypatch):
    # Q17 di VERIFICA: "aereo militare sopra Odessa" partiva come ogni aereo e nave a 100 km.
    for bersaglio in ("aerei militari", "military aircraft", "voli militari"):
        c, d = _sorveglia(monkeypatch, luogo="Odessa", bersaglio=bersaglio, raggio_km=50)
        cmd, args = c.chiamate[0]
        assert cmd == "watch_area" and args["entity_types"] == ["military_flights"] and args["radius_km"] == 50
        assert d["cosa_sorveglia"] == "military aircraft only"


def test_sorveglianza_senza_filtro_dice_che_guarda_tutto(monkeypatch):
    for extra in ({}, {"bersaglio": "navi militari"}, {"bersaglio": "aerei"}):
        c, d = _sorveglia(monkeypatch, luogo="Odessa", **extra)
        assert "entity_types" not in c.chiamate[0][1]
        assert "ALL aircraft and ships" in d["cosa_sorveglia"]


def test_sorveglianza_dice_che_il_luogo_e_ambiguo(monkeypatch):
    _geocoder(monkeypatch, {"Valencia": _VALENCIA})
    c, d = _sorveglia(monkeypatch, luogo="Valencia")
    assert (c.chiamate[0][1]["lat"], c.chiamate[0][1]["lng"]) == (39.47, -0.38)
    assert d["luogo_trovato"].startswith("Valencia") and "Venezuela" in d["ambiguo"]
    c, d = _sorveglia(monkeypatch, luogo="Odessa")
    assert "ambiguo" not in d and "luogo_trovato" not in d


# ── note dentro gli esiti (VERIFICA B/C, 8 dic) ──────────────────────────

def test_sar_scene_con_un_luogo_dice_che_il_luogo_non_e_stato_usato(monkeypatch):
    c = ClienteFinto()
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    for azione in ("scene", "copertura"):
        d = _dati(T.SarTool().run({"azione": azione, "luogo": "Odessa"}, {}))
        assert "NOT used" in d["nota"] and "anomalie" in d["nota"]
        d = _dati(T.SarTool().run({"azione": azione, "area": "odessa-port"}, {}))
        assert "nota" not in d


def test_sanzioni_dicono_che_e_una_ricerca_per_nome(monkeypatch):
    tossico = {"matches": [{"name": "CHIT LINN MYAING TOYOTA", "schema": "Company", "countries": ["mm"],
                            "programs": [], "datasets": ["us_ofac_sdn"], "aliases": ["x" * 50]}]}
    r = T.ReconTool._sanzioni_corte(tossico, "Toyota")
    assert "'Toyota'" in r["leggi_cosi"] and "never say the asked one is sanctioned" in r["leggi_cosi"]
    assert "aliases" not in r["matches"][0]
    assert "leggi_cosi" not in T.ReconTool._sanzioni_corte({"matches": []}, "Toyota")


def test_rischio_classifica_dice_che_non_c_e_un_trend(monkeypatch):
    c = ClienteFinto()
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    d = _dati(T.RischioTool().run({"azione": "classifica"}, {}))
    assert c.chiamate[0][0] == "gt_top_alerts" and "NO trend" in d["leggi_cosi"]


@pytest.mark.parametrize("cls,luogo", [(T.ZonaTool, "Mar Nero"), (T.MilitareTool, "Mar Nero"),
                                       (T.AllerteTool, "Mar Nero")])
def test_gli_strumenti_non_impongono_il_raggio(monkeypatch, cls, luogo):
    visti = []
    for nome in ("zona", "militare", "allerte"):
        monkeypatch.setattr(B, nome, lambda **k: visti.append(k) or {"ok": True})
    cls().run({"luogo": luogo}, {})
    cls().run({"luogo": luogo, "raggio_km": 300}, {})
    assert visti[0]["raggio_km"] is None and visti[1]["raggio_km"] == 300


# ── 5. navi militari ed eta' dei dati ────────────────────────────────────

_NAVI = [
    {"_id": "ships:1", "name": "CARGO ONE", "type": "cargo", "lat": 43.0, "lng": 34.0},
    {"_id": "ships:2", "name": "TANKER TWO", "type": "tanker", "lat": 43.1, "lng": 34.1},
    {"_id": "ships:3", "name": "WARSHIP", "type": "military_vessel", "country": "Turkey",
     "lat": 42.0, "lng": 30.0},
    {"_id": "ships:4", "name": "HAI XUN", "type": "unknown", "plan_force": "CCG",
     "lat": 43.5, "lng": 34.5},
]


def test_navi_militari_sono_solo_militari(monkeypatch):
    monkeypatch.setattr(B, "get_store", lambda: StoreFinto(layer={"ships": _NAVI}))
    r = B.militare(luogo="Mar Nero")
    # Ordinate per distanza dal centro: HAI XUN a ~20 km, WARSHIP a ~380.
    assert [n["nome"] for n in r["navi_militari"]] == ["HAI XUN", "WARSHIP"]
    assert r["totali"]["navi_militari"] == 2
    assert r["navi_civili_escluse"] == {"quante": 2, "per_tipo": {"cargo": 1, "tanker": 1}}
    assert "nota_navi" not in r                   # nessuna portaerei stimata


def test_nota_portaerei_solo_con_una_portaerei(monkeypatch):
    navi = _NAVI + [{"_id": "ships:5", "name": "USS X", "type": "carrier", "estimated": True,
                     "lat": 43.2, "lng": 34.2}]
    monkeypatch.setattr(B, "get_store", lambda: StoreFinto(layer={"ships": navi}))
    r = B.militare(luogo="Mar Nero")
    assert "nota_navi" in r and any(n.get("stimata") for n in r["navi_militari"])


def _iso(minuti_fa: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minuti_fa)).replace(
        tzinfo=None).isoformat()


def test_militare_dichiara_i_layer_fermi(monkeypatch):
    voli = [{"_id": "military_flights:1", "callsign": "FORTE10", "lat": 43.0, "lng": 34.0}]
    monkeypatch.setattr(B, "get_store", lambda: StoreFinto(
        layer={"military_flights": voli, "ships": _NAVI}))
    monkeypatch.setattr(B, "_freschezza_sorgenti", lambda: {
        "military_flights": _iso(34), "ships": _iso(1)})
    r = B.militare(luogo="Mar Nero")
    vecchi = r["dati_non_aggiornati"]
    assert vecchi["military_flights"]["minuti_fa"] == 34
    assert vecchi["military_flights"]["ora_dati_utc"].endswith("Z")
    assert "ships" not in vecchi and "not now" in vecchi["nota"]


def test_militare_dati_freschi_o_eta_ignota_niente_avviso(monkeypatch):
    voli = [{"_id": "military_flights:1", "callsign": "FORTE10", "lat": 43.0, "lng": 34.0}]
    monkeypatch.setattr(B, "get_store", lambda: StoreFinto(layer={"military_flights": voli}))
    monkeypatch.setattr(B, "_freschezza_sorgenti", lambda: {"military_flights": _iso(1)})
    assert "dati_non_aggiornati" not in B.militare(luogo="Mar Nero")
    monkeypatch.setattr(B, "_freschezza_sorgenti", lambda: None)
    assert "dati_non_aggiornati" not in B.militare(luogo="Mar Nero")


def test_tracked_vale_la_sorgente_piu_recente(monkeypatch):
    monkeypatch.setattr(B, "_freschezza_sorgenti", lambda: {
        "military_flights": _iso(2), "commercial_flights": _iso(60)})
    assert B._dati_vecchi(["tracked_flights"]) is None
    monkeypatch.setattr(B, "_freschezza_sorgenti", lambda: {"commercial_flights": _iso(60)})
    assert B._dati_vecchi(["tracked_flights"])["tracked_flights"]["minuti_fa"] == 60
    monkeypatch.setattr(B, "_freschezza_sorgenti", lambda: {})
    assert B._dati_vecchi(["ships"])["ships"] == {"ora_dati_utc": "unknown"}
    assert B._dati_vecchi(["gdelt"]) is None      # non e' un layer in movimento


def test_zona_dichiara_i_layer_fermi(monkeypatch):
    monkeypatch.setattr(B, "get_store", lambda: StoreFinto(layer={"ships": _NAVI}))
    monkeypatch.setattr(B, "_freschezza_sorgenti", lambda: {"ships": _iso(45)})
    r = B.zona("Mar Nero")
    assert r["dati_non_aggiornati"]["ships"]["minuti_fa"] == 45


def test_freschezza_letta_da_health_una_volta(monkeypatch):
    monkeypatch.undo()                               # la funzione vera
    B._freschezza.update({"quando": 0.0, "dati": None})
    aperti = []

    class _Risposta:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"freshness": {"ships": "2026-09-27T00:30:00"}}).encode()

    class _Client:
        base = "http://127.0.0.1:9"

    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: _Client())
    monkeypatch.setattr(B.urllib.request, "urlopen",
                        lambda url, timeout=None: aperti.append((url, timeout)) or _Risposta())
    assert B._freschezza_sorgenti() == {"ships": "2026-09-27T00:30:00"}
    assert B._freschezza_sorgenti() == {"ships": "2026-09-27T00:30:00"}
    assert aperti == [("http://127.0.0.1:9/api/health", B._FRESCHEZZA_TIMEOUT_S)]

    def _giu(url, timeout=None):
        raise OSError("giu")

    B._freschezza.update({"quando": 0.0, "dati": None})
    monkeypatch.setattr(B.urllib.request, "urlopen", _giu)
    assert B._freschezza_sorgenti() is None
    geo._cache_geocoder.clear()
