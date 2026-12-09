"""osint_segni (LOTTO 1b): pin e gruppi di pin dell'agente, solo con client finto (niente rete, niente invii).
I gruppi ricevono i punti con place_pin layer_id, mai inject_data; mai feed_url; togli_livello e cancella_zone sono RD:
senza scheda il client vero li rifiuta (terza serratura), il gestore lo dice senza ritentare."""
import json

import pytest

import src.sb_classi as sbc
from src import harness_v7 as v7
from src.agent_tools import shadowbroker_tools as T
from src.shadowbroker import schemi

PIN = {"id": "2835fae1-d8f", "layer_id": "", "lat": 46.48, "lng": 30.72, "label": "Odesa porto", "category": "maritime",
       "expires_at": None, "description": "x" * 300}
GRUPPO = {"id": "419bef9f-2e5", "name": "Porti", "visible": True, "feed_url": "", "pin_count": 3}


class ClienteFinto:
    def __init__(self, risposte=None, serratura=False):
        self.chiamate, self.risposte, self.serratura = [], dict(risposte or {}), serratura

    def comando(self, cmd, args=None, timeout=None):
        if self.serratura:
            sbc.controlla_comando(cmd)  # come il client vero
        self.chiamate.append((cmd, args))
        r = self.risposte.get(cmd)
        if isinstance(r, Exception):
            raise r
        if callable(r):
            return r(args)
        return r


@pytest.fixture
def segni(monkeypatch):
    def _fai(risposte=None, **k):
        c = ClienteFinto(risposte, **k)
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
        return c
    return _fai


async def _esegui(az, **a):
    return await T.SegniTool().execute(json.dumps({"azione": az, **a}), {})


def _dati(esito):
    assert esito.get("exit_code") == 0, esito
    return json.loads(esito["output"])


@pytest.mark.asyncio
async def test_segni_elenco_numerato_e_vuoto(segni):
    segni({"get_ai_pins": [PIN]})
    d = _dati(await _esegui("segni"))
    assert d["pin"] == [{"n": 1, "id": "2835fae1-d8f", "nome": "Odesa porto", "categoria": "maritime", "scade": "mai",
                         "dove": "46.480,30.720"}]
    assert "not the analysis zones" in d["come_leggere"] and "cancello il pin X?" in d["come_leggere"]
    assert v7.liste_json(json.dumps({"pin": d["pin"] * 2})) != []  # S2 legge la lista (nome + id)
    segni({"get_ai_pins": []})
    assert "No pins" in _dati(await _esegui("segni"))["nota"]


@pytest.mark.asyncio
async def test_segna_punti_tetto_e_scarti(segni):
    c = segni({"place_pin": lambda a: {**a, "id": f"p{a['lat']}", "label": a["label"], "category": a["category"]}})
    punti = [f"{40 + i},{10 + i}" for i in range(12)] + ["999,1", "abc"]
    d = _dati(await _esegui("segna", punti=punti, categoria="militare", ore=2, etichetta="base"))
    assert len(d["pin_messi"]) == 10 and [x[0] for x in c.chiamate] == ["place_pin"] * 10
    assert c.chiamate[0][1] == {"lat": 40.0, "lng": 10.0, "label": "base", "category": "custom", "source": "openclaw",
                                "ttl_hours": 2.0}
    perche = " ".join(s["perche"] for s in d["non_messi"])
    assert "out of range" in perche and "at most 10" in perche and "place not found" in perche


@pytest.mark.asyncio
async def test_segna_qui_usa_la_vista_e_mappa_chiusa(segni):
    vista = {"view": {"center": {"lat": 50.45, "lng": 30.52}, "bounds": [30, 50, 31, 51]}, "age_s": 2}
    c = segni({"get_view_state": vista, "place_pin": lambda a: {**a, "id": "q1"}})
    d = _dati(await _esegui("segna", luogo="qui"))
    assert c.chiamate[-1][1]["lat"] == 50.45 and d["pin_messi"][0]["nome"] == "qui"
    segni({"get_view_state": {"view": {}, "stale": True}})
    e = _dati(await _esegui("segna", luogo="qui"))
    assert e["pin_messi"] == [] and "never claim a pin" in e["nota"]


