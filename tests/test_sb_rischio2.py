"""LOTTO 1c, rischio2 (9 dic): osint_rischio mappa, affidabilita, congela, etichetta.

Nessuna rete e nessun ShadowBroker: il canale e' un finto che registra i comandi. Si difende:
  * mappa chiede SEMPRE top e compact, taglia da solo (il canale non ancora riavviato manda 500 regioni) e dice come leggerla;
  * affidabilita' fa tre comandi di lettura e se uno manca gli altri escono lo stesso;
  * congela ed etichetta scrivono: nessun `force`, settimana solo come '2026-W50', giudizio solo tra tre valori;
  * il cancello vede congela/etichetta come classe A, e legge `azione` come il gestore.
"""
import json

import pytest

from src.agent_tools import shadowbroker_tools as T
from src.sb_classi import ComandoNonConsentito, con_approvazione_esatta, controlla_comando
from src.tool_capabilities import (
    ToolEffect, ToolRunSecurityContext, capabilities_for_action, classe_azione_sb,
)


class Finto:
    def __init__(self, risposte=None, errori=None):
        self.risposte = risposte or {}
        self.errori = errori or {}
        self.chiamate = []

    def comando(self, nome, args=None, timeout=None):
        self.chiamate.append((nome, dict(args or {})))
        if nome in self.errori:
            raise self.errori[nome]
        return self.risposte[nome]


def _feature(regione, rischio, lat=10.0, lng=20.0):
    return {"type": "Feature", "properties": {"region": regione, "risk": rischio, "conflict": 0.4, "unrest": 0.3,
                                              "financial": 0.15, "contagion": 0.0},
            "geometry": {"type": "Point", "coordinates": [lng, lat]}}


def _con(monkeypatch, finto):
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: finto)
    return finto


def _dati(r):
    assert r.get("exit_code") == 0, r
    return json.loads(r["output"])


# ── mappa ────────────────────────────────────────────────────────────────

def test_mappa_chiede_top_e_compact_e_taglia_il_geojson_intero(monkeypatch):
    intero = {"enabled": True, "heatmap": {"type": "FeatureCollection",
                                          "features": [_feature(f"{i}.00,{i}.00", 0.15 + i / 1000) for i in range(40)]}}
    c = _con(monkeypatch, Finto({"gt_risk_heatmap": intero}))
    d = _dati(T.RischioTool().run({"azione": "mappa", "quante": 7}, {}))
    assert c.chiamate == [("gt_risk_heatmap", {"top": 7, "compact": True})]
    assert d["mostrate"] == 7 and d["su_totale"] == 40 and len(d["regioni"]) == 7
    assert d["regioni"][0].startswith("[1] 39.00,39.00") and "rischio 0.189" in d["regioni"][0]  # il piu' alto per primo
    assert "not the probability" in d["leggi_cosi"] and "never guess a country" in d["leggi_cosi"]
    assert len(json.dumps(d)) < 4000


def test_mappa_legge_anche_i_dizionari_compatti_del_canale_nuovo(monkeypatch):
    compatto = {"enabled": True, "heatmap": {"type": "FeatureCollection", "shown": 2, "of": 500, "features": [
        {"region": "35.69,51.39", "risk": 0.31, "conflict": 0.4, "unrest": 0.3, "financial": 0.15, "contagion": 0.0,
         "lat": 35.69, "lng": 51.39},
        {"region": "global", "risk": 0.2961, "conflict": 0.35, "unrest": 0.33, "financial": 0.15, "contagion": 0.15}]}}
    _con(monkeypatch, Finto({"gt_risk_heatmap": compatto}))
    d = _dati(T.RischioTool().run({"azione": "mappa"}, {}))
    assert d["su_totale"] == 500 and d["mostrate"] == 2
    assert "lat 35.69, lng 51.39" in d["regioni"][0] and "conflitto 0.4" in d["regioni"][0]
    assert "lat" not in d["regioni"][1]  # "global" non e' un punto


@pytest.mark.parametrize("quante,atteso", [(None, 10), (0, 1), (500, 30), ("cinque", 10), (3.9, 3)])
def test_mappa_quante_ha_un_tetto(monkeypatch, quante, atteso):
    c = _con(monkeypatch, Finto({"gt_risk_heatmap": {"enabled": True, "heatmap": {"features": []}}}))
    T.RischioTool().run({"azione": "mappa", "quante": quante}, {})
    assert c.chiamate[0][1] == {"top": atteso, "compact": True}


def test_mappa_motore_spento_non_inventa_punteggi(monkeypatch):
    _con(monkeypatch, Finto({"gt_risk_heatmap": {"enabled": False, "features": [], "clusters": []}}))
    d = _dati(T.RischioTool().run({"azione": "mappa"}, {}))
    assert d["motore"] == "spento" and "regioni" not in d and "give no scores" in d["leggi_cosi"]


