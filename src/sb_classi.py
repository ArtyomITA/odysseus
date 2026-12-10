"""Classi dei comandi del canale ShadowBroker, per il client e per il cancello (8 dic, T29 LOTTO 0, S3 di Fable).

Foglia: non importa niente del resto di Odysseus, cosi' la importano sia `shadowbroker/client.py` (terza serratura) sia
`tool_capabilities.py` (cancello) e `tool_execution.py` (approvazione esatta) senza giri.

Classi (una riga per ognuno dei 96 comandi che il canale dichiara in `openclaw_channel.py`):
  L   lettura o vista: parte da sola.
  R   scrittura reversibile sul cruscotto o sulle sorveglianze (segna, livello, zona, watch): parte da sola solo per le azioni
      che lo strumento elenca una per una; non e' mai "lo strumento intero".
  RD  scrittura che cancella: approvazione esatta, senza interruttore.
  A   effetto verso l'esterno o scrittura su disco di cui l'utente deve rispondere: approvazione ESATTA, cioe' la scheda
      sigillata lato server e valida una volta (`ExactToolApproval`). Niente "si'" letto con una regex.
  X   vietati: restituiscono milioni di token (stessa lista di `COMANDI_VIETATI`).

Tre serrature per gli invii (Fable, S3): la tabella delle azioni nel cancello, l'interruttore `VERGILIUS_INVIO_ESTERNO`
(spento di serie) e questa tabella nel client. Un comando che qui non ha riga e' rifiutato: il client e' la rete sotto, non il
solo cancello.
"""
from __future__ import annotations

import contextlib
import contextvars
import os
from types import MappingProxyType

L, R, RD, A, X = "L", "R", "RD", "A", "X"

CLASSE = MappingProxyType({
    # X vietati dal client (dump enormi)
    "get_telemetry": "X",
    "get_slow_telemetry": "X",
    "get_report": "X",
    # A bozza e approvazione esatta (invii e azioni con effetto verso l'esterno)
    "gt_rolling_freeze": "A",
    "gt_rolling_label": "A",
    "poll_dms": "A",
    "osint_sweep": "A",
    "ensure_infonet_ready": "A",
    "join_infonet_swarm": "A",
    "post_gate_message": "A",
    "cast_vote": "A",
    "send_dm": "A",
    # RD scritture che cancellano: approvazione esatta, senza interruttore
    "delete_layer": "RD",
    "clear_analysis_zones": "RD",
    # R scritture reversibili sul cruscotto o sulle sorveglianze: partono da sole
    "place_pin": "R",
    "inject_data": "R",
    "take_snapshot": "R",
    "delete_pin": "R",
    "create_layer": "R",
    "update_layer": "R",
    "refresh_feed": "R",
    "add_watch": "R",
    "track_entity": "R",
    "watch_area": "R",
    "remove_watch": "R",
    "clear_watches": "R",
    "show_satellite": "R",
    "show_sentinel": "R",
    "sar_aoi_add": "R",
    "sar_aoi_remove": "R",
    "sar_pin_from_anomaly": "R",
    "sar_watch_anomaly": "R",
    "sar_focus_aoi": "R",
    "place_analysis_zone": "R",
    "delete_analysis_zone": "R",
    # L letture e viste (timemachine_playback e i 6 VIEW contano come L)
    "get_summary": "L",
    "get_fetch_health": "L",
    "get_layer_slice": "L",
    "find_flights": "L",
    "find_ships": "L",
    "find_entity": "L",
    "correlate_entity": "L",
    "get_entity_trail": "L",
    "get_entity_profile": "L",
    "brief_area": "L",
    "what_changed": "L",
    "search_telemetry": "L",
    "search_news": "L",
    "entities_near": "L",
    "find_cameras": "L",
    "near_summary": "L",
    "aggregate": "L",
    "get_sigint_totals": "L",
    "get_prediction_markets": "L",
    "get_ai_pins": "L",
    "get_correlations": "L",
    "channel_status": "L",
    "list_watches": "L",
    "timemachine_list": "L",
    "timemachine_config": "L",
    "get_layers": "L",
    "get_view_state": "L",
    "sar_status": "L",
    "sar_anomalies_recent": "L",
    "sar_anomalies_near": "L",
    "sar_scene_search": "L",
    "sar_coverage_for_aoi": "L",
    "sar_aoi_list": "L",
    "sar_pin_click": "L",
    "list_analysis_zones": "L",
    "osint_lookup": "L",
    "osint_tools": "L",
    "route_report": "L",
    "entity_expand": "L",
    "route_query": "L",
    "run_playbook": "L",
    "gt_risk_heatmap": "L",
    "gt_dossier": "L",
    "gt_analyze": "L",
    "gt_backtest": "L",
    "gt_rolling_backtest": "L",
    "gt_micro_rolling": "L",
    "gt_top_alerts": "L",
    "infonet_status": "L",
    "list_gates": "L",
    "read_gate_messages": "L",
    "timemachine_playback": "L",
    "map_focus": "L",
    "set_layers": "L",
    "highlight": "L",
    "show_article": "L",
    "select_entity": "L",
    "clear_selection": "L",
    # radio (SB tappa 1): solo ricezione, nessuna trasmissione, nessuna connessione aperta
    "radio_receivers_near": "L",
    # radio_band_plan: file di dati locale, nessuna rete; ogni voce dice se la rete e' pubblica o privata (Adrian 9 dic 20:20: nessun rifiuto)
    "radio_band_plan": "L",
    # radio_smeter: UNA lettura di 2 secondi dal ricevitore pubblico di un volontario, solo ascolto. Come aprire una pagina web
    # (osint_web e' L): classe L per decisione del LEAD (#1085), cosi' chi e' in emergenza non trova una scheda a ogni lettura.
    # Il freno sta nel codice di SB, valido per ogni chiamante: 1 alla volta, 20 s fra due, 120 s sullo stesso ricevitore,
    # 20 all'ora, solo ricevitori pubblici (CONTRATTI-COMANDI sez. 13.3, test d9a49a6). Dal 9 dic 20:20 niente rifiuto per polizia e
    # soccorso: solo ricezione, la rete privata si dice nell'esito e l'ascolto e' a responsabilita' dell'utente.
    "radio_smeter": "L",
    # radio_networks_near (T42): le reti radio di una zona da fonti aperte (OpenStreetMap, RadioID), una richiesta alla volta
    # per fonte con cache e freno di 60 s dopo un errore. Solo lettura, nessun ricevitore aperto, nessuna trasmissione.
    "radio_networks_near": "L",
    # tune_sdr (D7a): seleziona un ricevitore pubblico nel pannello SDR TRACKER e prepara la sintonia; non apre finestre e non
    # ascolta (l'ascolto parte dal clic TUNE IN dell'utente, consenso KiwiSDR compreso). Vista del cruscotto, come map_focus.
    "tune_sdr": "L",
    # D7a camera/foto (SB sb-d7a-camera): open_camera apre la scheda di una camera sul cruscotto, map_photo scatta la vista della
    # mappa: viste del cruscotto, come map_focus. Il modello le usera' solo col lato Odysseus di D7a (quarto riavvio).
    "open_camera": "L",
    "map_photo": "L",
    # T54 mesh, SOLA LETTURA (SB sb-mesh, contratto sez. 18): nodi, canali e messaggi gia' arrivati dalla mesh Meshtastic. Mai invio.
    "mesh_near": "L",
    "mesh_channels": "L",
    "mesh_messages": "L",
    # D8 watch_alerts (SB sb-d8, contratto sez. 19): gli avvisi gia' scattati dalle zone/oggetti sorvegliati, dal piu' vecchio al piu'
    # nuovo, con cursore (since) per non rileggere; solo lettura, non crea ne' toglie sorveglianze.
    "watch_alerts": "L",
})

