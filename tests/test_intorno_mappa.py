"""LEAD #1273 (misura #957: il 2B chiamava `evidenzia` dopo il numero 0 volte su 4): la mappa la accende il CODICE.
(a) osint_intorno: i punti della pagina mostrata compaiono sulla mappa come segni temporanei, senza scheda;
(b) "la 2" / "la seconda" / "2" dopo quella lista: il codice centra e segna la voce 2 e passa al modello la voce intera;
(c) lista nuova = segni vecchi tolti; (d) senza coordinate nessun segno e l'esito lo dice; (e) il tetto e' detto; (f) niente doppio evidenzia.
Client, magazzino e messaggi finti: nessuna rete, nessun modello."""
import copy
import json
import time

import pytest

from src import harness_v7 as v7
from src.agent_tools import shadowbroker_tools as T
from tests.test_sb_intorno import BRIEF, GT, LIVELLI, VICINI, StoreFinto, _dati, _e

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Wednesday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"ricette", "strumenti", "storia", "intorno", "vista"}


class MappaFinta:
    """Il bus della mappa: registra (via, comando, argomenti). `rotta` = i comandi che falliscono."""

    def __init__(self, rotta=()):
        self.log, self.rotta = [], set(rotta)

    def _fai(self, via, cmd, args):
        self.log.append((via, cmd, args))
        if cmd in self.rotta:
            raise RuntimeError("no dashboard connected")
        return {"queued": True}

    def comando(self, cmd, args=None, timeout=None):
        return self._fai("comando", cmd, args or {})

    def comando_rapido(self, cmd, args=None, timeout=2.0):
        return self._fai("rapido", cmd, args or {})

    def di(self, cmd):
        return [a for _v, c, a in self.log if c == cmd]


class StoreConDettaglio(StoreFinto):
    def __init__(self, livelli, extra, dettagli=None):
        super().__init__(livelli, extra)
        self.dettagli = dettagli or {}

    def dettaglio(self, i):
        return self.dettagli.get(i)


@pytest.fixture(autouse=True)
def _pulito(monkeypatch):
    T._SEGNI_CODICE.update(punti=[], t=0.0, ttl=0)
    T._SCELTA_CODICE.update(ids=frozenset(), t=0.0)
    T._ULTIMA_LISTA.clear()
    v7._SCELTE_FATTE.clear()
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


@pytest.fixture
def mondo(monkeypatch):
    def _fai(livelli=LIVELLI, extra=((BRIEF, None), (VICINI, None), (GT, None)), rotta=(), dettagli=None):
        s, c = StoreConDettaglio(livelli, extra, dettagli), MappaFinta(rotta)
        monkeypatch.setattr("src.shadowbroker.store.get_store", lambda: s)
        monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
        return s, c
    return _fai


def _lista(**a):
    esito = T.IntornoTool().run({"luogo": "46.64,32.61", **a}, {})
    return esito, _dati(esito)


# ── (a) i punti dell'elenco sulla mappa ─────────────────────────────────────────────────────────────────────────
def test_la_lista_accende_i_suoi_punti_come_segni_temporanei(mondo):
    _s, c = mondo()
    _e_, d = _lista()
    punti = c.di("highlight")
    assert len(punti) == 1 and len(c.di("map_focus")) == 1  # un solo highlight; T48: il posto e' nominato, la vista va li'
    msg = punti[0]
    assert msg["ttl_seconds"] == 300 and 0 < len(msg["punti"]) <= 10
    # stessi numeri dell'elenco, stesso testo: "2. allarme aereo: Khersonska"
    per_n = {v["n"]: v for v in d["elenco"]}
    for p in msg["punti"]:
        n = int(p["etichetta"].split(".", 1)[0])
        assert p["etichetta"].startswith(f"{n}. ") and p["etichetta"][len(f"{n}. "):] == per_n[n]["cosa"][:77]
        assert -90 <= p["lat"] <= 90 and -180 <= p["lng"] <= 180
    assert d["mappa"]["segnati"] == len(msg["punti"])
    segnati = {int(p["etichetta"].split(".", 1)[0]) for p in msg["punti"]}
    assert sorted(d["mappa"].get("senza_posizione", [])) == sorted(set(per_n) - segnati)  # ogni voce o e' sulla mappa o e' detta
    assert "marked on the user's ShadowBroker map" in d["mappa"]["nota"]
    assert "evidenzia" in d["leggi_cosi"] and "do not call osint_mappa" in d["leggi_cosi"]
    # nessuna campo interno nell'elenco che il modello legge
    assert not any(k.startswith("_") for v in d["elenco"] for k in v)


