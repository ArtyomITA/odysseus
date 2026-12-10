"""T29 LOTTO 0, S3 (Fable, 8 dic): classi dei comandi del canale ShadowBroker e le tre serrature degli invii.

1) la tabella per azione nel cancello (tests/test_sb_cancello.py), 2) l'interruttore VERGILIUS_INVIO_ESTERNO (spento di serie),
3) la tabella CLASSE nel client, qui. Il client e' la rete sotto il cancello: un comando senza riga e' rifiutato, un comando
A/RD senza la scheda di approvazione esatta non arriva al canale. Un test per comando, con un canale finto che sa se e' stato
toccato."""
import ast
import asyncio
import threading
from pathlib import Path

import pytest

from src.sb_classi import (
    CLASSE,
    INVIO_ESTERNO,
    ComandoNonConsentito,
    approvazione_esatta_attiva,
    con_approvazione_esatta,
    controlla_comando,
    invio_esterno_acceso,
)
from src.shadowbroker.client import POST_DIRETTI_CONSENTITI, ShadowBrokerClient

# Tabella scritta a mano, indipendente dal codice: se qualcuno sposta un comando di classe, un test lo dice.
ATTESI = {
    "X": ["get_report", "get_slow_telemetry", "get_telemetry"],
    "A": ["cast_vote", "ensure_infonet_ready", "gt_rolling_freeze", "gt_rolling_label", "join_infonet_swarm",
          "osint_sweep", "poll_dms", "post_gate_message", "send_dm"],
    "RD": ["clear_analysis_zones", "delete_layer"],
    "R": ["add_watch", "clear_watches", "create_layer", "delete_analysis_zone", "delete_pin", "inject_data",
          "place_analysis_zone", "place_pin", "refresh_feed", "remove_watch", "sar_aoi_add", "sar_aoi_remove",
          "sar_focus_aoi", "sar_pin_from_anomaly", "sar_watch_anomaly", "show_satellite", "show_sentinel",
          "take_snapshot", "track_entity", "update_layer", "watch_area"],
    "L": ["aggregate", "brief_area", "channel_status", "clear_selection", "correlate_entity", "entities_near",
          "entity_expand", "find_cameras", "find_entity", "find_flights", "find_ships", "get_ai_pins",
          "get_correlations", "get_entity_profile", "get_entity_trail", "get_fetch_health", "get_layer_slice",
          "get_layers", "get_prediction_markets", "get_sigint_totals", "get_summary", "get_view_state", "gt_analyze",
          "gt_backtest", "gt_dossier", "gt_micro_rolling", "gt_risk_heatmap", "gt_rolling_backtest", "gt_top_alerts",
          "highlight", "infonet_status", "list_analysis_zones", "list_gates", "list_watches", "map_focus",
          "near_summary", "osint_lookup", "osint_tools", "read_gate_messages", "route_query", "route_report",
          "run_playbook", "sar_anomalies_near", "sar_anomalies_recent", "sar_aoi_list", "sar_coverage_for_aoi",
          "sar_pin_click", "sar_scene_search", "sar_status", "search_news", "search_telemetry", "select_entity",
          "radio_band_plan", "radio_networks_near", "radio_receivers_near", "radio_smeter", "set_layers", "show_article", "timemachine_config", "timemachine_list",
          "timemachine_playback", "tune_sdr", "what_changed",
          "open_camera", "map_photo", "mesh_near", "mesh_channels", "mesh_messages", "watch_alerts"],
}
# D7a/T42: comandi con la classe qui che stanno in rami di SB e non ancora nel backend vivo; vuotare dopo il riavvio
# (10 dic 02:28: SB 039c57d vivo dichiara tune_sdr e radio_networks_near: vuota)
# 10 dic 08:30: D7a camera (open_camera, map_photo) e T54 mesh (mesh_*) stanno nei rami sb-d7a-camera e sb-mesh, entrano al terzo riavvio:
# vuotare dopo (il test passa nei due stati, perche' sottrae quelli che il backend dichiara).
# 10 dic 09:20: D8 watch_alerts sta nel ramo sb-d8 (c279f25), entra al quarto riavvio: vuotare dopo anche questo.
IN_ARRIVO_DA_SB: frozenset = frozenset({"open_camera", "map_photo", "mesh_near", "mesh_channels", "mesh_messages",
                                        "watch_alerts"})