@pytest.mark.asyncio
async def test_togli_segno_id_sconosciuto(segni):
    c = segni({"delete_pin": True})
    assert _dati(await _esegui("togli_segno", nome="2835fae1-d8f"))["tolto"] == "2835fae1-d8f"
    assert c.chiamate == [("delete_pin", {"id": "2835fae1-d8f"})]
    segni({"delete_pin": RuntimeError("ShadowBroker 'delete_pin': pin 'zz' not found")})
    assert "No pin with id" in (await _esegui("togli_segno", nome="zz"))["error"]
    assert "Which pin" in (await _esegui("togli_segno"))["error"]


@pytest.mark.asyncio
async def test_livello_crea_con_punti_mai_feed_ne_inject(segni):
    c = segni({"get_layers": [], "create_layer": lambda a: {"id": "g1", "name": a["name"], "visible": True},
               "place_pin": lambda a: {**a, "id": "p1"}})
    d = _dati(await _esegui("livello", nome="Porti", punti=["46.48,30.72"], feed_url="http://x/feed", mostra=True))
    cmd = [x[0] for x in c.chiamate]
    assert cmd == ["get_layers", "create_layer", "place_pin"] and "inject_data" not in cmd
    assert "feed_url" not in c.chiamate[1][1] and c.chiamate[2][1]["layer_id"] == "g1"
    assert d["creato"] is True and d["gruppo"]["id"] == "g1" and len(d["pin_messi"]) == 1


@pytest.mark.asyncio
async def test_livello_esistente_cambia_solo_il_chiesto(segni):
    c = segni({"get_layers": [GRUPPO], "update_layer": lambda a: {**GRUPPO, "visible": a.get("visible", True)}})
    d = _dati(await _esegui("livello", nome="porti", mostra=False))
    assert c.chiamate[-1] == ("update_layer", {"layer_id": "419bef9f-2e5", "visible": False})
    assert d["cambiato"] == ["visible"] and d["gruppo"]["visibile"] is False
    c = segni({"get_layers": [GRUPPO]})
    d = _dati(await _esegui("livello", nome="Porti", mostra=True))
    assert [x[0] for x in c.chiamate] == ["get_layers"] and "cambiato" not in d and "creato" not in d
    assert "group name" in (await _esegui("livello"))["error"]


@pytest.mark.asyncio
async def test_aggiorna_dati_senza_feed_non_chiama(segni):
    c = segni({"get_layers": [GRUPPO]})
    d = _dati(await _esegui("aggiorna_dati", nome="Porti"))
    assert [x[0] for x in c.chiamate] == ["get_layers"] and "never propose or invent a URL" in d["nota"]
    c = segni({"get_layers": [{**GRUPPO, "feed_url": "https://f"}], "refresh_feed": {**GRUPPO, "pin_count": 7}})
    assert _dati(await _esegui("aggiorna_dati", nome="Porti"))["pin"] == 7
    assert c.chiamate[-1] == ("refresh_feed", {"layer_id": "419bef9f-2e5"})
    assert "No pin group" in (await _esegui("aggiorna_dati", nome="Navi"))["error"]


@pytest.mark.asyncio
@pytest.mark.parametrize("az,cmd", [("togli_livello", "delete_layer"), ("cancella_zone", "clear_analysis_zones")])
async def test_rd_senza_scheda_rifiutati_dal_client(segni, az, cmd):
    c = segni({"get_layers": [GRUPPO]}, serratura=True)
    e = await _esegui(az, nome="Porti")
    assert e["exit_code"] == 1 and "scheda di approvazione" in e["error"]
    assert cmd not in [x[0] for x in c.chiamate]


@pytest.mark.asyncio
async def test_rd_con_scheda(segni):
    c = segni({"get_layers": [GRUPPO], "delete_layer": {"layer_id": "419bef9f-2e5", "pins_removed": 3},
               "clear_analysis_zones": {"removed_count": 2}}, serratura=True)
    with sbc.con_approvazione_esatta(True):
        d = T.SegniTool().run({"azione": "togli_livello", "nome": "Porti"}, {})
        z = T.SegniTool().run({"azione": "cancella_zone"}, {})
    assert json.loads(d["output"])["pin_tolti"] == 3 and json.loads(z["output"])["zone_tolte"] == 2
    assert ("delete_layer", {"layer_id": "419bef9f-2e5"}) in c.chiamate