def test_le_voci_senza_posizione_sono_dette_e_non_segnate(mondo):
    _s, c = mondo()
    _e_, d = _lista()
    senza = d["mappa"]["senza_posizione"]
    assert senza and all(isinstance(n, int) for n in senza)
    cosa = {v["n"]: v["cosa"] for v in d["elenco"]}
    assert any(cosa[n].startswith("telecamere") or cosa[n].startswith("notizia: Aid convoy") for n in senza)
    assert "are not on the map" in d["mappa"]["nota"]
    segnati = {int(p["etichetta"].split(".", 1)[0]) for p in c.di("highlight")[0]["punti"]}
    assert segnati.isdisjoint(senza)


# ── (c) una lista nuova toglie i segni vecchi ───────────────────────────────────────────────────────────────────
def test_lista_nuova_con_punti_sostituisce_senza_toglierli_a_mano(mondo):
    _s, c = mondo()
    _lista()
    primi = c.di("highlight")[0]["punti"]
    _lista(raggio_km=20)
    assert len(c.di("highlight")) == 2 and c.di("highlight")[1]["ttl_seconds"] == 300  # il cruscotto sostituisce da solo
    assert primi and T._SEGNI_CODICE["punti"] == c.di("highlight")[1]["punti"]  # ora si ricordano i nuovi, non i vecchi


def test_lista_nuova_senza_coordinate_toglie_i_segni_vecchi(mondo, monkeypatch):
    s, c = mondo()
    _lista()
    vecchi = c.di("highlight")[0]["punti"]
    brief = {"topic_news": {"results": [{"title": "Aid convoy", "source": "AP"}]}}
    s.livelli, s.extra = {}, [(brief, None), (VICINI, None), ({"alerts": []}, None)]
    c.log.clear()
    _e_, d = _lista()
    assert d["mappa"]["segnati"] == 0 and "NOTHING was put on the map" in d["mappa"]["nota"]
    assert d["mappa"]["senza_posizione"] == [1, 2]  # la notizia senza coordinate e le telecamere (un conteggio)
    tolti = c.di("highlight")  # la lista vuota SB la rifiuta: si rimandano i vecchi con la scadenza minima
    assert len(tolti) == 1 and tolti[0]["punti"] == vecchi and tolti[0]["ttl_seconds"] == 10
    assert T._SEGNI_CODICE["punti"] == []
    # e una seconda lista senza coordinate non toglie niente di nuovo
    c.log.clear()
    _lista()
    assert c.di("highlight") == []


def test_segni_gia_scaduti_non_si_rimandano(mondo):
    s, c = mondo()
    _lista()
    T._SEGNI_CODICE["t"] -= 400  # il cruscotto li ha gia' tolti da solo (ttl 300)
    s.livelli, s.extra = {}, [({"topic_news": {"results": []}}, None), (VICINI, None), ({"alerts": []}, None)]
    c.log.clear()
    _lista()
    assert c.di("highlight") == []


# ── (d) senza coordinate: nessun segno, e lo dice ───────────────────────────────────────────────────────────────
def test_senza_coordinate_nessun_segno_e_l_esito_lo_dice(mondo):
    s, c = mondo(livelli={}, extra=(({"topic_news": {"results": [{"title": "Aid convoy", "source": "AP"}]}}, None),
                                     (VICINI, None), ({"alerts": []}, None)))
    esito, d = _lista()
    assert c.log == [] and d["mappa"]["segnati"] == 0
    assert "NOTHING was put on the map" in d["mappa"]["nota"] and "do not say it was" in d["mappa"]["nota"]
    assert d["elenco"]  # l'elenco c'e' lo stesso


