"""osint_quadro probabilita e fornitori (LOTTO 1 quadro2): get_prediction_markets e /api/scm-suppliers.

Cliente finto: nessuna chiamata vera. La raccolta dei mercati e' SPENTA nel backend vivo (lista vuota): la risposta onesta e'
"mercati spenti", mai "nessun mercato" ne' una probabilita' inventata.
"""
import json

import pytest

from src import harness_v7 as v7
from src.agent_tools import shadowbroker_tools as T


class Cliente:
    def __init__(self, mercati=None, fornitori=None, errore=None):
        self.chiamate = []
        self._mercati, self._fornitori, self._errore = mercati, fornitori, errore

    def comando(self, cmd, args=None, timeout=None):
        self.chiamate.append((cmd, args or {}))
        if self._errore:
            raise self._errore
        return self._mercati

    def http_get(self, path, params=None, timeout=None):
        self.chiamate.append((path, params or {}))
        if self._errore:
            raise self._errore
        return self._fornitori


@pytest.fixture
def quadro(monkeypatch):
    def _fai(cliente):
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: cliente)
        return T.QuadroTool()
    return _fai


def _dati(esito):
    assert esito.get("exit_code") == 0, esito
    return json.loads(esito["output"])


def _mercato(titolo, pct, volume=1000, delta=None, fonti=("POLY",), fine="2026-12-31T00:00:00Z", **altro):
    return {"title": titolo, "consensus_pct": pct, "delta_pct": delta, "volume": volume, "kalshi_volume": 0,
            "end_date": fine, "category": altro.pop("category", "Politics"), "description": altro.pop("description", ""),
            "sources": [{"name": f, "pct": pct} for f in fonti]}


def test_mercati_spenti_risposta_onesta(quadro):
    c = Cliente(mercati=[])
    d = _dati(quadro(c).run({"azione": "probabilita", "tema": "ukraine"}, {}))
    assert c.chiamate == [("get_prediction_markets", {})]
    assert d["stato"] == "spenti" and d["mercati"] == []
    assert "switched OFF" in d["leggi_cosi"] and "NOT 'no market exists'" in d["leggi_cosi"]
    assert "never estimate" in d["leggi_cosi"]


@pytest.mark.parametrize("risposta", [None, {}, "boh", [None, 3]])
def test_risposta_strana_come_spenti(quadro, risposta):
    assert _dati(quadro(Cliente(mercati=risposta)).run({"azione": "probabilita"}, {}))["stato"] == "spenti"


def test_mercati_accesi_righe_numerate_per_volume(quadro):
    mercati = [_mercato("Ukraine ceasefire in 2026?", 31.5, volume=5000, delta=2.0, fonti=("POLY", "KALSHI")),
               _mercato("Fed cuts rates in March?", 70, volume=90000, category="Economy"),
               _mercato("Taiwan invasion by 2027?", 4, volume=200)]
    d = _dati(quadro(Cliente(mercati=mercati)).run({"azione": "probabilita"}, {}))
    assert d["quanti_totali"] == 3 and [m["n"] for m in d["mercati"]] == [1, 2, 3]
    assert d["mercati"][0]["etichetta"].startswith("Fed cuts rates in March? | 70%")
    uk = d["mercati"][1]["etichetta"]
    assert "31.5%" in uk and "(+2 since the last fetch)" in uk and "Poly+Kalshi" in uk and "ends 2026-12-31" in uk
    assert all(m["id"].startswith("mercati:") for m in d["mercati"])
    assert "NOT a forecast" in d["leggi_cosi"]


def test_tema_filtra_titolo_descrizione_categoria(quadro):
    mercati = [_mercato("Ceasefire by June?", 20, description="Russia and Ukraine"),
               _mercato("Fed cuts rates?", 60, category="Economy"),
               _mercato("Ukraine joins NATO?", 3)]
    c = Cliente(mercati=mercati)
    d = _dati(quadro(c).run({"azione": "probabilita", "tema": "Ukraine"}, {}))
    assert sorted(m["etichetta"][:8] for m in d["mercati"]) == ["Ceasefir", "Ukraine "]
    d2 = _dati(quadro(c).run({"azione": "probabilita", "tema": "economy rates"}, {}))
    assert len(d2["mercati"]) == 1 and d2["mercati"][0]["etichetta"].startswith("Fed cuts")