@pytest.mark.asyncio
async def test_azione_sconosciuta_e_tier(segni):
    segni({})
    assert "azione must be one of" in (await _esegui("vola"))["error"]
    segni({"get_ai_pins": RuntimeError("HTTP 403 command requires full access tier")})
    assert "full" in (await _esegui("segni"))["error"]


@pytest.mark.asyncio
async def test_mappa_cancella_zone_non_esiste_nessun_comando_e_indica_segni(segni):
    """U57: osint_mappa non ha 'togli tutto'; il modello lo chiama lo stesso. Nessun comando parte, l'esito indica la via giusta."""
    c = segni({})
    for az in ("cancella_zone", "togli_zone", "pulisci", "clear_zones"):
        esito = await T.MappaTool().execute(json.dumps({"azione": az}), {})
        assert "osint_segni" in esito["error"] and "written yes" in esito["error"] and "Nothing was removed" in esito["error"], az
    assert c.chiamate == []
    # cancella_nota (UNA zona per id) resta com'era; un'azione che non e' di rimozione dice ancora la lista
    assert "azione ammessa" in (await T.MappaTool().execute(json.dumps({"azione": "vola_via"}), {}))["error"]


def test_u57_quadrati_portano_a_segni_con_la_via_giusta():
    for frase in ("Togli tutti i quadrati dalla mappa", "cancella i quadrati", "rimuovi tutte le zone di analisi",
                  "svuota le zone dalla mappa", "togli le zone", "elimina i riquadri", "pulisci i quadrati che hai messo"):
        assert "osint_segni" in v7.nomi_4b(frase, fl={"segni"}), frase
    for frase in ("togli le zone rosse dalla lista", "cancella le zone dal foglio excel", "togli le note dal calendario"):
        assert "osint_segni" not in v7.nomi_4b(frase, fl={"segni"}), frase
    r = " ".join(v7.ricette_4b(["osint_segni"], fl={"segni"}))
    assert "osint_mappa azione='note' first to count them" in r and "written yes" in r


def test_schema_flag_e_lista_standard(monkeypatch):
    from src.tool_schemas import FUNCTION_TOOL_SCHEMAS
    nomi = [(s.get("function") or {}).get("name") for s in FUNCTION_TOOL_SCHEMAS]
    assert "osint_segni" not in nomi and "osint_luogo" in nomi  # scrive: solo dall'harness v7
    assert "segni" not in v7.PREDEFINITI.split(",")
    s = next(x for x in schemi.OSINT_TOOL_SCHEMAS if x["function"]["name"] == "osint_segni")
    enum = s["function"]["parameters"]["properties"]["azione"]["enum"]
    from src.tool_capabilities import _SB_AZIONI
    assert set(enum) == set(_SB_AZIONI["osint_segni"])  # ogni azione dello schema ha la sua classe
    assert "feed_url" not in json.dumps(s)
    for frase in ("segna qui", "quali posti mi avevi segnato sulla mappa?", "pulisci i quadrati che hai messo",
                  "togli il gruppo dei porti", "aggiungi alla mappa 50.45 30.52 e 46.48 30.72",
                  "dimmi che gruppi di segnaposto ho creato", "che gruppi ho?", "quali gruppi hai creato sulla mappa?",
                  # REVISORE #986: comandi di gruppo con un luogo restano segni
                  "crea un gruppo di segnaposto in Ucraina", "metti nel gruppo dei porti un pin a Odessa",
                  "aggiungi al gruppo porti un segnaposto a Odessa", "fammi un gruppo di pin a Kiev"):
        assert "osint_segni" in v7.nomi_4b(frase, fl={"segni"}), frase
        assert "osint_segni" not in v7.nomi_4b(frase, fl=set()), frase
    for frase in ("qual e' il pin del bancomat?", "segna sul calendario la riunione", "ciao", "che tempo fa a Roma?",
                  # REVISORE #944 (b): gruppi delle app di messaggi
                  "cancella quel gruppo whatsapp", "togli il gruppo telegram dei vicini", "che gruppi ho su whatsapp?",
                  "elimina il gruppo della chat di famiglia",
                  # REVISORE #965: gruppi armati / organizzazioni in un luogo = OSINT, non i nostri segnaposto
                  "quali gruppi ci sono a Kherson?", "che gruppi ci sono in Siria?",
                  "quali gruppi ci sono vicino a Gaza?", "che gruppi hai visto vicino a Kherson?"):
        assert "osint_segni" not in v7.nomi_4b(frase, fl={"segni"}), frase
