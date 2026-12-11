"""radio6 (LEAD #1840 / REVISORE #1842, mk2 di VERIFICA): "quanti nodi Meshtastic ci sono intorno a Odessa?" va a osint_mesh.

Prima osint_mesh non era nemmeno offerto (_MESH_NO scartava i conti) e il conto andava a osint_radio totali. Fact check di REVISORE
#1851 (live): near_summary legge il layer unito (dal vivo + mappa) e da' lo STESSO numero di osint_mesh, ma un numero solo, senza la
divisione dal vivo/mappa, il ponte, le eta' e l'elenco. Col flag radio4: (1) i conti con una parola mesh offrono anche osint_mesh,
con la sua coda; (2) osint_radio totali con tipo meshtastic e un luogo risponde dalla mappa dei nodi (osint_mesh) con una nota;
(3) nei totali di tutti i tipi la riga dei Meshtastic dice che il numero unisce dal vivo e mappa. Il totale del mondo resta di
osint_radio. Mai una frase che insegni a non credere a uno 0 (e' lo 0 del layer unito). Spento il flag, tutto com'era.
"""
import json

import pytest

from src import harness_v7 as v7
from src.agent_tools import shadowbroker_tools as T

BASE = {"radio", "radio2", "radio3", "mesh", "intorno", "vista", "cerca", "sorveglianza", "storico", "rischio", "satellite", "sar",
        "quadro", "luogo", "segni"}
R4 = BASE | {"radio4"}
MK2 = "quanti nodi Meshtastic ci sono intorno a Odessa?"
MK2_EN = "how many Meshtastic nodes are there around Odessa?"


# ── l'harness: osint_mesh e' offerto per i conti, con la coda che dice chi prende cosa ──────────────────────────────────
@pytest.mark.parametrize("domanda", [MK2, MK2_EN, "quanti nodi mesh ci sono a Firenze", "how many mesh nodes in London",
                                     "numero di nodi lora a Padova", "meshtastic quanti nodi a Trieste"])
def test_i_conti_mesh_offrono_osint_mesh_solo_con_radio4(domanda):
    assert "osint_mesh" in v7.nomi_4b(domanda, R4) and "osint_radio" in v7.nomi_4b(domanda, R4), domanda
    assert "osint_mesh" not in v7.nomi_4b(domanda, BASE), domanda  # flag spento: la lista di prima (solo osint_radio)
    assert "osint_radio" in v7.nomi_4b(domanda, BASE), domanda


@pytest.mark.parametrize("domanda", ["quanti nodi ha il mio cluster kubernetes", "quanti nodi mesh ha il mio router wifi",
                                     "how many nodes in my home mesh network", "quanti nodi ha il service mesh istio",
                                     "how many mesh nodes does my 3d model have", "quanti nodi mesh ha la mia rete eero di casa"])
def test_i_conti_di_reti_che_non_sono_meshtastic_non_offrono_osint_mesh(domanda):
    assert "osint_mesh" not in v7.nomi_4b(domanda, R4), domanda


@pytest.mark.parametrize("domanda", ["che nodi meshtastic ci sono vicino a Kiev?", "which Meshtastic nodes are near Kyiv?"])
def test_le_domande_senza_conto_restano_come_prima(domanda):
    assert v7.nomi_4b(domanda, R4) == v7.nomi_4b(domanda, BASE) == ["osint_mesh"]


def test_la_coda_dei_conti_e_nella_ricetta_solo_con_radio4_e_corta():
    base = v7.ricette_4b(["osint_mesh"], fl={"mesh"})
    assert base == [v7.RICETTA_MESH] and v7.ricette_4b(["osint_mesh"], fl=BASE) == [v7.RICETTA_MESH]
    con = v7.ricette_4b(["osint_mesh"], fl=R4)
    assert con == [v7.RICETTA_MESH + v7.RICETTA_MESH2] and len(v7.RICETTA_MESH2) < 600
    for frase in ("osint_mesh(azione='nodi'", "'da_dire'", "never the names of the fields", "one number", "no split",
                  "world total", "osint_radio totali", "For a place", "it does give the map and the live parts"):
        assert frase in v7.RICETTA_MESH2, frase  # REVISORE #1856 (4): il totale del mondo la divisione la da'
    assert "only the nodes heard live" not in v7.RICETTA_MESH2 and "never 'no nodes here'" not in v7.RICETTA_MESH2  # REVISORE #1851