TUTTI = [(c, cl) for cl, nomi in ATTESI.items() for c in nomi]
SB_CANALE = Path("D:/assistenteeee/shadowbroker/backend/services/openclaw_channel.py")


@pytest.fixture(autouse=True)
def _interruttore_spento(monkeypatch):
    monkeypatch.delenv("VERGILIUS_INVIO_ESTERNO", raising=False)


def test_la_tabella_e_quella_attesa():
    assert {c: cl for c, cl in TUTTI} == dict(CLASSE)
    assert {cl: len(n) for cl, n in ATTESI.items()} == {"X": 3, "A": 9, "RD": 2, "R": 21, "L": 69}
    assert len(CLASSE) == 104 and len(set(c for c, _ in TUTTI)) == 104


def test_la_tabella_non_si_scrive():
    with pytest.raises(TypeError):
        CLASSE["send_dm"] = "L"  # type: ignore[index]


def test_i_vietati_del_client_sono_la_classe_x():
    from src.shadowbroker.client import COMANDI_VIETATI
    assert set(COMANDI_VIETATI) == set(ATTESI["X"])


def test_gli_invii_esterni_sono_tutti_classe_a():
    assert INVIO_ESTERNO == {"send_dm", "post_gate_message", "cast_vote", "join_infonet_swarm", "ensure_infonet_ready"}
    assert all(CLASSE[c] == "A" for c in INVIO_ESTERNO)


@pytest.mark.skipif(not SB_CANALE.exists(), reason="fork shadowbroker non presente")
def test_parita_con_i_comandi_che_il_canale_dichiara():
    """Se ShadowBroker aggiunge un comando, questo test diventa rosso finche' qualcuno non gli da una classe."""
    albero = ast.parse(SB_CANALE.read_text(encoding="utf-8"))
    dichiarati = set()
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id in ("READ_COMMANDS", "WRITE_COMMANDS", "VIEW_COMMANDS") for t in nodo.targets):
            dichiarati |= set(ast.literal_eval(nodo.value.args[0]))
    assert dichiarati, "nessun elenco di comandi trovato nel canale"
    attesi = set(CLASSE) - (IN_ARRIVO_DA_SB - dichiarati)  # quelli in arrivo contano appena il backend vivo li dichiara
    assert dichiarati == attesi, (sorted(dichiarati - attesi), sorted(attesi - dichiarati))


# ── controlla_comando, un test per comando ───────────────────────────────

@pytest.mark.parametrize("cmd,classe", [(c, cl) for c, cl in TUTTI if cl in ("L", "R")])
def test_lettura_e_scrittura_reversibile_partono_senza_scheda(cmd, classe):
    controlla_comando(cmd)  # non alza


@pytest.mark.parametrize("cmd,classe", [(c, cl) for c, cl in TUTTI if cl in ("A", "RD")])
def test_a_e_rd_senza_scheda_sono_rifiutati(cmd, classe):
    with pytest.raises(ComandoNonConsentito, match="scheda di approvazione esatta"):
        controlla_comando(cmd)
    with con_approvazione_esatta(False):
        with pytest.raises(ComandoNonConsentito, match="scheda di approvazione esatta"):
            controlla_comando(cmd)


@pytest.mark.parametrize("cmd,classe", [(c, cl) for c, cl in TUTTI if cl in ("A", "RD") and c not in INVIO_ESTERNO])
def test_a_e_rd_non_di_invio_partono_con_la_scheda(cmd, classe):
    with con_approvazione_esatta(True):
        controlla_comando(cmd)


@pytest.mark.parametrize("cmd", sorted(INVIO_ESTERNO))
def test_gli_invii_con_la_scheda_ma_a_interruttore_spento_sono_rifiutati(cmd, monkeypatch):
    with con_approvazione_esatta(True):
        with pytest.raises(ComandoNonConsentito, match="VERGILIUS_INVIO_ESTERNO"):
            controlla_comando(cmd)
        monkeypatch.setenv("VERGILIUS_INVIO_ESTERNO", "1")
        controlla_comando(cmd)  # scheda + interruttore: parte
    with pytest.raises(ComandoNonConsentito, match="scheda"):  # l'interruttore da solo non basta
        controlla_comando(cmd)


