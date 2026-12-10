"""radio4 (M9, RA4-RA8 di VERIFICA): `cosa` di osint_radio azione 'frequenze' sceglie la categoria del piano delle bande ("morse" ->
amateur, "wwv" -> time_signal) o filtra la radiodiffusione per il codice ITU del paese ("radio francese" -> voci con "(ITU F)").
L'esito dice sempre cosa e' stato fatto (`filtrata_per`). Senza il flag `cosa` resta ignorato come prima."""
import json

import pytest

from src.agent_tools import shadowbroker_tools as T


class Finto:
    def __init__(self, entries):
        self.entries = entries
        self.chiamate = []

    def comando(self, nome, args=None, timeout=None):
        self.chiamate.append((nome, dict(args or {})))
        return {"entries": list(self.entries), "count": len(self.entries), "total": 142, "categories": ["broadcast", "amateur"]}

    comando_rapido = comando


def _voce(i, nome=None, **k):
    d = {"id": f"v{i}", "category": "broadcast", "name": nome or f"Stazione {i}", "range_khz": [6000, 6200], "mode": "AM",
         "what": "onde corte", "source": "piano pubblico"}
    d.update(k)
    return d


PIANO = [_voce(1, "Radio France Int. (ITU F)"), _voce(2, "BBC World Service (ITU G)"), _voce(3, "Mystery for Joy (ITU F)"),
         _voce(4, "Radio Romania (ITU ROU)")]


@pytest.fixture
def r4(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio3,radio4")


def _con(monkeypatch, finto):
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: finto)
    return finto


def _run(a):
    r = T.RadioTool().run(dict(a, azione="frequenze"), {})
    assert r.get("exit_code") == 0, r
    return json.loads(r["output"])


@pytest.mark.parametrize("cosa,cat", [
    ("morse", "amateur"), ("Morse code", "amateur"), ("radioamatori", "amateur"), ("radio amatori", "amateur"), ("CW", "amateur"),
    ("WWV", "time_signal"), ("segnale orario", "time_signal"), ("dcf77", "time_signal"), ("ora esatta", "time_signal"),
    ("camionisti", "cb"), ("truckers", "cb"), ("banda cb", "cb"), ("mayday", "distress"), ("naufragio", "distress"), ("frequenze soccorsi in mare", "distress"),
    ("meteo per gli aerei", "aero_weather"), ("volmet", "aero_weather"), ("navtex", "maritime_weather"),
])
def test_cosa_sceglie_la_categoria_del_piano(monkeypatch, r4, cosa, cat):
    c = _con(monkeypatch, Finto([_voce(1)]))
    d = _run({"cosa": cosa})
    assert c.chiamate == [("radio_band_plan", {"category": cat})]
    assert cat in d["filtrata_per"] and cosa[:20] in d["filtrata_per"]


def test_radio_straniera_per_paese_filtra_con_il_codice_itu(monkeypatch, r4):
    c = _con(monkeypatch, Finto(PIANO))
    d = _run({"cosa": "radio francese"})
    assert c.chiamate == [("radio_band_plan", {"category": "broadcast", "limit": 100})]
    assert [v["nome"] for v in d["voci"]] == ["Radio France Int. (ITU F)", "Mystery for Joy (ITU F)"]
    assert d["trovate"] == 2 and "ITU F" in d["filtrata_per"]


def test_radio_straniera_senza_voci_nel_piano_lo_dice_e_non_nega_la_trasmissione(monkeypatch, r4):
    _con(monkeypatch, Finto(PIANO))
    d = _run({"cosa": "radio giapponese"})
    assert d["voci"] == [] and d["trovate"] == 0
    assert "il piano non la copre" in d["filtrata_per"] and "non vuol dire che non trasmetta" in d["filtrata_per"]


def test_il_filtro_per_paese_rispetta_quanti_e_da(monkeypatch, r4):
    piano = [_voce(i, f"Radio {i} (ITU F)") for i in range(1, 8)] + [_voce(9, "Altra (ITU G)")]
    c = _con(monkeypatch, Finto(piano))
    d = _run({"cosa": "radio francese", "quanti": 3, "da": 2})
    assert c.chiamate[0][1] == {"category": "broadcast", "limit": 100}  # la fetta si taglia qui, non in SB
    assert [v["nome"] for v in d["voci"]] == ["Radio 3 (ITU F)", "Radio 4 (ITU F)", "Radio 5 (ITU F)"]
    assert d["voci"][0]["n"] == 3 and d["trovate"] == 7 and d["da"] == 2


def test_radio_straniera_generica_e_broadcast_senza_filtro_di_paese(monkeypatch, r4):
    c = _con(monkeypatch, Finto(PIANO))
    d = _run({"cosa": "radio straniere"})
    assert c.chiamate == [("radio_band_plan", {"category": "broadcast"})]
    assert len(d["voci"]) == 4 and "broadcast" in d["filtrata_per"]


