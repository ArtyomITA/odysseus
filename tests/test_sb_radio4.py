"""radio4 (M9, RA4-RA8 di VERIFICA): `cosa` di osint_radio azione 'frequenze' sceglie la categoria del piano delle bande ("morse" ->
amateur, "wwv" -> time_signal) o filtra la radiodiffusione per il codice ITU del paese ("radio francese" -> voci con "(ITU F)").
L'esito dice sempre cosa e' stato fatto (`filtrata_per`). Senza il flag `cosa` resta ignorato come prima."""
import importlib.util
import json
import pathlib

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


# ── RA3 (M9): i numeri dei ricevitori li scrive il codice; la frequenza chiesta si dice con il nome della banda ──

class FintoRicevitori:
    def __init__(self, ricevitori, piano=None, errore_piano=None, **extra):
        self.rx, self.piano, self.errore_piano, self.extra, self.chiamate = ricevitori, piano, errore_piano, extra, []

    def comando(self, nome, args=None, timeout=None):
        self.chiamate.append((nome, dict(args or {})))
        if nome == "radio_band_plan":
            if self.errore_piano:
                raise self.errore_piano
            return self.piano(dict(args or {})) if callable(self.piano) else self.piano
        if nome == "radio_receivers_near":
            d = {"center": [44.49, 11.34], "radius_km": 300.0, "receivers": self.rx, "count": len(self.rx),
                 "matched": len(self.rx), "in_radius": len(self.rx)}
            d.update(self.extra)
            return d
        return {}

    comando_rapido = comando


def _letture(c):  # i comandi di vista sulla mappa (segni dei ricevitori) sono a parte
    return [x[0] for x in c.chiamate if x[0] not in ("set_layers", "map_focus", "highlight")]


def _rxk(i, km):
    return {"name": f"Ricevitore {i}", "distance_km": km, "free_slots": 2, "users": 1, "users_max": 4, "band_khz": [0, 30000],
            "location": "Bologna, IT", "url": f"http://kiwi{i}.example:8073", "lat": 44.5, "lng": 11.3}


def test_ricevitori_da_dire_scrive_il_codice_con_vicino_e_lontano_veri(monkeypatch, r4):
    c = _con(monkeypatch, FintoRicevitori([_rxk(1, 12.4), _rxk(2, 49.0), _rxk(3, 84.0)], radius_km=49.0))
    _, d = _azione("ricevitori", luogo="44.49,11.34")
    assert d["da_dire"].startswith("Nel raggio di 49 km: 3 ricevitori")
    assert "dal piu' vicino (12.4 km) al piu' lontano (84 km)" in d["da_dire"] and "non ce ne sono altri" in d["da_dire"]
    assert "oltre il raggio di 49 km" in d["da_dire"]  # un 84 km non passa per "entro 49 km"
    assert "da_dire" in d["leggi_cosi"] and "never a radius or a distance of your own" in d["leggi_cosi"]
    assert _letture(c) == ["radio_receivers_near"]  # senza freq_khz nessuna lettura in piu'


def test_ricevitori_da_dire_dice_che_gli_altri_sono_dentro_il_raggio_e_quanti_erano_utilizzabili(monkeypatch, r4):
    _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0), _rxk(2, 20.0)], matched=9, in_radius=14))
    _, d = _azione("ricevitori", luogo="44.49,11.34")
    # R4 (correzione 12, ra3): non "restano fuori" (il 2B lo leggeva "oltre il raggio" e lo scriveva): sono dentro,
    # solo non elencati, e la frase dice come averli.
    assert "9 ricevitori utilizzabili" in d["da_dire"] and "su 14 in tutto" in d["da_dire"]
    assert "gli altri 7 sono dentro il raggio ma non elencati" in d["da_dire"] and "chiedi altri 7" in d["da_dire"]
    assert "restano fuori" not in d["da_dire"] and "oltre il raggio" not in d["da_dire"]


def test_ricevitori_senza_flag_radio4_nessuna_riga_e_nessuna_lettura_in_piu(monkeypatch, r4):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio3")
    c = _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0)]))
    _, d = _azione("ricevitori", luogo="44.49,11.34", freq_khz=27000)
    assert "da_dire" not in d and "frequenza_nel_piano" not in d and _letture(c) == ["radio_receivers_near"]