@pytest.mark.parametrize("valore", ["", "0", "no", "off", "false", "  ", "2"])
def test_l_interruttore_si_accende_solo_con_valori_chiari(valore, monkeypatch):
    monkeypatch.setenv("VERGILIUS_INVIO_ESTERNO", valore)
    assert invio_esterno_acceso() is False


@pytest.mark.parametrize("valore", ["1", "true", "YES", " on "])
def test_l_interruttore_acceso(valore, monkeypatch):
    monkeypatch.setenv("VERGILIUS_INVIO_ESTERNO", valore)
    assert invio_esterno_acceso() is True


@pytest.mark.parametrize("cmd", ATTESI["X"])
def test_i_vietati_restano_vietati_anche_con_scheda_e_interruttore(cmd, monkeypatch):
    monkeypatch.setenv("VERGILIUS_INVIO_ESTERNO", "1")
    with con_approvazione_esatta(True):
        with pytest.raises(ComandoNonConsentito, match="milioni di token"):
            controlla_comando(cmd)


@pytest.mark.parametrize("cmd", ["", None, "send_dm2", "sendDM", "get_everything", "../send_dm", 7, ["send_dm"]])
def test_un_comando_senza_riga_e_rifiutato(cmd):
    with con_approvazione_esatta(True):
        with pytest.raises(ComandoNonConsentito, match="non e' nella tabella"):
            controlla_comando(cmd)


def test_maiuscole_e_spazi_non_aggirano_la_tabella():
    with pytest.raises(ComandoNonConsentito, match="scheda"):
        controlla_comando("  SEND_DM ")
    controlla_comando(" Find_Flights ")


# ── la scheda e' un'etichetta del turno, non si perde ne' si eredita ─────

def test_la_scheda_vale_solo_dentro_il_blocco():
    assert approvazione_esatta_attiva() is False
    with con_approvazione_esatta(True):
        assert approvazione_esatta_attiva() is True
        with con_approvazione_esatta(False):
            assert approvazione_esatta_attiva() is False
        assert approvazione_esatta_attiva() is True
    assert approvazione_esatta_attiva() is False


def test_la_scheda_si_toglie_anche_se_il_blocco_fallisce():
    with pytest.raises(RuntimeError):
        with con_approvazione_esatta(True):
            raise RuntimeError("boom")
    assert approvazione_esatta_attiva() is False


def test_la_scheda_passa_a_asyncio_to_thread_ma_non_a_un_thread_qualunque():
    """I gestori ShadowBroker girano in asyncio.to_thread (copia il contesto): vedono la scheda. Un thread lanciato a mano
    non la eredita: niente scorciatoie."""
    async def dentro():
        with con_approvazione_esatta(True):
            return await asyncio.to_thread(approvazione_esatta_attiva)

    assert asyncio.run(dentro()) is True

    visto = []
    with con_approvazione_esatta(True):
        t = threading.Thread(target=lambda: visto.append(approvazione_esatta_attiva()))
        t.start()
        t.join()
    assert visto == [False]


# ── il client vero, con il trasporto finto: A/RD senza scheda non toccano il canale ─────

class Trasporto:
    def __init__(self):
        self.chiamate = []

    def post(self, cliente, percorso, corpo, timeout, metodo="POST"):
        self.chiamate.append((percorso, corpo))
        return {"result": {"ok": True, "data": {"fatto": True}}, "results": [{"result": {"ok": True, "data": 1}}]}


@pytest.fixture
def canale(monkeypatch):
    t = Trasporto()
    monkeypatch.setattr(ShadowBrokerClient, "_post", lambda self, p, c, to, metodo="POST": t.post(self, p, c, to, metodo))
    monkeypatch.setattr("src.shadowbroker.client.urllib.request.urlopen",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("canale rapido toccato")))
    return t


def test_il_client_lascia_passare_le_letture_e_le_scritture_reversibili(canale):
    c = ShadowBrokerClient("http://127.0.0.1:9")
    assert c.comando("find_flights", {"q": "x"}) == {"fatto": True}
    assert c.comando("place_pin", {"lat": 1, "lng": 2}) == {"fatto": True}
    assert [p for p, _ in canale.chiamate] == ["/api/ai/channel/command"] * 2