def test_cosa_sconosciuta_non_filtra_e_dice_le_categorie_valide(monkeypatch, r4):
    c = _con(monkeypatch, Finto(PIANO))
    d = _run({"cosa": "gatti"})
    assert c.chiamate == [("radio_band_plan", {})]
    assert "nessuna categoria" in d["filtrata_per"] and "amateur" in d["filtrata_per"]


def test_categoria_o_frequenza_esplicite_battono_cosa(monkeypatch, r4):
    c = _con(monkeypatch, Finto(PIANO))
    _run({"cosa": "morse", "categoria": "cb"})
    _run({"cosa": "morse", "freq_khz": 7030})
    assert c.chiamate[0] == ("radio_band_plan", {"category": "cb"})
    assert c.chiamate[1] == ("radio_band_plan", {"freq_khz": 7030.0})


def test_senza_il_flag_cosa_resta_ignorato_come_prima(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio3")
    c = _con(monkeypatch, Finto(PIANO))
    d = _run({"cosa": "morse"})
    assert c.chiamate == [("radio_band_plan", {})]
    assert "filtrata_per" not in d


def test_cosa_vuota_o_con_spazi_non_cambia_nulla(monkeypatch, r4):
    c = _con(monkeypatch, Finto(PIANO))
    d = _run({"cosa": "   "})
    assert c.chiamate == [("radio_band_plan", {})] and "filtrata_per" not in d


def test_hf_e_vhf_si_distinguono_dal_dato_con_radio4(monkeypatch, r4):
    """RA1/RA3: il KiwiSDR riceve 0-30 MHz; ogni voce dice si / in parte / no, senza il flag il campo non cambia."""
    piano = [_voce(1, "VOLMET Shannon", category="aero_weather", range_khz=None, freqs_khz=[3413, 5505, 8957, 13264]),
             _voce(2, "ATIS Linate", category="aero_weather", range_khz=None, freqs_khz=[118300]),
             _voce(3, "Mista", category="distress", range_khz=None, freqs_khz=[2182, 156800]),
             _voce(4, "CB 27 MHz", category="cb", range_khz=[26965, 27405])]
    _con(monkeypatch, Finto(piano))
    k = [v["kiwisdr"] for v in _run({"cosa": "meteo per gli aerei"})["voci"]]
    assert k[0].startswith("si:") and k[1].startswith("no:") and k[2].startswith("in parte:") and k[3].startswith("si:")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio3")
    v = _run({})["voci"]
    assert "kiwisdr" not in v[0] and "kiwisdr" not in v[2] and v[1]["kiwisdr"].startswith("no:")


def test_due_canali_nel_nome_tengono_il_cosa_anche_nell_elenco_compatto(monkeypatch, r4):
    """RA9: 'channel 16 and channel 70' con [156525, 156800]: il modello li scambiava; il `what` del piano dice quale e' quale."""
    canali = _voce(99, "Marine VHF distress: channel 16 and channel 70", category="distress", range_khz=None,
                   freqs_khz=[156525, 156800], what="Channel 16 (156.8 MHz) is the voice distress channel; channel 70 (156.525 MHz) is DSC.")
    piano = [canali] + [_voce(i, f"Altra {i}", range_khz=None, freqs_khz=[2182]) for i in range(1, 11)]
    _con(monkeypatch, Finto(piano))
    v = _run({"cosa": "mayday"})["voci"]
    assert "Channel 16 (156.8 MHz)" in v[0]["cosa"] and all("cosa" not in x for x in v[1:])
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio3")
    assert "cosa" not in _run({})["voci"][0]  # senza il flag l'elenco compatto resta com'era


def test_il_piano_non_e_per_luogo_lo_dice_l_esito(monkeypatch, r4):
    """RA1: "meteo aerei Milano" non rende Shannon 'relativo a Milano': luogo non filtra il piano e l'esito lo dice."""
    _con(monkeypatch, Finto([_voce(1, "VOLMET Shannon", category="aero_weather")]))
    d = _run({"cosa": "meteo per gli aerei", "luogo": "Milano"})
    assert "not per place" in d["luogo_ignorato"] and "Milano" in d["luogo_ignorato"]
    assert "HF and which are VHF/UHF" in d["leggi_cosi"]
    assert "luogo_ignorato" not in _run({"cosa": "meteo per gli aerei"})


class FintoMappa:
    """get_view_state + una lista vuota di ricevitori/reti: serve solo a vedere DA DOVE parte la posizione."""

    def __init__(self, vista):
        self.vista, self.chiamate = vista, []

    def comando(self, nome, args=None, timeout=None):
        self.chiamate.append((nome, dict(args or {})))
        if nome == "get_view_state":
            if isinstance(self.vista, Exception):
                raise self.vista
            return self.vista
        if nome == "radio_networks_near":
            return {"networks": [], "count": 0, "center": [args["lat"], args["lng"]], "radius_km": 15}
        return {"receivers": [], "matched": 0, "in_radius": 0, "radius_km": args.get("radius_km")}

    comando_rapido = comando


MAPPA_APERTA = {"view": {"center": {"lat": 44.49, "lng": 11.34}, "bounds": [10.9, 44.2, 11.8, 44.8]}}


def _azione(azione, **k):
    r = T.RadioTool().run(dict(azione=azione, **k), {})
    return r, (json.loads(r["output"]) if r.get("exit_code") == 0 else None)


@pytest.mark.parametrize("azione", ["misura", "sintonizza"])
def test_misura_o_sintonia_senza_ricevitore_dice_la_strada_e_non_chiama_sb(monkeypatch, r4, azione):
    """RA2/RA8: 'si sente WWV?' senza ricevitore: l'errore manda a ricevitori con la frequenza ('qui' senza luogo), mai 'si' a vuoto."""
    c = _con(monkeypatch, FintoMappa(MAPPA_APERTA))
    r, _ = _azione(azione, freq_khz=10000)
    assert r["exit_code"] == 1 and "serve ricevitore:" in r["error"] and "luogo='qui'" in r["error"]
    assert "without a reading" in r["error"] and c.chiamate == []
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio3")  # senza il flag il messaggio resta quello di prima
    r, _ = _azione(azione, freq_khz=10000)
    assert r["error"].endswith("azione='ricevitori'") and "luogo='qui'" not in r["error"]


@pytest.mark.parametrize("azione,comando", [("ricevitori", "radio_receivers_near"), ("reti", "radio_networks_near")])
@pytest.mark.parametrize("k", [{"luogo": "qui"}, {}, {"luogo": "vicino a me"}, {"luogo": "Near me"}])
def test_qui_o_nessun_luogo_usa_il_centro_della_mappa_e_non_il_geocoder(monkeypatch, r4, azione, comando, k):
    """RA5/RA6/RA8: 'qui' non e' una citta' da geocodificare; la posizione e' il centro della mappa, e l'esito lo dice."""
    c = _con(monkeypatch, FintoMappa(MAPPA_APERTA))
    monkeypatch.setattr(T, "_punto_da", lambda a: pytest.fail("il geocoder non deve vedere 'qui'"))
    r, d = _azione(azione, **k)
    assert d is not None, r
    dopo = [x for x in c.chiamate if x[0] == comando]
    assert dopo and dopo[0][1]["lat"] == 44.49 and dopo[0][1]["lng"] == 11.34
    assert "center of the map" in d["posizione"] and "never a city you picked" in d["posizione"]


@pytest.mark.parametrize("vista", [RuntimeError("ShadowBroker 'get_view_state': no dashboard connected"),
                                   {"view": {"center": {"lat": 44.49, "lng": 11.34}}, "stale": True}, {"view": {}}])
def test_senza_mappa_chiede_il_luogo_una_volta_e_senza_inventarlo(monkeypatch, r4, vista):
    c = _con(monkeypatch, FintoMappa(vista))
    r, d = _azione("ricevitori", luogo="qui")
    assert r["exit_code"] == 1 and "Ask ONE short question once" in r["error"] and "never name this tool" in r["error"]
    assert not [x for x in c.chiamate if x[0] == "radio_receivers_near"]  # nessun centro di default


def test_un_luogo_nominato_non_legge_la_mappa(monkeypatch, r4):
    c = _con(monkeypatch, FintoMappa(MAPPA_APERTA))
    monkeypatch.setattr(T, "_punto_da", lambda a: (45.46, 9.19))
    _r, d = _azione("ricevitori", luogo="Milano")
    assert "posizione" not in d and not [x for x in c.chiamate if x[0] == "get_view_state"]
    assert [x for x in c.chiamate if x[0] == "radio_receivers_near"][0][1]["lat"] == 45.46


def test_senza_il_flag_radio4_la_posizione_resta_come_prima(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio3")
    c = _con(monkeypatch, FintoMappa(MAPPA_APERTA))
    visti = []
    monkeypatch.setattr(T, "_punto_da", lambda a: visti.append(a.get("luogo")) or (1.0, 2.0))
    _azione("ricevitori", luogo="qui")
    assert visti == ["qui"] and not [x for x in c.chiamate if x[0] == "get_view_state"]


def test_nessuna_trasmissione_nei_comandi_chiesti(monkeypatch, r4):
    c = _con(monkeypatch, Finto(PIANO))
    for cosa in ("morse", "radio francese", "wwv", "mayday", "gatti"):
        _run({"cosa": cosa})
    assert {n for n, _ in c.chiamate} == {"radio_band_plan"}