# ── affidabilita' ────────────────────────────────────────────────────────

RISPOSTE_AFF = {
    "gt_backtest": {"total_cases": 82, "correct": 82, "wilson_lower_95": 0.9552, "alert_threshold": 0.26, "enabled": True},
    "gt_rolling_backtest": {"weeks_stored": 2, "weeks_scorable": 0, "min_labeled_per_week": 5, "target_confidence": 0.8,
                            "meets_target": False, "accuracy_series": [], "latest": {"week_id": "2026-W49", "labeled": 0,
                                                                                      "pending": 500, "alerted": 8,
                                                                                      "total_regions": 500}},
    "gt_micro_rolling": {"as_of": "2026-12-08", "days_stored": 3, "regions_tracked": 1927, "alerted_3d_count": 10,
                         "ignition_count": 1, "alert_threshold": 0.26, "ignition_delta": 0.1,
                         "top_regions": [{"region": "37.57,126.98", "risk_3d_avg": 0.2821, "risk_delta": 0.2641}]},
}


def test_affidabilita_tre_letture_e_avvisa_che_non_e_una_previsione(monkeypatch):
    c = _con(monkeypatch, Finto(RISPOSTE_AFF))
    d = _dati(T.RischioTool().run({"azione": "affidabilita"}, {}))
    assert [n for n, _a in c.chiamate] == ["gt_backtest", "gt_rolling_backtest", "gt_micro_rolling"]
    assert dict(c.chiamate)["gt_rolling_backtest"] == {"compact": True}
    assert d["prova_storica"]["casi"] == 82 and d["esito_settimanale"]["settimane_valutabili"] == 0
    assert d["ultimi_3_giorni"]["prime_regioni"][0].startswith("[1] 37.57,126.98")
    assert "NOT how well it predicts" in d["leggi_cosi"] and "no accuracy yet" in d["leggi_cosi"]
    assert "non_disponibile" not in d


def test_affidabilita_un_comando_che_manca_non_toglie_gli_altri(monkeypatch):
    _con(monkeypatch, Finto(RISPOSTE_AFF, errori={"gt_micro_rolling": RuntimeError("HTTP 500 boom")}))
    d = _dati(T.RischioTool().run({"azione": "affidabilita"}, {}))
    assert "prova_storica" in d and "esito_settimanale" in d and "ultimi_3_giorni" not in d
    assert "gt_micro_rolling" in d["non_disponibile"][0]


def test_affidabilita_la_serratura_del_client_non_diventa_un_buco(monkeypatch):
    _con(monkeypatch, Finto(RISPOSTE_AFF, errori={"gt_backtest": ComandoNonConsentito("no")}))
    with pytest.raises(ComandoNonConsentito):
        T.RischioTool().run({"azione": "affidabilita"}, {})


# ── congela / etichetta ──────────────────────────────────────────────────

def test_congela_senza_force_e_con_la_settimana_giusta(monkeypatch):
    c = _con(monkeypatch, Finto({"gt_rolling_freeze": {"week_id": "2026-W50", "created": True, "region_count": 500,
                                                      "alert_count": 8, "score": {"labeled": 0, "pending": 500}}}))
    d = _dati(T.RischioTool().run({"azione": "congela", "settimana": " 2026-w50 ", "force": True}, {}))
    assert c.chiamate == [("gt_rolling_freeze", {"compact": True, "week_id": "2026-W50"})]  # force non passa mai
    assert d["settimana"] == "2026-W50" and d["creata_adesso"] is True and "already frozen" in d["leggi_cosi"]


@pytest.mark.parametrize("brutta", ["../../x", "2026-W5", "W50", "2026-W50.json", "2026-W50\n2026-W51", "ieri", 5])
def test_la_settimana_brutta_non_arriva_al_canale(monkeypatch, brutta):
    c = _con(monkeypatch, Finto())
    for azione, extra in (("congela", {}), ("etichetta", {"regione": "1,2", "giudizio": "innocuo"})):
        r = T.RischioTool().run({"azione": azione, "settimana": brutta, **extra}, {})
        assert r["exit_code"] == 1 and "2026-W50" in r["error"]
    assert c.chiamate == []