def test_mappa_che_non_risponde_l_elenco_vale_lo_stesso(mondo):
    _s, c = mondo(rotta={"highlight"})
    esito, d = _lista()
    assert esito["exit_code"] == 0 and d["elenco"] and d["mappa"]["segnati"] == 0
    assert "non_riusciti" in d["mappa"] and "NOT marked" in d["mappa"]["nota"]
    assert T._SEGNI_CODICE["punti"] == []  # niente da togliere dopo: non e' mai arrivato


# ── (e) il tetto e' detto ───────────────────────────────────────────────────────────────────────────────────────
def test_il_tetto_dei_segni_e_la_pagina_e_il_resto_e_detto(mondo):
    pieni = {k: [_e(k, i, event="x", region="r", mag=3, title="t", category="c", frp=100, region_name="z", severity="high")
                 for i in range(5)] for k in T._INTORNO_LIVELLI}
    _s, c = mondo(livelli=pieni)
    _e_, d = _lista()
    assert len(d["elenco"]) == 10 and d["altri"] > 0
    assert len(c.di("highlight")[0]["punti"]) <= 10  # solo la pagina mostrata
    assert f"the other {d['altri']} entries are not on the map until shown" in d["mappa"]["nota"]
    pagina2 = _lista(da=d["per_gli_altri"]["da"])[1]  # il resto lo vedi e lo segni quando lo mostri
    ids2 = {p["etichetta"].split(".", 1)[0] for p in c.di("highlight")[1]["punti"]}
    assert ids2 and all(int(i) > 10 for i in ids2) and pagina2["elenco"][0]["n"] == 11


# ── (f) niente doppio evidenzia ─────────────────────────────────────────────────────────────────────────────────
def test_evidenzia_del_modello_dopo_la_scelta_del_codice_non_si_rifa(mondo):
    dett = {"weather_alerts:1": {"_id": "weather_alerts:1", "lat": 46.65, "lng": 32.62, "title": "Wind"},
            "earthquakes:3": {"_id": "earthquakes:3", "lat": 46.65, "lng": 32.62, "place": "scossa 3"}}
    _s, c = mondo(dettagli=dett)
    _lista()
    voce = {"n": 1, "cosa": "allerta meteo: Wind (Severe)", "id": "weather_alerts:1"}
    assert T.intorno_scelta_sulla_mappa(voce) == {"centrata": True, "motivo": ""}
    c.log.clear()
    r = T.MappaTool().run({"azione": "evidenzia", "ids": "weather_alerts:1"}, {})
    d = _dati(r)
    assert d["gia_fatto"] is True and c.log == []  # niente secondo highlight che rifaccia la stessa cosa
    r = T.MappaTool().run({"azione": "evidenzia", "ids": "earthquakes:3"}, {})  # un'altra voce: come sempre
    assert "gia_fatto" not in _dati(r) and len(c.di("highlight")) == 1


def test_evidenzia_normale_senza_scelta_del_codice_funziona_e_si_ricorda(mondo):
    dett = {"earthquakes:3": {"_id": "earthquakes:3", "lat": 46.65, "lng": 32.62, "place": "scossa 3"}}
    _s, c = mondo(dettagli=dett)
    d = _dati(T.MappaTool().run({"azione": "evidenzia", "ids": "earthquakes:3"}, {}))
    assert d["quanti"] == 1 and "gia_fatto" not in d and len(c.di("highlight")) == 1
    assert T._SEGNI_CODICE["ttl"] == 120 and T._SEGNI_CODICE["punti"][0]["id"] == "earthquakes:3"