@pytest.mark.parametrize("cmd", sorted(c for c, cl in TUTTI if cl in ("A", "RD")))
def test_il_client_non_manda_un_a_o_rd_senza_scheda(cmd, canale):
    c = ShadowBrokerClient("http://127.0.0.1:9")
    with pytest.raises(ComandoNonConsentito):
        c.comando(cmd, {"testo": "ciao"})
    with pytest.raises(ComandoNonConsentito):
        c.comando_rapido(cmd, {"testo": "ciao"})
    with pytest.raises(ComandoNonConsentito):
        c.batch([{"cmd": "find_flights", "args": {}}, {"cmd": cmd, "args": {}}])
    assert canale.chiamate == []  # il canale non e' stato toccato, nemmeno dalla prima del batch


def test_il_client_manda_un_a_con_scheda_ma_un_invio_solo_con_l_interruttore(canale, monkeypatch):
    c = ShadowBrokerClient("http://127.0.0.1:9")
    with con_approvazione_esatta(True):
        assert c.comando("poll_dms", {}) == {"fatto": True}  # A di sola lettura privata: basta la scheda
        with pytest.raises(ComandoNonConsentito, match="spenti"):
            c.comando("send_dm", {"to": "!abc", "text": "ciao"})
        assert len(canale.chiamate) == 1
        monkeypatch.setenv("VERGILIUS_INVIO_ESTERNO", "1")
        assert c.comando("send_dm", {"to": "!abc", "text": "ciao"}) == {"fatto": True}
    assert canale.chiamate[-1] == ("/api/ai/channel/command", {"cmd": "send_dm", "args": {"to": "!abc", "text": "ciao"}})


def test_il_client_rifiuta_un_comando_che_non_conosce(canale):
    c = ShadowBrokerClient("http://127.0.0.1:9")
    with con_approvazione_esatta(True):
        with pytest.raises(ComandoNonConsentito, match="non e' nella tabella"):
            c.comando("send_dm_v2", {})
        with pytest.raises(ComandoNonConsentito):
            c.batch([{"cmd": "find_flights"}, {"cmd": "comando_nuovo"}])
    assert canale.chiamate == []


def test_il_batch_di_sole_letture_passa(canale):
    c = ShadowBrokerClient("http://127.0.0.1:9")
    assert c.batch([{"cmd": "find_flights", "args": {}}, {"cmd": "get_summary", "args": {}}]) == [1]
    assert canale.chiamate[0][0] == "/api/ai/channel/batch"


def test_i_vietati_danno_ancora_il_loro_messaggio(canale):
    c = ShadowBrokerClient("http://127.0.0.1:9")
    with pytest.raises(ValueError, match="milioni di token"):
        c.comando("get_telemetry")
    with pytest.raises(ValueError, match="bloccato nel batch"):
        c.batch([{"cmd": "get_report"}])


def test_il_canale_rapido_lascia_passare_una_lettura(monkeypatch):
    import io
    import json
    visti = []

    class Risposta(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(req, timeout=None):
        visti.append(json.loads(req.data.decode("utf-8"))["cmd"])
        return Risposta(json.dumps({"result": {"ok": True, "data": {"x": 1}}}).encode("utf-8"))

    monkeypatch.setattr("src.shadowbroker.client.urllib.request.urlopen", urlopen)
    c = ShadowBrokerClient("http://127.0.0.1:9")
    assert c.comando_rapido("map_focus", {"lat": 1, "lng": 2}) == {"x": 1}
    assert visti == ["map_focus"]


# ── i POST diretti: solo quelli in elenco, altrimenti scavalcherebbero la tabella ─────

def test_i_post_diretti_sono_solo_quelli_in_elenco(canale):
    assert set(POST_DIRETTI_CONSENTITI) == {"/api/satellites/overflights"}
    c = ShadowBrokerClient("http://127.0.0.1:9")
    assert c.http_post("/api/satellites/overflights", {"lat": 1}) == {"result": {"ok": True, "data": {"fatto": True}},
                                                                      "results": [{"result": {"ok": True, "data": 1}}]}
    for percorso in ("/api/ai/channel/command", "/api/ai/channel/batch", "/api/mesh/send", "/api/ai/layer-overrides",
                     "/api/satellites/overflights/../../mesh/send"):
        with pytest.raises(ComandoNonConsentito, match="POST diretto"):
            c.http_post(percorso, {"cmd": "send_dm", "args": {}})
    assert [p for p, _ in canale.chiamate] == ["/api/satellites/overflights"]