def test_etichetta_traduce_il_giudizio_e_taglia_la_nota(monkeypatch):
    c = _con(monkeypatch, Finto({"gt_rolling_label": {"updated": 1, "skipped": []}}))
    d = _dati(T.RischioTool().run({"azione": "etichetta", "settimana": "2026-W49", "regione": " 35.69,51.39 ",
                                   "giudizio": "Falso allarme", "note": "x" * 500}, {}))
    nome, args = c.chiamate[0]
    assert nome == "gt_rolling_label"
    assert args["week_id"] == "2026-W49" and args["region"] == "35.69,51.39" and args["label"] == "false_alarm"
    assert len(args["notes"]) == 200 and "force" not in args
    assert d["aggiornate"] == 1 and d["giudizio"] == "false_alarm"


@pytest.mark.parametrize("extra", [
    {}, {"regione": "1,2"}, {"giudizio": "innocuo"}, {"regione": "1,2", "giudizio": "pending"},
    {"regione": "1,2", "giudizio": "boh"}, {"regione": "", "giudizio": "innocuo"},
])
def test_etichetta_incompleta_non_scrive(monkeypatch, extra):
    c = _con(monkeypatch, Finto())
    r = T.RischioTool().run({"azione": "etichetta", "settimana": "2026-W49", **extra}, {})
    assert r["exit_code"] == 1 and c.chiamate == []


def test_senza_scheda_il_client_vero_rifiuta_congela_e_etichetta():
    # classe A nella tabella del client: senza la scheda approvata non parte; le letture partono da sole
    for cmd in ("gt_rolling_freeze", "gt_rolling_label"):
        with pytest.raises(ComandoNonConsentito):
            controlla_comando(cmd)
        with con_approvazione_esatta(True):
            controlla_comando(cmd)  # con la scheda sigillata passa (non e' un invio verso l'esterno)
    for cmd in ("gt_risk_heatmap", "gt_backtest", "gt_rolling_backtest", "gt_micro_rolling"):
        controlla_comando(cmd)


def test_gli_alias_non_scrivono(monkeypatch):
    # il cancello guarda il valore ESATTO: nessun sinonimo di congela/etichetta deve arrivare ai comandi di scrittura
    c = _con(monkeypatch, Finto({"gt_top_alerts": []}))
    for alias in ("freeze", "congelare", "label", "etichettare", "salva", "congela_settimana"):
        T.RischioTool().run({"azione": alias}, {})
    assert {n for n, _a in c.chiamate} == {"gt_top_alerts"}


# ── il cancello ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("azione,classe", [("congela", "A"), ("etichetta", "A"), (" Congela ", "A"), ("ETICHETTA", "A"),
                                           ("mappa", None), ("affidabilita", None), ("classifica", None),
                                           ("dossier", None), ("ricalcola", None), ("freeze", None)])
def test_classe_dell_azione_di_rischio(azione, classe):
    assert classe_azione_sb("osint_rischio", json.dumps({"azione": azione})) == classe


@pytest.mark.parametrize("contenuto", [None, "", "congela", "[1]", "{", '{"azione": null}', '{"azione": 5}',
                                       '{"azione": ["congela"]}', "{}", '{"azione": "congela"} dopo'])
def test_il_gestore_non_scrive_dove_il_cancello_non_vede(monkeypatch, contenuto):
    """Parita': se il cancello non legge 'congela'/'etichetta' da quel contenuto, il gestore non deve leggerlo nemmeno lui."""
    c = _con(monkeypatch, Finto({"gt_top_alerts": []}))
    a = T._args(contenuto)
    scrive = str(a.get("azione") or "").strip().lower() in ("congela", "etichetta")
    if classe_azione_sb("osint_rischio", contenuto) != "A":
        assert not scrive, contenuto
        T.RischioTool().run(a, {})
        assert not {n for n, _a in c.chiamate} & {"gt_rolling_freeze", "gt_rolling_label"}


def test_congela_chiede_la_scheda_anche_con_il_varco_aperto_e_mappa_no(monkeypatch):
    monkeypatch.setattr("src.tool_capabilities.TOOL_APPROVAL_GATE_ENABLED", True)
    for ctx in (ToolRunSecurityContext(), ToolRunSecurityContext(external_untrusted_context_seen=True)):
        for azione in ("congela", "etichetta"):
            d = ctx.decision_for("osint_rischio", json.dumps({"azione": azione}))
            assert d.allowed is False and d.irreversibile
        for azione in ("mappa", "affidabilita", "classifica", "dossier"):
            assert ctx.decision_for("osint_rischio", json.dumps({"azione": azione, "regione": "x"})).irreversibile is not True
    cap = capabilities_for_action("osint_rischio", json.dumps({"azione": "congela"}))
    assert ToolEffect.EXTERNAL_SIDE_EFFECT in cap.effects
    letto = capabilities_for_action("osint_rischio", json.dumps({"azione": "mappa"}))
    assert ToolEffect.EXTERNAL_SIDE_EFFECT not in letto.effects and ToolEffect.BROKERED_NETWORK_READ in letto.effects