# ── (b) "la 2": il codice centra e segna la voce, il modello la racconta ────────────────────────────────────────
def _storia(d, esito_testo, prima_riga="Ecco cosa c'e' a Kherson:", dopo="Quale vuoi guardare?", solo=None):
    """Messaggi di un turno dopo la lista: domanda, chiamata, esito dello strumento, risposta numerata dell'assistente."""
    righe = [f"{v['n']}. {v['cosa']}" for v in d["elenco"] if solo is None or v["n"] in solo]
    return [{"role": "user", "content": CTX + "che succede a Kherson?"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function",
                                                                 "function": {"name": "osint_intorno", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "### registry: osint_intorno {}\n" + esito_testo},
            {"role": "assistant", "content": prima_riga + "\n" + "\n".join(righe) + "\n\n" + dopo}]


def _payload(d, esito, dom, **k):
    msgs = [{"role": "system", "content": "s"}, *_storia(d, esito["output"], **k), {"role": "user", "content": CTX + dom}]
    tools = [{"type": "function", "function": {"name": n, "parameters": {"type": "object", "properties": {}}}}
             for n in ("osint_intorno", "osint_mappa", "osint_dettaglio")]
    return {"messages": msgs, "tools": tools}


def _hint(p):
    c = p["messages"][-1]["content"]
    return c.split("Hints for this request:", 1)[1] if "Hints for this request:" in c else ""


@pytest.mark.parametrize("dom, n", [("la 2", 2), ("2", 2), ("la seconda", 2), ("Mostrami la seconda", 2), ("la 3", 3), ("la prima", 1)])
def test_la_n_centra_e_segna_la_voce_dal_codice_e_la_passa_al_modello(mondo, dom, n):
    _s, c = mondo()
    esito, d = _lista()
    c.log.clear()
    p = v7.applica_payload(_payload(d, esito, dom))
    voce = next(v for v in d["elenco"] if v["n"] == n)
    cosa = voce["cosa"]
    if "id" not in voce:  # un conteggio: nessuna mossa sulla mappa, e lo dice
        assert c.log == [] and "has no position" in _hint(p)
        return
    foc, hl = c.di("map_focus"), c.di("highlight")
    assert len(foc) == 1 and foc[0]["zoom"] == 9.0 and len(hl) == 1 and len(hl[0]["punti"]) == 1
    assert hl[0]["punti"][0]["id"] == voce["id"] and hl[0]["ttl_seconds"] == 300
    assert [(v, k) for v, k, _a in c.log] == [("rapido", "map_focus"), ("rapido", "highlight")]  # riflesso: un solo tentativo
    h = _hint(p)
    assert f"item {n} of the osint_intorno list" in h and "centered the map on it and marked it" in h
    assert json.dumps(voce, ensure_ascii=False, separators=(",", ":")) in h  # la voce INTERA, non il nome ricordato
    assert "do NOT call osint_mappa" in h
    assert h.count(f"is item {n} of") == 1  # la riga vecchia di righe_storia ("use that id") non resta in doppio


def test_la_scelta_e_idempotente_sui_giri_dello_stesso_turno(mondo):
    _s, c = mondo()
    esito, d = _lista()
    c.log.clear()
    base = _payload(d, esito, "la 2")
    uno = v7.applica_payload(copy.deepcopy(base))
    n_comandi = len(c.log)
    due = v7.applica_payload(copy.deepcopy(base))  # giro 2 del turno: stessi messaggi di partenza
    tre = v7.applica_payload(copy.deepcopy(uno))   # o il payload gia' trasformato
    assert n_comandi == 2 and len(c.log) == 2  # la mappa si muove una volta sola
    assert _hint(uno) == _hint(due) == _hint(tre)


def test_la_scelta_nuova_dopo_un_nuovo_elenco_rifa_la_mossa(mondo):
    _s, c = mondo()
    esito, d = _lista()
    v7.applica_payload(_payload(d, esito, "la 2"))
    esito2, d2 = _lista(raggio_km=20)
    c.log.clear()
    v7.applica_payload(_payload(d2, esito2, "la 1"))  # la 1 ha un id: allarme meteo
    assert len(c.di("map_focus")) == 1 and c.di("highlight")[0]["punti"][0]["id"] == "weather_alerts:1"


def test_un_numero_dopo_una_domanda_di_quantita_non_e_una_voce(mondo):
    _s, c = mondo()
    esito, d = _lista()
    c.log.clear()
    for dopo in ("Quanti giorni vuoi? Uno, due o tre?", "Quanti risultati vuoi: 1, 2 o 3?"):
        p = _payload(d, esito, "2")
        p["messages"][-2]["content"] = dopo  # l'ultima risposta non ha l'elenco
        v7.applica_payload(p)
    p = _payload(d, esito, "2")
    p["messages"][-2]["content"] = "Quanti giorni vuoi?\n1. un giorno\n2. due giorni\n3. tre giorni"  # elenco tuo, non dello strumento
    v7.applica_payload(p)
    assert c.log == []


def test_una_frase_lunga_con_un_numero_dentro_non_e_una_scelta(mondo):
    _s, c = mondo()
    esito, d = _lista()
    c.log.clear()
    v7.applica_payload(_payload(d, esito, "dimmi tutto quello che sai sulla seconda cosa che hai elencato prima per favore"))
    v7.applica_payload(_payload(d, esito, "la 2 e la 3"))
    assert c.log == []


def test_voce_senza_posizione_nessuna_mossa_e_lo_dice(mondo):
    _s, c = mondo()
    esito, d = _lista()
    n_senza = next(v["n"] for v in d["elenco"] if "id" not in v)  # un conteggio o una voce senza coordinate
    c.log.clear()
    p = v7.applica_payload(_payload(d, esito, f"la {n_senza}"))
    assert c.log == []
    assert "no position on the map" in _hint(p) and "nothing was centered" in _hint(p)
    assert "osint_telecamere" in _hint(p)


def test_mappa_che_non_risponde_il_modello_non_dice_centrata(mondo):
    _s, c = mondo()
    esito, d = _lista()
    c.rotta = {"map_focus", "highlight"}
    p = v7.applica_payload(_payload(d, esito, "la 2"))
    h = _hint(p)
    assert "The map did not answer: do NOT say it was centered or marked" in h and "Entry: {" in h
    assert T._SCELTA_CODICE["ids"] == frozenset()  # un secondo evidenzia del modello resta possibile


def test_senza_il_flag_storia_o_senza_lo_strumento_non_si_tocca_niente(mondo, monkeypatch):
    _s, c = mondo()
    esito, d = _lista()
    c.log.clear()
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", "ricette,strumenti,intorno,vista")  # senza "storia"
    v7.applica_payload(_payload(d, esito, "la 2"))
    assert c.log == []
    p = _payload(d, esito, "la 2")  # con "storia" ma senza osint_intorno fra gli strumenti
    p["tools"] = [t for t in p["tools"] if v7._nome(t) != "osint_intorno"]
    assert v7.applica_scelta_intorno(copy.deepcopy(p), "la 2", FL) == p
    assert c.log == []


def test_trasforma_resta_pura_nessun_comando_alla_mappa(mondo):
    """verifica_v7 confronta trasforma col banco: gli effetti stanno solo in applica_payload."""
    _s, c = mondo()
    esito, d = _lista()
    c.log.clear()
    v7.trasforma(_payload(d, esito, "la 2"), "la 2", FL)
    assert c.log == []


def test_una_eccezione_della_mappa_non_rompe_il_giro(mondo, monkeypatch):
    _s, c = mondo()
    esito, d = _lista()
    monkeypatch.setattr(T, "intorno_scelta_sulla_mappa", lambda v: (_ for _ in ()).throw(RuntimeError("boom")))
    p = v7.applica_payload(_payload(d, esito, "la 2"))
    assert "did not answer" in _hint(p) and "Entry: {" in _hint(p)


def test_la_voce_ritrovata_dal_magazzino_dopo_un_riavvio(mondo):
    dett = {"weather_alerts:1": {"_id": "weather_alerts:1", "lat": 46.65, "lng": 32.62, "title": "Wind"}}
    _s, c = mondo(dettagli=dett)
    T._ULTIMA_LISTA.clear()  # la memoria del processo e' vuota: la lista vecchia era di prima del riavvio
    r = T.intorno_scelta_sulla_mappa({"n": 1, "cosa": "allerta meteo: Wind (Severe)", "id": "weather_alerts:1"})
    assert r["centrata"] is True and c.di("highlight")[0]["punti"][0]["lat"] == 46.65
    c.log.clear()
    r = T.intorno_scelta_sulla_mappa({"n": 2, "cosa": "x", "id": "ignoto:9"})
    assert r == {"centrata": False, "motivo": "senza_posizione"} and c.log == []


def test_il_tempo_di_validita_della_scelta_e_finito(mondo, monkeypatch):
    _s, c = mondo()
    esito, d = _lista()
    c.log.clear()
    base = _payload(d, esito, "la 2")
    v7.applica_payload(copy.deepcopy(base))
    chiave = next(iter(v7._SCELTE_FATTE))
    ora, riga = v7._SCELTE_FATTE[chiave]
    v7._SCELTE_FATTE[chiave] = (ora - 400, riga)  # oltre i 300 s: e' un altro turno uguale, la mossa si rifa
    c.log.clear()
    v7.applica_payload(copy.deepcopy(base))
    assert len(c.log) == 2
    assert time.time() - v7._SCELTE_FATTE[chiave][0] < 5



# ── T48 (LEAD #1926 (1), Catania): i punti si accendono davvero, dove la persona guarda ───────────────────────────────
ZONA = {"_id": "weather_alerts:z1", "lat": 47.5, "lng": 34.0, "event": "Rain", "severity": "Moderate",
        "onset": "2026-12-08T10:00:00+00:00", "bounds": {"south": 45.0, "west": 31.0, "north": 48.0, "east": 36.0}}


class MappaConVista(MappaFinta):
    """La mappa aperta dell'utente: get_view_state risponde con un centro."""

    def comando(self, cmd, args=None, timeout=None):
        if cmd == "get_view_state":
            self.log.append(("comando", cmd, args or {}))
            return {"view": {"center": {"lat": 46.64, "lng": 32.61}}, "age_s": 3}
        return super().comando(cmd, args, timeout)


def test_l_allerta_di_zona_si_segna_dove_sei_non_al_centro_della_regione(mondo):
    _s, c = mondo({**LIVELLI, "weather_alerts": [ZONA]})
    _e_, d = _lista()
    p = next(x for x in c.di("highlight")[0]["punti"] if x["id"] == "weather_alerts:z1")
    assert (p["lat"], p["lng"]) == (46.64, 32.61)  # dentro la zona: il segno e' sul posto, non sul centro (47.5, 34.0)
    assert p["etichetta"].startswith("1. ") and p["etichetta"].endswith(" (zona)")
    assert "'(zona)' are alerts for a whole area" in d["mappa"]["nota"]
    assert "_zona" not in json.dumps(d["elenco"])  # il campo interno non arriva al modello


def test_zona_fuori_dal_posto_il_segno_e_sul_bordo_piu_vicino(mondo):
    zona = {**ZONA, "bounds": {"south": 44.0, "west": 31.0, "north": 46.0, "east": 36.0}}
    _s, c = mondo({**LIVELLI, "weather_alerts": [zona]})
    _lista(raggio_km=100)  # il bordo nord e' a ~71 km
    p = next(x for x in c.di("highlight")[0]["punti"] if x["id"] == "weather_alerts:z1")
    assert (p["lat"], p["lng"]) == (46.0, 32.61)


def test_un_allerta_con_un_punto_solo_resta_dov_e_senza_zona(mondo):
    _s, c = mondo()
    _e_, d = _lista()
    p = next(x for x in c.di("highlight")[0]["punti"] if x["id"] == "weather_alerts:1")
    assert (p["lat"], p["lng"]) == (46.65, 32.62) and "(zona)" not in p["etichetta"] and "(zona)" not in d["mappa"]["nota"]


def test_con_il_posto_nominato_la_vista_si_sposta_li_e_i_segni_ci_stanno_dentro(mondo):
    _s, c = mondo({**LIVELLI, "weather_alerts": [ZONA]})
    _e_, d = _lista()
    (f,) = c.di("map_focus")
    ovest, sud, est, nord = f["bounds"]
    assert ovest < 32.61 < est and sud < 46.64 < nord
    for p in c.di("highlight")[0]["punti"]:
        assert ovest <= p["lng"] <= est and sud <= p["lat"] <= nord
    assert "the map view was moved to the place" in d["mappa"]["nota"]
    assert [k for _v, k, _a in c.log if k in ("map_focus", "highlight")] == ["map_focus", "highlight"]  # prima la vista


def test_vista_che_non_risponde_i_segni_restano_e_lo_dice(mondo):
    _s, c = mondo(rotta={"map_focus"})
    esito, d = _lista()
    assert esito["exit_code"] == 0 and d["mappa"]["segnati"] > 0 and len(c.di("highlight")) == 1
    assert "map_focus" in d["mappa"]["non_riusciti"] and "NOT moved" in d["mappa"]["nota"]
    assert "the map view was moved to the place" not in d["mappa"]["nota"]


def test_senza_posto_nominato_la_vista_non_si_muove(mondo, monkeypatch):
    _s, _c = mondo()
    c = MappaConVista()
    monkeypatch.setattr("src.shadowbroker.client.get_client", lambda: c)
    esito = T.IntornoTool().run({}, {})  # "qui": il centro della mappa che sta guardando
    d = _dati(esito)
    assert d["da_vista"] and c.di("map_focus") == [] and len(c.di("highlight")) == 1 and "moved" not in d["mappa"]["nota"]


# ── T48: "la 2" / "2" dopo l'elenco scritto in TABELLA ──────────────────────────────────────────────────────────────
def _tabella(d, numerata=True):
    testa = ["Numero", "Cosa", "Fonte", "Quando"] if numerata else ["Cosa", "Fonte", "Quando"]
    righe = ["| " + " | ".join(testa) + " |", "|" + "---|" * len(testa)]
    for v in d["elenco"]:
        celle = ([f"**{v['n']}**"] if numerata else []) + [v["cosa"], v["fonte"], v["quando"]]
        righe.append("| " + " | ".join(celle) + " |")
    return "**Cosa succede a Kherson**\n\n" + "\n".join(righe) + "\n\nQuale vuoi guardare?"


@pytest.mark.parametrize("numerata", [True, False])
@pytest.mark.parametrize("dom, n", [("la 2", 2), ("2", 2), ("la seconda", 2), ("la 3", 3)])
def test_la_n_dopo_una_tabella_centra_e_segna_come_dopo_un_elenco(mondo, dom, n, numerata):
    _s, c = mondo()
    esito, d = _lista()
    c.log.clear()
    p = _payload(d, esito, dom)
    p["messages"][-2]["content"] = _tabella(d, numerata)
    p = v7.applica_payload(p)
    voce = next(v for v in d["elenco"] if v["n"] == n)
    if "id" not in voce:  # un conteggio: nessuna mossa sulla mappa, la frase la scrive il codice (come prima)
        assert c.log == [] and "Answer with exactly this sentence" in _hint(p) and "tools" not in p
        return
    assert len(c.di("map_focus")) == 1 and c.di("highlight")[0]["punti"][0]["id"] == voce["id"]
    h = _hint(p)
    assert f"item {n} of the osint_intorno list" in h and json.dumps(voce, ensure_ascii=False, separators=(",", ":")) in h
    assert "tools" in p and "Answer with exactly this sentence" not in h  # la frase del codice non si aggiunge: si muove la mappa


def test_tabella_con_numeri_che_non_sono_la_posizione_non_si_tocca(mondo):
    _s, c = mondo()
    esito, d = _lista()
    c.log.clear()
    p = _payload(d, esito, "la 2")
    t = _tabella(d)
    for n in range(len(d["elenco"]), 0, -1):  # una "pagina dopo": la prima colonna dice 11, 12, ...
        t = t.replace(f"**{n}**", f"**{n + 10}**")
    p["messages"][-2]["content"] = t
    v7.applica_payload(p)
    assert c.log == []


# ── "la N" su una voce-conteggio con una piu' vicina nota (VETRINA #2112, Catania: la 2 = basi militari non si accendeva) ────
def _basi_vicine(n=2, nome="Sigonella NAS (NATO AGS)", dist=None, record=True, doppie=False):
    from src.shadowbroker import geo
    base = {"_id": "military_bases:7", "name": nome, "lat": 46.70, "lng": 32.70}
    km = geo.entro([base], *T_KHERSON, 50)[0]["_km"] if dist is None else dist
    basi = ([base] if record else []) + ([{**base, "_id": "military_bases:8"}] if doppie else [])
    vicini = {"kinds": {"cameras": VICINI["kinds"]["cameras"],
                        "bases": {"n": n, "of": 646, "near": [{"id": nome, "name": nome, "distance_km": km}]}}, "no_data": []}
    return {"military_bases": basi}, ((BRIEF, None), (vicini, None), (GT, None))  # senza gli altri livelli: la pagina e' corta


T_KHERSON = (46.64, 32.61)


def test_le_basi_vicine_hanno_un_punto_e_un_id_e_il_segno_e_sulla_piu_vicina(mondo):
    livelli, extra = _basi_vicine()
    s, c = mondo(livelli=livelli, extra=extra)
    _e_, d = _lista()
    v = next(x for x in d["elenco"] if x["cosa"].startswith("basi militari"))
    assert v["id"] == "military_bases:7" and "solo la piu' vicina" in v["cosa"] and "Sigonella" in v["cosa"]
    assert not any(k.startswith("_") for k in v) and v["n"] not in d["mappa"].get("senza_posizione", [])
    assert "military_bases" in s.giri[0][0] and len(s.giri) == 1  # un giro solo: il livello viaggia con gli altri
    seg = next(p for p in c.di("highlight")[0]["punti"] if p["id"] == "military_bases:7")
    assert seg["etichetta"] == f"{v['n']}. Sigonella NAS (NATO AGS) (la piu' vicina)" and (seg["lat"], seg["lng"]) == (46.70, 32.70)


def test_la_n_sulle_basi_centra_e_segna_la_piu_vicina(mondo):
    livelli, extra = _basi_vicine()
    _s, c = mondo(livelli=livelli, extra=extra)
    esito, d = _lista()
    n = next(x["n"] for x in d["elenco"] if x["cosa"].startswith("basi militari"))
    c.log.clear()
    p = v7.applica_payload(_payload(d, esito, f"la {n}"))
    foc, hl = c.di("map_focus"), c.di("highlight")
    assert len(foc) == 1 and (foc[0]["lat"], foc[0]["lng"]) == (46.70, 32.70) and hl[0]["punti"][0]["id"] == "military_bases:7"
    assert "centered the map on it and marked it" in _hint(p) and "solo la piu' vicina" in _hint(p)  # D3: il resto e' detto


@pytest.mark.parametrize("k", [dict(record=False), dict(dist=3), dict(doppie=True), dict(nome="Altra base")])
def test_basi_non_ritrovate_con_certezza_restano_un_conteggio_senza_punto(mondo, k):
    """Mai un punto indovinato: base assente dal livello, distanza che non torna, due basi uguali, nome diverso."""
    livelli, extra = _basi_vicine(**k)
    if "nome" in k:  # near_summary dice un altro nome: nel livello non c'e'
        livelli["military_bases"][0]["name"] = "Sigonella NAS (NATO AGS)"
    _s, c = mondo(livelli=livelli, extra=extra)
    esito, d = _lista()
    v = next(x for x in d["elenco"] if x["cosa"].startswith("basi militari"))
    assert "id" not in v and "segnata solo la piu'" not in v["cosa"] and v["n"] in d["mappa"]["senza_posizione"]
    c.log.clear()
    p = v7.applica_payload(_payload(d, esito, f"la {v['n']}"))
    assert c.log == [] and "no position on the map" in _hint(p)