# I comandi che mandano qualcosa a terzi o entrano in una rete: oltre alla scheda serve l'interruttore, spento di serie.
# ensure_infonet_ready e join_infonet_swarm aprono il collegamento alla rete Infonet e avviano il nodo (effetto sul mondo).
INVIO_ESTERNO = frozenset({"send_dm", "post_gate_message", "cast_vote", "join_infonet_swarm", "ensure_infonet_ready"})

_APPROVAZIONE = contextvars.ContextVar("sb_approvazione_esatta", default=False)


class ComandoNonConsentito(RuntimeError):
    """Il comando non ha riga nella tabella, o la sua classe chiede qualcosa che manca (approvazione, interruttore)."""


def invio_esterno_acceso() -> bool:
    """Interruttore degli invii. Spento di serie: lo accende solo l'ambiente, mai il modello."""
    return os.environ.get("VERGILIUS_INVIO_ESTERNO", "").strip().lower() in ("1", "true", "yes", "on")


@contextlib.contextmanager
def con_approvazione_esatta(valida: bool):
    """Dentro il blocco l'esecuzione e' quella di una scheda approvata e sigillata (la mette tool_execution)."""
    token = _APPROVAZIONE.set(bool(valida))
    try:
        yield
    finally:
        _APPROVAZIONE.reset(token)


def approvazione_esatta_attiva() -> bool:
    return _APPROVAZIONE.get()


def controlla_comando(cmd: str) -> None:
    """Terza serratura: alza ComandoNonConsentito se il comando non puo' partire adesso. Non fa rete, non legge segreti."""
    nome = str(cmd or "").strip().lower()
    classe = CLASSE.get(nome)
    if classe is None:
        raise ComandoNonConsentito(
            f"comando '{cmd}' rifiutato: non e' nella tabella delle classi (un comando nuovo va classificato prima)")
    if classe == X:
        raise ComandoNonConsentito(f"comando '{cmd}' bloccato: restituisce milioni di token")
    if classe in (A, RD) and not _APPROVAZIONE.get():
        raise ComandoNonConsentito(
            f"comando '{cmd}' rifiutato: serve la scheda di approvazione esatta, e qui non c'e'. Nessun invio.")
    if nome in INVIO_ESTERNO and not invio_esterno_acceso():
        raise ComandoNonConsentito(
            f"comando '{cmd}' rifiutato: gli invii verso l'esterno sono spenti (VERGILIUS_INVIO_ESTERNO). Nessun invio.")