def test_ricevitori_elenco_vuoto_non_scrive_da_dire(monkeypatch, r4):
    _con(monkeypatch, FintoRicevitori([]))
    _, d = _azione("ricevitori", luogo="44.49,11.34")
    assert "da_dire" not in d


def test_ricevitori_con_frequenza_dice_la_banda_del_piano_e_la_rete(monkeypatch, r4):
    piano = {"entries": [{"id": "cb", "category": "cb", "name": "CB 27 MHz (11 m)", "range_khz": [26965, 27405], "rete": "pubblica"}],
             "count": 1}
    c = _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0)], piano))
    _, d = _azione("ricevitori", luogo="44.49,11.34", freq_khz=27000)
    assert _letture(c) == ["radio_receivers_near", "radio_band_plan"]
    assert [x[1] for x in c.chiamate if x[0] == "radio_band_plan"] == [{"freq_khz": 27000.0, "limit": 5}]
    p = d["frequenza_nel_piano"]
    assert p["voci"] == [{"nome": "CB 27 MHz (11 m)", "categoria": "cb", "rete": "pubblica"}] and "altre" not in p and "avviso_rete" not in p
    assert "frequenza_nel_piano" in d["leggi_cosi"]


def test_ricevitori_frequenza_in_una_rete_privata_porta_l_avviso(monkeypatch, r4):
    piano = {"entries": [{"id": "a", "category": "emergency_services", "name": "Rete A", "rete": "privata"},
                         {"id": "b", "category": "emergency_services", "name": "Rete B"}], "count": 4}
    _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0)], piano))
    _, d = _azione("ricevitori", luogo="44.49,11.34", freq_khz=450000)
    p = d["frequenza_nel_piano"]
    assert [v["rete"] for v in p["voci"]] == ["privata", "non classificata"] and p["altre"] == 2
    assert p["avviso_rete"]


def test_ricevitori_frequenza_fuori_dal_piano_non_e_libera(monkeypatch, r4):
    _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0)], {"entries": [], "count": 0}))
    _, d = _azione("ricevitori", luogo="44.49,11.34", freq_khz=12345)
    p = d["frequenza_nel_piano"]
    assert p["voci"] == [] and "non e' coperta da nessuna voce del piano" in p["nota"] and "non vuol dire che sia libera" in p["nota"]


def test_ricevitori_se_il_piano_non_risponde_l_elenco_resta_valido(monkeypatch, r4):
    _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0)], errore_piano=RuntimeError("piano giu'")))
    _, d = _azione("ricevitori", luogo="44.49,11.34", freq_khz=27000)
    assert d["trovati"] == 1 and "frequenza_nel_piano" not in d and d["da_dire"]
    _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0)], "non un dict"))
    _, d = _azione("ricevitori", luogo="44.49,11.34", freq_khz=27000)
    assert d["trovati"] == 1 and "frequenza_nel_piano" not in d


# ── RA11-RA13 (M9): "non completo" e "non coperto" delle reti li scrive il codice ──

class FintoReti:
    def __init__(self, risposta):
        self.risposta, self.chiamate = risposta, []

    def comando(self, nome, args=None, timeout=None):
        self.chiamate.append((nome, dict(args or {})))
        return self.risposta

    comando_rapido = comando


NON_COPERTO = ("not in these sources: national licence registers other than FCC ULS, scanner feeds (OpenMHz, RadioReference: key or block)")


def _reti(**k):
    d = {"ok": True, "center": [29.76, -95.37], "radius_km": 5.0, "count": 0, "omitted": 0, "total_before_filters": 0, "networks": [],
         "sources": [{"name": "fcc", "ok": True}], "complete": True, "not_covered": NON_COPERTO}
    d.update(k)
    return d


def test_reti_non_coperto_diventa_una_frase_del_codice_anche_a_elenco_completo(monkeypatch, r4):
    _con(monkeypatch, FintoReti(_reti()))
    _, d = _azione("reti", luogo="29.76,-95.37")
    assert d["completo"] is True and d["trovate"] == 0
    assert d["da_dire"].startswith("Non letto da questo strumento: not in these sources") and "NON completo" not in d["da_dire"]
    assert "non e' una rete che non esiste" in d["da_dire"]
    assert "'da_dire'" in d["leggi_cosi"] and "never 'no radio here'" in d["leggi_cosi"]