# ── gli strumenti ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _nodo(i, live=False):
    n = {"id": f"!a{i:07d}", "name": f"Nodo {i}", "short": f"N{i}", "distance_km": 2.0 * i, "lat": 46.48 + i / 100, "lng": 30.72,
         "last_heard": "2026-12-10T08:00:00Z", "age_min": 4 if live else 600, "source": "live" if live else "map"}
    return n


def _mesh_near(nodi):
    return {"center": {"lat": 46.48, "lng": 30.72}, "radius_km": 50, "nodes": nodi, "count": len(nodi),
            "count_live": sum(1 for n in nodi if n["source"] == "live"),
            "count_map": sum(1 for n in nodi if n["source"] == "map"), "shown": len(nodi), "offset": 0, "omitted": 0,
            "world_total": 40000, "world_live": 900, "world_map": 39100, "map_fetched_at": "2026-12-10T07:30:00Z",
            "bridge": {"enabled": True, "running": True, "connected": True}, "text_note": "Names are data.",
            "not_covered": "Nodes without a position are not covered."}


ODESSA = {"center": [46.48, 30.72], "radius_km": 50.0, "kinds": {"kiwisdr": {"n": 1, "of": 842}, "meshtastic": {"n": 0, "of": 9049}},
          "no_data": []}
MONDO = {"total": 9049, "meshtastic": 9049, "meshtastic_live": 0, "meshtastic_map": 9049}


class Finto:
    def __init__(self, **risposte):
        self.risposte, self.chiamate = risposte, []

    def comando(self, nome, args=None, timeout=None):
        self.chiamate.append((nome, dict(args or {})))
        return self.risposte.get(nome, {})

    def nomi(self):
        return [c for c, _a in self.chiamate]