def test_tema_senza_corrispondenze_non_e_spento(quadro):
    d = _dati(quadro(Cliente(mercati=[_mercato("Fed cuts rates?", 60)])).run({"azione": "probabilita", "tema": "guerra"}, {}))
    assert d["stato"] == "nessuna_corrispondenza" and d["quanti_totali"] == 1 and d["mercati"] == []
    assert "English keywords" in d["leggi_cosi"] and "switched OFF" not in d["leggi_cosi"]


def test_massimo_dieci_mercati(quadro):
    d = _dati(quadro(Cliente(mercati=[_mercato(f"Evento numero {i}?", i, volume=i) for i in range(25)])).run(
        {"azione": "probabilita"}, {}))
    assert len(d["mercati"]) == 10 and d["quanti_totali"] == 25
    assert d["mercati"][0]["etichetta"].startswith("Evento numero 24?")


def test_fornitori_righe_con_rischio(quadro):
    fornitori = {"suppliers": [
        {"id": "sup-a", "name": "TSMC Fab 12 (Tier 1)", "city": "Hsinchu", "country": "Taiwan", "category": "Semiconductor",
         "risk_level": "NORMAL", "active_threats": []},
        {"id": "sup-b", "name": "Bosch Auto Parts (Tier 1)", "city": "Stuttgart", "country": "Germany",
         "category": "Automotive", "risk_level": "ELEVATED", "active_threats": [{"x": 1}, {"x": 2}]}]}
    c = Cliente(fornitori=fornitori)
    d = _dati(quadro(c).run({"azione": "fornitori"}, {}))
    assert c.chiamate == [("/api/scm-suppliers", {})] and d["quanti"] == 2
    assert d["fornitori"][0]["etichetta"] == "Bosch Auto Parts (Tier 1) | Automotive | Stuttgart, Germany | risk ELEVATED | 2 active threats"
    assert d["fornitori"][1]["etichetta"].endswith("risk NORMAL") and d["fornitori"][1]["id"].startswith("fornitori:")
    assert "FIXED list" in d["leggi_cosi"] and "not a guarantee" in d["leggi_cosi"]


def test_fornitori_vuoto_o_strano(quadro):
    d = _dati(quadro(Cliente(fornitori={"suppliers": []})).run({"azione": "fornitori"}, {}))
    assert d["fornitori"] == [] and "could not be read" in d["leggi_cosi"]
    assert _dati(quadro(Cliente(fornitori="boh")).run({"azione": "catena"}, {}))["quanti"] == 0


def test_errore_del_backend(quadro):
    for azione in ("probabilita", "fornitori"):
        e = quadro(Cliente(errore=RuntimeError("down"))).run({"azione": azione}, {})
        assert e["exit_code"] != 0 and "down" in e["error"]


def test_azione_ignota_elenca_le_nuove_solo_col_flag(quadro, monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "quadro,quadro2")
    e = quadro(Cliente()).run({"azione": "boh"}, {})
    assert e["exit_code"] != 0 and "probabilita, fornitori" in e["error"]
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "quadro")
    e = quadro(Cliente()).run({"azione": "boh"}, {})
    assert e["exit_code"] != 0 and "freschezza)" in e["error"] and "probabilita" not in e["error"]


def test_playbook_dice_di_non_avere_la_probabilita_solo_senza_flag(quadro, monkeypatch):
    class C(Cliente):
        def comando(self, cmd, args=None, timeout=None):
            return {"results": []}
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "quadro")
    spento = quadro(C()).run({"azione": "buongiorno"}, {})["output"]
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "quadro,quadro2")
    acceso = quadro(C()).run({"azione": "buongiorno"}, {})["output"]
    assert "NO probability of war or escalation and NO Italian road traffic data here: if asked" in spento
    assert "probabilita" not in spento
    assert "NO computed probability of war" in acceso and "azione='probabilita'" in acceso


def test_schema_solo_col_flag():
    from src.shadowbroker import schemi
    base = next(s for s in schemi.OSINT_TOOL_SCHEMAS if s["function"]["name"] == "osint_quadro")
    testo = json.dumps(base)
    assert "probabilita" not in testo and "fornitori" not in testo and "tema" not in testo and "supplier" not in testo
    assert v7.con_v2([base], fl=set()) == [base] and v7.con_v2([base], fl={"quadro"}) == [base]
    nuovo = v7.con_v2([base], fl={"quadro2"})[0]
    p = nuovo["function"]["parameters"]["properties"]
    assert p["azione"]["enum"][-2:] == ["probabilita", "fornitori"] and "tema" in p
    assert "Polymarket" in nuovo["function"]["description"] and "i fornitori di chip" in nuovo["function"]["description"]
    assert schemi.con_variante(nuovo, "quadro2") == nuovo  # idempotente
    assert "prediction" not in __import__("src.tool_index", fromlist=["x"]).BUILTIN_TOOL_DESCRIPTIONS["osint_quadro"].lower()