def test_reti_fonte_caduta_per_timeout_dice_quale_e_di_riprovare(monkeypatch, r4):
    _con(monkeypatch, FintoReti(_reti(complete=False, sources=[{"name": "fcc", "ok": False, "reason": "timeout"},
                                                                {"name": "osm", "ok": True}])))
    _, d = _azione("reti", luogo="29.76,-95.37")
    assert d["completo"] is False
    assert d["da_dire"].startswith("Elenco NON completo, fonti non lette: fcc (timeout);") and "zero comprese" in d["da_dire"]
    assert "osm" not in d["da_dire"].split("Non letto")[0] and "Riprova tra un minuto" in d["da_dire"]


def test_reti_registro_non_sul_disco_non_dice_riprova(monkeypatch, r4):
    _con(monkeypatch, FintoReti(_reti(complete=False, sources=[{"name": "ofcom", "ok": False, "reason": "not_on_disk"}])))
    _, d = _azione("reti", luogo="29.76,-95.37")
    assert "ofcom (not_on_disk)" in d["da_dire"] and "Riprova" not in d["da_dire"] and "Non e' un guasto che passa da solo" in d["da_dire"]


def test_reti_troppo_grande_e_indice_in_costruzione(monkeypatch, r4):
    _con(monkeypatch, FintoReti(_reti(complete=False, sources=[{"name": "osm", "ok": False, "reason": "too_big"}])))
    _, d = _azione("reti", luogo="29.76,-95.37")
    assert "raggio piu' piccolo" in d["da_dire"] and "Riprova" not in d["da_dire"]
    _con(monkeypatch, FintoReti(_reti(complete=False, sources=[{"name": "ised", "ok": False, "reason": "index_building"}])))
    _, d = _azione("reti", luogo="29.76,-95.37")
    assert "ised (index_building)" in d["da_dire"] and "Riprova tra un minuto" in d["da_dire"]


def test_reti_completo_falso_senza_fonte_nominata_lo_dice_lo_stesso(monkeypatch, r4):
    _con(monkeypatch, FintoReti(_reti(complete=False, sources=[], not_covered="")))
    _, d = _azione("reti", luogo="29.76,-95.37")
    assert d["da_dire"] == "Elenco NON completo: una fonte non ha risposto, riprova tra un minuto."


def test_reti_tutto_letto_e_niente_non_coperto_nessuna_frase(monkeypatch, r4):
    _con(monkeypatch, FintoReti(_reti(not_covered="")))
    _, d = _azione("reti", luogo="29.76,-95.37")
    assert "da_dire" not in d and "'da_dire'" not in d["leggi_cosi"]


def test_reti_non_coperto_lungo_si_taglia_nella_frase_ma_resta_intero_nell_esito(monkeypatch, r4):
    lungo = "not in these sources: " + ", ".join(f"registro numero {i}" for i in range(60))
    _con(monkeypatch, FintoReti(_reti(not_covered=lungo)))
    _, d = _azione("reti", luogo="29.76,-95.37")
    assert "..." in d["da_dire"] and len(d["da_dire"]) < 480 and d["non_coperto"].startswith("not in these sources: registro numero 0")


def test_reti_senza_flag_radio4_nessuna_frase(monkeypatch, r4):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "strumenti,radio,radio3")
    _con(monkeypatch, FintoReti(_reti(complete=False, sources=[{"name": "fcc", "ok": False, "reason": "timeout"}])))
    _, d = _azione("reti", luogo="29.76,-95.37")
    assert "da_dire" not in d and d["completo"] is False


# ── REVISORE #1837: 27000 kHz (i camionisti) cade tra due canali della CB e il piano non la "copre" ──

def _canali_cb():
    cb = [26965, 26975, 26985, 27005, 27015, 27025, 27035, 27055, 27065, 27075, 27085, 27105, 27115, 27125, 27135, 27155, 27165,
          27175, 27185, 27205, 27215, 27225, 27255, 27235, 27245, 27265, 27275, 27285, 27295, 27305, 27315, 27325, 27335, 27345,
          27355, 27365, 27375, 27385, 27395, 27405]
    return {"id": "cb_27mhz", "category": "cb", "rete": "pubblica", "name": "CB 27 MHz (Citizens band, 40 channels)", "freqs_khz": cb}


def _piano_cb(a):
    """Il comportamento vero di band_plan: per frequenza solo i canali entro 0,5 kHz, per categoria tutta la categoria."""
    if a.get("freq_khz") is not None:
        voci = [e for e in [_canali_cb()] if any(abs(a["freq_khz"] - f) <= 0.5 for f in e["freqs_khz"])]
        return {"entries": voci, "count": len(voci)}
    return {"entries": [_canali_cb()], "count": 1}