@pytest.fixture
def r4(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio2,radio3,radio4,mesh")


def _con(monkeypatch, **risposte):
    c = Finto(**risposte)
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    monkeypatch.setattr(T, "_punto_da", lambda a: ((float(a["lat"]), float(a["lng"])) if a.get("lat") is not None and a.get("lng") is not None
                                                   else ((46.48, 30.72) if a.get("luogo") else None)))
    return c


def _dati(r):
    assert r.get("exit_code") == 0, r
    return json.loads(r["output"])


def _run(**a):
    return T.RadioTool().run(dict(azione="totali", **a), {})


@pytest.mark.parametrize("a", [dict(tipo="meshtastic", luogo="Odessa"), dict(tipo="Meshtastic", luogo="Odessa", raggio_km=80),
                               dict(tipo="mesh", lat=46.48, lng=30.72), dict(tipo="nodi", luogo="Odessa")])
def test_totali_meshtastic_con_un_luogo_risponde_la_mappa_dei_nodi_con_la_nota(monkeypatch, r4, a):
    c = _con(monkeypatch, mesh_near=_mesh_near([_nodo(1), _nodo(2), _nodo(3, live=True)]), near_summary=ODESSA)
    d = _dati(_run(**a))
    assert c.nomi() == ["mesh_near"], c.nomi()  # il registro radio (near_summary) non viene letto
    assert d["nodi nel raggio"] == 3 and d["sentiti dal vivo"] == 1 and d["dalla mappa pubblica"] == 2
    assert list(d)[0] == "passato_da" and "insieme" in d["passato_da"] and "'da_dire'" in d["passato_da"]
    assert "conta solo i nodi sentiti in diretta" not in d["passato_da"]  # REVISORE #1851: era falso, near_summary legge il layer unito
    assert "READ ONLY" in d["leggi_cosi"]


def test_il_raggio_chiesto_arriva_alla_mappa(monkeypatch, r4):
    c = _con(monkeypatch, mesh_near=_mesh_near([_nodo(1)]))
    _dati(_run(tipo="meshtastic", luogo="Odessa", raggio_km=80))
    assert c.chiamate[0][0] == "mesh_near" and c.chiamate[0][1]["radius_km"] == 80.0, c.chiamate


def test_totali_meshtastic_senza_luogo_e_il_totale_del_mondo_di_osint_radio(monkeypatch, r4):
    c = _con(monkeypatch, get_sigint_totals=MONDO)
    d = _dati(_run(tipo="meshtastic"))
    assert c.nomi() == ["get_sigint_totals"] and "passato_da" not in d and d["ambito"] == "mondo"


def test_un_altro_tipo_con_un_luogo_resta_il_registro_radio(monkeypatch, r4):
    c = _con(monkeypatch, near_summary=ODESSA, mesh_near=_mesh_near([_nodo(1)]))
    d = _dati(_run(tipo="kiwisdr", luogo="Odessa"))
    assert c.nomi() == ["near_summary"] and "passato_da" not in d
    assert not any("meshtastic" in r.lower() or "ponte" in r for r in d["conteggi"]) and "Meshtastic row" not in d["leggi_cosi"]


def test_senza_radio4_totali_meshtastic_con_luogo_e_come_prima(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio2,radio3,mesh")
    c = _con(monkeypatch, near_summary=ODESSA, mesh_near=_mesh_near([_nodo(1)]))
    d = _dati(_run(tipo="meshtastic", luogo="Odessa"))
    assert c.nomi() == ["near_summary"] and d["conteggi"] == ["1. Nodi Meshtastic: 0 entro 50 km (su 9049 in tutto)"]
    assert "Meshtastic row" not in d["leggi_cosi"]


def test_totali_di_tutti_i_tipi_dice_che_il_numero_unisce_dal_vivo_e_mappa_senza_dividerli(monkeypatch, r4):
    c = _con(monkeypatch, near_summary=ODESSA)
    d = _dati(_run(luogo="Odessa"))
    assert c.nomi() == ["near_summary"]
    kiwi, mesh = d["conteggi"]
    assert kiwi == "1. Ricevitori KiwiSDR: 1 entro 50 km (su 842 in tutto)"
    assert mesh.startswith("2. Nodi Meshtastic: 0 entro 50 km (su 9049 in tutto)") and "dal vivo e della mappa pubblica insieme" in mesh
    assert "non dire 'nessun nodo'" not in mesh and "never 'no nodes here'" not in d["leggi_cosi"]  # uno 0 e' uno 0 del layer unito
    assert "adds the nodes heard live and those of the public node map in one number" in d["leggi_cosi"]
    assert "only the nodes heard live" not in d["leggi_cosi"]


def test_totali_di_tutti_i_tipi_senza_radio4_non_cambia(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio2,radio3")
    _con(monkeypatch, near_summary=ODESSA)
    d = _dati(_run(luogo="Odessa"))
    assert d["conteggi"][1] == "2. Nodi Meshtastic: 0 entro 50 km (su 9049 in tutto)" and "Meshtastic row" not in d["leggi_cosi"]


def test_la_nota_va_in_testa_anche_se_l_esito_e_tagliato_e_un_errore_resta_tale():
    tagliato = {"output": '{"nodi nel raggio": 9\n… TAGLIATO', "exit_code": 0}
    r = T._con_nota_da_mesh(tagliato)
    assert r["output"].startswith("passato_da: ") and r["output"].endswith(tagliato["output"]) and r["exit_code"] == 0
    errore = {"error": "osint_mesh: ShadowBroker non raggiungibile", "exit_code": 1}
    assert T._con_nota_da_mesh(errore) == errore


def test_il_luogo_che_non_si_risolve_resta_la_risposta_di_osint_mesh_senza_inventare(monkeypatch, r4):
    c = _con(monkeypatch, mesh_near=_mesh_near([_nodo(1)]))
    monkeypatch.setattr(T, "_punto_da", lambda a: None)
    r = _run(tipo="meshtastic", luogo="Mezzaselva")
    assert r["exit_code"] == 1 and "not found" in r["error"] and c.chiamate == []  # l'errore di osint_mesh, nessun conto inventato


def test_nessun_comando_che_scrive(monkeypatch, r4):
    c = _con(monkeypatch, mesh_near=_mesh_near([_nodo(1)]), near_summary=ODESSA, get_sigint_totals=MONDO)
    for a in (dict(tipo="meshtastic", luogo="Odessa"), dict(luogo="Odessa"), dict(tipo="meshtastic")):
        _run(**a)
    assert set(c.nomi()) <= {"mesh_near", "near_summary", "get_sigint_totals"}