def test_le_liste_si_leggono_con_liste_json(quadro):
    """S2: "la seconda" deve risolversi anche sugli esiti nuovi."""
    d = _dati(quadro(Cliente(mercati=[_mercato("A?", 10, volume=9), _mercato("B?", 20, volume=1)])).run(
        {"azione": "probabilita"}, {}))
    voci = v7.liste_json(json.dumps(d))
    assert voci and [v[0] for v in voci[0]][:2] == ["A? | 10% | Poly | ends 2026-12-31", "B? | 20% | Poly | ends 2026-12-31"]


@pytest.mark.parametrize("azione", ["probabilita", "fornitori", "catena", "mercati"])
def test_le_azioni_nuove_sono_di_sola_lettura(azione):
    from src.tool_capabilities import ToolEffect, capabilities_for_action, classe_azione_sb
    cap = capabilities_for_action("osint_quadro", json.dumps({"azione": azione}))
    assert cap.known and not (cap.effects & {ToolEffect.UI_SIDE_EFFECT, ToolEffect.EXTERNAL_SIDE_EFFECT, ToolEffect.DESTRUCTIVE})
    assert classe_azione_sb("osint_quadro", json.dumps({"azione": azione})) is None


FL = {"quadro", "quadro2"}


@pytest.mark.parametrize("domanda", [
    "cosa quotano i mercati di previsione sull'Ucraina?", "what do prediction markets say about the ceasefire?",
    "cosa dice Polymarket sulle elezioni?", "e Kalshi cosa quota?", "qual e' la probabilita' di una guerra tra Cina e Taiwan?",
    "what are the odds of a ceasefire?", "i fornitori di chip sono a rischio?", "are suppliers of semiconductors in Taiwan at risk?",
    "com'e' messa la catena di fornitura globale?", "TSMC e' a rischio per il terremoto?"])
def test_lessico_si(domanda):
    assert v7.nomi_4b(domanda, fl=FL) == ["osint_quadro"], domanda


@pytest.mark.parametrize("domanda", [
    "come ottimizzo la catena di fornitura della mia azienda?", "attacco alla supply chain di npm: cosa e' successo?",
    "il prezzo del bitcoin oggi", "come vanno i mercati azionari?", "ho un fornitore di chip per il mio progetto?",
    "elenco dei fornitori della nostra azienda", "ciao", "probabilita' di pioggia domani a Roma?",
    "sai di software per la supply chain management?", "probabilita' di un attacco hacker alla nostra azienda?",
    "i fornitori di chip della nostra azienda sono a rischio?", "mi serve un fornitore di chip per il mio progetto",
    "what are the odds of a bug in my python code?", "chances of rain tomorrow?"])
def test_lessico_no(domanda):
    assert v7.nomi_4b(domanda, fl=FL) == [], domanda


def test_senza_estensione_il_quadro_resta_come_prima():
    # senza quadro2 le domande sui mercati di previsione non chiamano nulla; con quadro2 spento il lessico di prima resta
    assert v7.nomi_4b("cosa quotano i mercati di previsione?", fl={"quadro"}) == []
    assert v7.nomi_4b("cosa e' cambiato dalle otto?", fl={"quadro"}) == ["osint_quadro"]
    assert v7.nomi_4b("i fornitori di chip sono a rischio?", fl={"quadro2"}) == []  # l'estensione vuole la famiglia
    # "mercat*" scarta il quadro come prima; solo col flag i mercati di PREVISIONE non sono di borsa
    assert v7.nomi_4b("cos'e' cambiato nei mercati di previsione?", fl={"quadro"}) == []
    assert v7.nomi_4b("cos'e' cambiato nei mercati di previsione?", fl=FL) == ["osint_quadro"]
    assert v7.nomi_4b("cos'e' cambiato nei mercati azionari?", fl=FL) == []


def test_estensione_spenta_di_serie_e_ricetta():
    assert "quadro2" not in v7.PREDEFINITI.split(",")
    ric = " ".join(v7.ricette_4b(["osint_quadro"], fl=FL))
    assert "prediction-market quotes, osint_quadro(azione='probabilita'" in ric and "Exception to 'no probability of war'" in ric
    spenta = " ".join(v7.ricette_4b(["osint_quadro"], fl={"quadro"}))
    assert spenta == v7.RICETTA_QUADRO and "probability of war and no Italian road traffic data" in spenta
    assert "prediction" not in spenta.lower()