def test_ricevitori_27000_tra_due_canali_cb_e_nella_banda_cb_non_scoperta(monkeypatch, r4):
    c = _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0)], _piano_cb))
    _, d = _azione("ricevitori", luogo="44.49,11.34", freq_khz=27000)
    p = d["frequenza_nel_piano"]
    assert [x[1] for x in c.chiamate if x[0] == "radio_band_plan"] == [{"freq_khz": 27000.0, "limit": 5}, {"category": "cb", "limit": 20}]
    assert len(p["voci"]) == 1 and p["voci"][0]["nome"].startswith("CB 27 MHz") and p["voci"][0]["rete"] == "pubblica"
    pos = p["voci"][0]["posizione"]
    assert "26965-27405 kHz" in pos and "non e' un suo canale" in pos and "26985 e 27005 kHz" in pos
    assert "nota" not in p and "non e' coperta" not in str(p)


def test_ricevitori_su_un_canale_cb_una_sola_lettura_del_piano(monkeypatch, r4):
    c = _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0)], _piano_cb))
    _, d = _azione("ricevitori", luogo="44.49,11.34", freq_khz=27065)
    assert len([x for x in c.chiamate if x[0] == "radio_band_plan"]) == 1
    assert d["frequenza_nel_piano"]["voci"][0]["nome"].startswith("CB 27 MHz") and "posizione" not in d["frequenza_nel_piano"]["voci"][0]


def test_ricevitori_fuori_dalla_griglia_cb_resta_non_coperta_e_non_libera(monkeypatch, r4):
    _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0)], _piano_cb))
    for f in (26500, 27500, 12345):
        _, d = _azione("ricevitori", luogo="44.49,11.34", freq_khz=f)
        p = d["frequenza_nel_piano"]
        assert p["voci"] == [] and "non vuol dire che sia libera" in p["nota"], f


def test_ricevitori_categoria_cb_che_non_risponde_o_senza_griglia_lascia_la_nota(monkeypatch, r4):
    def giu(a):
        if a.get("category"):
            raise RuntimeError("piano giu'")
        return {"entries": [], "count": 0}

    _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0)], giu))
    _, d = _azione("ricevitori", luogo="44.49,11.34", freq_khz=27000)
    assert d["frequenza_nel_piano"]["voci"] == [] and "non e' coperta" in d["frequenza_nel_piano"]["nota"]
    _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0)], lambda a: {"entries": [], "count": 0} if a.get("freq_khz") else
                                      {"entries": [{"category": "cb", "name": "CB canale 9", "freqs_khz": [27065]}], "count": 1}))
    _, d = _azione("ricevitori", luogo="44.49,11.34", freq_khz=27000)
    assert d["frequenza_nel_piano"]["voci"] == []  # una voce con un solo canale non e' una banda


SB_PIANO = pathlib.Path("E:/vergilius-wt/sb-b/backend/services/radio_band_plan.py")


@pytest.mark.skipif(not SB_PIANO.exists(), reason="il piano reale di ShadowBroker non e' su questa macchina")
def test_ricevitori_col_piano_vero_di_sb_i_camionisti_a_27000_sono_la_cb(monkeypatch, r4):
    spec = importlib.util.spec_from_file_location("sb_radio_band_plan_vero", SB_PIANO)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    vero = lambda a: mod.band_plan(category=a.get("category"), freq_khz=a.get("freq_khz"), limit=a.get("limit"))
    _con(monkeypatch, FintoRicevitori([_rxk(1, 5.0)], vero))
    visto = {}
    for f in (27000, 26995, 27065, 27500, 7100):
        _, d = _azione("ricevitori", luogo="44.49,11.34", freq_khz=f)
        visto[f] = d["frequenza_nel_piano"]
    assert visto[27000]["voci"][0]["nome"].startswith("CB 27 MHz") and "26985 e 27005 kHz" in visto[27000]["voci"][0]["posizione"]
    assert visto[26995]["voci"][0]["nome"].startswith("CB 27 MHz")
    assert {v["nome"][:6] for v in visto[27065]["voci"]} == {"CB 27 ", "CB cha"}
    assert visto[27500]["voci"] == [] and visto[7100]["voci"] and visto[7100]["voci"][0]["categoria"] == "amateur"
