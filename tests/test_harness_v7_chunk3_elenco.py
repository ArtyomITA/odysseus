"""M9 chunk 3, Q11/Q12 (LEAD #1406, VERIFICA D1 dal vivo a Catania): "la 2" e "e la prima?" dopo un elenco di osint_intorno che il
modello ha scritto in TABELLA. L'elenco aveva UNA voce senza id ("Basi militari: 2 entro 50 km"): "la 2" veniva parafrasata ("non sono
in grado di chiarire") e "e la prima?" rilanciava osint_intorno (REVISORE: osint_telecamere). Ora la frase la scrive il codice dai dati
dell'esito, il giro non ha strumenti e agent_loop la rimette come risposta. Nessun modello, nessuna rete."""
import asyncio
import copy
import json

import pytest

import src.agent_loop as al
from src.chat_processor import ChatProcessor  # noqa: F401  (come mar_nero: i suoi import preparano gli strumenti offerti)
from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"ricette", "strumenti", "storia", "intorno", "vista"}
BASI = {"n": 1, "cosa": "basi militari: 2 entro 50 km, la piu' vicina \"Catania\" a 0.7 km", "fonte": "ShadowBroker", "quando": "adesso"}
ALLERTA = {"n": 2, "cosa": "allerta meteo: Wind (Severe)", "fonte": "NWS", "quando": "1 h fa", "id": "weather_alerts:1"}
TABELLA = ("**Cosa succede a Catania (raggio 50 km)**\n\n| Numero | Cosa | Fonte | Quando |\n|---|---|---|---|\n"
           "| **1** | Basi militari: 2 entro 50 km | ShadowBroker | adesso |\n\n"
           "Vuoi esaminare una voce specifica? Dimmi il numero (es. \"la 1\", \"la prima\").")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


def _esito(voci, **extra):
    d = {"luogo": "Catania", "centro": "37.502,15.087", "raggio_km": 50, "elenco": voci, **extra}
    return "### registry: osint_intorno {}\n" + json.dumps(d, ensure_ascii=False)


def _storia(voci, risposta=TABELLA, **extra):
    return [{"role": "user", "content": CTX + "che sta succedendo a Catania?"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function",
                                                                 "function": {"name": "osint_intorno", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": _esito(voci, **extra)},
            {"role": "assistant", "content": risposta}]


def _msgs(dom, voci=(BASI,), **k):
    return [{"role": "system", "content": "s"}, *_storia(list(voci), **k), {"role": "user", "content": CTX + dom}]


def _frase(dom, voci=(BASI,), fl=FL, **k):
    return v7.frase_scelta_elenco(_msgs(dom, voci, **k), dom, fl)


# ── la frase: voce senza punto ───────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dom", ["la 1", "e la prima?", "la prima", "Mostrami la prima", "numero 1", "l'ultima"])
def test_voce_senza_punto_la_frase_la_scrive_il_codice(dom):
    f = _frase(dom)
    assert f.startswith("La voce 1 non ha un punto sulla mappa, quindi non ho centrato ne' segnato niente: basi militari: 2 entro 50 km")
    assert "(fonte: ShadowBroker, adesso)." in f and "\"Catania\" a 0.7 km" in f  # la voce intera, con fonte e ora


def test_voce_senza_punto_in_inglese():
    f = _frase("the first one")
    assert f.startswith("Item 1 has no point on the map, so I did not center or mark anything: basi militari") and "(source: ShadowBroker, adesso)." in f


def test_l_ultima_prende_l_ultima_voce_dell_elenco():
    senza_id = {"n": 3, "cosa": "blackout elettrico: 1 entro 50 km", "fonte": "ShadowBroker", "quando": "adesso"}
    f = _frase("e l'ultima?", voci=(ALLERTA, senza_id))
    assert f.startswith("La voce 3 non ha un punto sulla mappa") and "blackout elettrico" in f
    assert _frase("e l'ultima?", voci=(BASI, ALLERTA)) == ""  # l'ultima ha un id: resta al modello


def test_voce_con_id_resta_al_modello():
    assert _frase("la 2", voci=(BASI, ALLERTA)) == ""


# ── la frase: numero fuori dalla pagina ──────────────────────────────────────────────────────────────────────────────
def test_la_2_con_una_sola_voce_dice_che_non_c_e_e_mostra_la_voce():
    f = _frase("la 2")
    assert f.startswith("La voce 2 non c'e' nell'ultima lista, che mostra solo la voce 1.")
    assert f.endswith("\n1. " + BASI["cosa"])


def test_pagina_dopo_la_prima_dice_l_intervallo_e_quante_restano():
    voci = [{"n": n, "cosa": f"notizia: {n}", "fonte": "x", "quando": "adesso", "id": f"intorno:{n}"} for n in (11, 12, 13, 14)]
    f = _frase("la 2", voci=voci, altri=4, per_gli_altri={"luogo": "Catania", "raggio_km": 50, "da": 14})
    assert f == "La voce 2 non c'e' nell'ultima lista, che mostra le voci da 11 a 14; altre 4 restano fuori, chiedimi le altre per vederle."
    f = _frase("la 20", voci=voci)
    assert "la 20" not in f and f.startswith("La voce 20 non c'e'") and "altre" not in f  # niente "altre": non ne restano


def test_fuori_pagina_in_inglese():
    f = _frase("the second one")
    assert f.startswith("Item 2 is not in the last list, which shows only item 1.")


# ── dove la frase non scatta ────────────────────────────────────────────────────────────────────────────────────────
def test_un_numero_nudo_e_una_quantita_non_una_voce():
    assert _frase("2") == "" and _frase("1") == ""


def test_una_frase_lunga_con_un_ordinale_dentro_non_e_una_scelta():
    assert _frase("dimmi tutto quello che sai sulla seconda cosa che hai elencato prima per favore") == ""
    assert _frase("la 1 e la 2") == ""  # due ordinali


def test_con_una_serie_numerata_nell_ultima_risposta_tocca_a_scelta_intorno():
    assert _frase("la 1", risposta="Ecco:\n1. Basi militari: 2 entro 50 km\n2. Allerta meteo Wind\n\nQuale vuoi?") == ""


def test_dopo_una_domanda_di_quantita_non_si_tocca():
    assert _frase("la 2", risposta="Quanti giorni di storico vuoi?") == ""


def test_senza_un_esito_di_osint_intorno_nello_stesso_turno():
    m = _msgs("la 2")
    m[3] = {"role": "tool", "tool_call_id": "c1", "content": "### registry: osint_zona {}\n{\"x\": 1}"}  # l'esito e' di un altro strumento
    assert v7.frase_scelta_elenco(m, "la 2", FL) == ""
    m = _msgs("la 2")
    m.insert(5, {"role": "user", "content": CTX + "che ore sono?"})  # un altro turno e' passato dopo l'elenco
    m.insert(6, {"role": "assistant", "content": "Sono le 7."})
    assert v7.frase_scelta_elenco(m, "la 2", FL) == ""
    assert v7.frase_scelta_elenco([{"role": "system", "content": "s"}, {"role": "user", "content": CTX + "la 2"}], "la 2", FL) == ""


def test_senza_il_flag_storia_niente():
    assert _frase("la 2", fl=FL - {"storia"}) == ""


# ── il payload: niente strumenti, la riga con la frase, il banco non cambia ─────────────────────────────────────────────
def _payload(dom, **k):
    tools = [{"type": "function", "function": {"name": n, "parameters": {"type": "object", "properties": {}}}}
             for n in ("osint_intorno", "osint_telecamere", "osint_mappa", "osint_dettaglio")]
    return {"messages": _msgs(dom, **k), "tools": tools, "tool_choice": "auto"}


def _hint(p):
    c = p["messages"][-1]["content"]
    return c.split("Hints for this request:", 1)[1] if "Hints for this request:" in c else ""


def test_il_giro_non_ha_strumenti_e_la_riga_dice_la_frase():
    for dom in ("la 2", "e la prima?"):
        p = v7.applica_payload(_payload(dom))
        assert "tools" not in p and "tool_choice" not in p  # il 2B non puo' andare a osint_telecamere
        h, f = _hint(p), _frase(dom)
        assert f and f"{v7._MARCA_FRASE}, and nothing else (no tool, no rewording): {f}" in h
        assert "points at an item of a list" not in h and "is item" not in h  # la riga generica dell'ordinale senza voce non resta


def test_la_riga_e_idempotente_sui_giri_dello_stesso_turno():
    uno = v7.applica_payload(_payload("la 2"))
    due = v7.applica_payload(copy.deepcopy(uno))
    assert _hint(due).count(v7._MARCA_FRASE) == 1 and "tools" not in due


def test_dove_la_frase_non_scatta_gli_strumenti_restano():
    p = v7.applica_payload(_payload("la 2", voci=(BASI, ALLERTA)))  # voce con id
    assert [t["function"]["name"] for t in p["tools"]][:1] == ["osint_intorno"] and v7._MARCA_FRASE not in _hint(p)
    p = v7.applica_payload(_payload("la 1", risposta="Ecco:\n1. Basi militari\n2. Allerta\n\nQuale?"))
    assert "tools" in p and v7._MARCA_FRASE not in _hint(p)


def test_trasforma_resta_pura_il_banco_non_vede_la_frase():
    p = v7.trasforma(_payload("la 2"), "la 2", FL)
    assert "tools" in p and v7._MARCA_FRASE not in json.dumps(p["messages"], ensure_ascii=False)


def test_un_errore_nella_frase_non_rompe_il_giro(monkeypatch):
    monkeypatch.setattr(v7, "frase_scelta_elenco", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    p = v7.applica_payload(_payload("la 2"))
    assert "tools" in p


# ── il turno intero: la risposta e' la frase del codice, non la parafrasi del 2B ──────────────────────────────────────
def _eventi(gen):
    async def _run():
        return [c async for c in gen]
    out = []
    for c in asyncio.run(_run()):
        if c.startswith("data: ") and not c.startswith("data: [DONE]"):
            try:
                out.append(json.loads(c[6:]))
            except Exception:
                pass
    return out


def _turno(monkeypatch, dom, testo_modello, voci=(BASI,), **k):
    monkeypatch.setattr(al, "get_setting", lambda key, default=None: default, raising=False)
    monkeypatch.setattr(al, "get_mcp_manager", lambda: None, raising=False)
    monkeypatch.setattr(al, "estimate_tokens", lambda *a, **k: 10, raising=False)
    monkeypatch.setattr(al, "blocked_tools_for_owner", lambda owner: set(), raising=False)
    monkeypatch.setenv("ODYSSEUS_HISTORY_REPLAY", "1")
    visti = []

    async def _stream(_candidates, messages, **kwargs):
        visti.append(messages)
        yield f'data: {json.dumps({"delta": testo_modello})}\n\n'
        yield "data: [DONE]\n\n"

    monkeypatch.setattr(al, "stream_llm_with_fallback", _stream, raising=False)
    eventi = _eventi(al.stream_agent_loop(
        "http://127.0.0.1:8012/v1", "lfm", _msgs(dom, voci, **k),
        max_rounds=3, relevant_tools={"osint_intorno", "osint_telecamere"}, forced_tools={"osint_intorno", "osint_telecamere"},
    ))
    return eventi


def _bolla(eventi):
    finali = [e["content"] for e in eventi if e.get("type") == "final_response"]
    if finali:
        return finali[-1]
    return "".join(e["delta"] for e in eventi if "delta" in e and not e.get("thinking"))


PARAFRASI = "Non sono in grado di chiarire il riferimento \"la 2\". Potresti specificare a cosa ti riferisci?"


@pytest.mark.parametrize("dom", ["la 2", "e la prima?"])
def test_turno_la_risposta_e_la_frase_del_codice(monkeypatch, dom):
    eventi = _turno(monkeypatch, dom, PARAFRASI)
    assert _bolla(eventi) == _frase(dom) and PARAFRASI not in _bolla(eventi)
    assert not [e for e in eventi if e.get("type") in ("tool_start", "tool_call", "tool_calls")]


def test_turno_senza_frase_la_risposta_del_modello_resta(monkeypatch):
    eventi = _turno(monkeypatch, "la 2", "Allerta meteo: vento forte.", voci=(BASI, ALLERTA))
    assert _bolla(eventi) == "Allerta meteo: vento forte."


# ── Q4 (VERIFICA #1434): un elenco di UNA voce con id, "la prima" deve centrare e segnare quella voce ─────────────────────
UNA = {"n": 1, "cosa": "rischio (modello, regione a 233 km): 0.15 su 1, conflitto 0.15", "fonte": "modello GT",
       "quando": "calcolato ora", "id": "intorno:f39c5b"}
RIS_UNA = ("**Cosa succede a Kherson**\n\n1. **rischio (modello, regione a 233 km): 0.15 su 1, conflitto 0.15** - fonte modello GT\n\n"
           "Vuoi altri dettagli? Dimmi quale numero.")
TAB_UNA = ("**Cosa succede a Kherson**\n\n| Numero | Cosa | Fonte |\n|---|---|---|\n"
           "| **1** | Rischio (modello, regione a 233 km): 0.15 su 1 | modello GT |\n\nVuoi una voce specifica? Dimmi il numero.")


@pytest.mark.parametrize("dom", ["la prima", "la 1", "mostrami la prima", "l'ultima", "e la prima?"])
def test_una_voce_con_id_scritta_numerata_la_prima_la_sceglie(dom):
    sc = v7.scelta_intorno(_storia([UNA], RIS_UNA), dom)
    assert sc and sc["i"] == 1 and sc["voce"]["id"] == "intorno:f39c5b"


def test_una_voce_numerata_la_2_non_c_e_e_la_frase_del_codice_lo_dice():
    assert v7.scelta_intorno(_storia([UNA], RIS_UNA), "la 2") is None
    assert _frase("la 2", voci=(UNA,), risposta=RIS_UNA).startswith("La voce 2 non c'e' nell'ultima lista, che mostra solo la voce 1.")
    assert _frase("la prima", voci=(UNA,), risposta=RIS_UNA) == ""  # ha un id: la mossa e' di scelta_intorno


@pytest.mark.parametrize("dom", ["la prima", "la 1", "l'ultima"])
def test_una_voce_con_id_scritta_in_tabella_la_prima_la_sceglie(dom):
    sc = v7.scelta_intorno(_storia([UNA], TAB_UNA), dom)
    assert sc and sc["i"] == 1 and sc["voce"]["id"] == "intorno:f39c5b"


def test_una_voce_in_tabella_i_casi_dove_non_agisce():
    assert v7.scelta_intorno(_storia([UNA], TAB_UNA), "la 2") is None
    assert v7.scelta_intorno(_storia([UNA], TAB_UNA), "1") is None  # un numero nudo, senza serie scritta, e' una quantita'
    assert v7.scelta_intorno(_storia([UNA], "Quanti giorni di storico vuoi?"), "la prima") is None
    dopo = _storia([UNA], TAB_UNA) + [{"role": "user", "content": CTX + "grazie"}, {"role": "assistant", "content": "Prego."}]
    assert v7.scelta_intorno(dopo, "la prima") is None  # un altro turno e' passato dopo l'elenco
    assert v7.scelta_intorno(_storia([UNA], "Non ho altro da dire."), "la 2") is None


def test_una_voce_senza_id_niente_da_centrare_ci_pensa_la_frase_del_codice():
    ris = "Ecco:\n\n1. Basi militari: 2 entro 50 km\n\nVuoi altro?"
    assert v7.scelta_intorno(_storia([BASI], ris), "la prima") is None
    assert _frase("la prima", risposta=ris).startswith("La voce 1 non ha un punto sulla mappa")  # anche con la serie di una voce


def test_due_voci_numerate_come_prima():
    ris = "Ecco:\n1. **Basi militari: 2 entro 50 km**\n2. **Allerta meteo: Wind (Severe)**\n\nQuale?"
    sc = v7.scelta_intorno(_storia([BASI, ALLERTA], ris), "la 2")
    assert sc and sc["i"] == 2 and sc["voce"]["id"] == "weather_alerts:1"
    assert v7._serie_numerata(ris) == {1: "**Basi militari: 2 entro 50 km**", 2: "**Allerta meteo: Wind (Severe)**"}
    assert v7._serie_numerata("1. solo questo") == {} and v7._serie_numerata("1. solo questo", 1) == {1: "solo questo"}


def test_la_scelta_di_una_voce_sola_muove_la_mappa_e_la_riga_vecchia_non_resta(monkeypatch):
    mosse = []
    import src.agent_tools.shadowbroker_tools as T
    monkeypatch.setattr(T, "intorno_scelta_sulla_mappa", lambda voce: mosse.append(voce["id"]) or {"centrata": True}, raising=False)
    v7._SCELTE_FATTE.clear()
    for dom, tab in (("la 1", RIS_UNA), ("la prima", TAB_UNA)):
        p = v7.applica_payload(_payload(dom, voci=(UNA,), risposta=tab))
        h = _hint(p)
        assert "is item 1 of the osint_intorno list" in h and "centered the map on it and marked it" in h
        assert f'- The user\'s "{dom}"' not in h  # la riga generica ("points at an item") non resta accanto a quella del codice
        assert v7._MARCA_FRASE not in h  # ha un id: nessuna frase del codice
    assert mosse == ["intorno:f39c5b", "intorno:f39c5b"]


# ── serve_obbligo: la frase del codice non e' un rifiuto (REVISORE #1437) ────────────────────────────────────────────
def test_serve_obbligo_non_rilancia_se_la_risposta_e_la_frase_del_codice():
    dom = "mostrami la prima"
    f = _frase(dom)
    assert f
    assert v7.serve_obbligo(dom, f, esteso=True, messaggi=None, fl=FL) is True  # senza la storia, la regola di prima
    assert v7.serve_obbligo(dom, f, esteso=True, messaggi=_msgs(dom), fl=FL) is False
    d2 = "mostrami la 2"  # la voce 2 ha un id: nessuna frase del codice, la regola di prima resta
    assert v7.serve_obbligo(d2, "Quale intendi?", esteso=True, messaggi=_msgs(d2, voci=(BASI, ALLERTA)), fl=FL) is True


# ── T48: "la 2" / "2" dopo una TABELLA di piu' righe (LEAD #1926 (1), Catania) ──────────────────────────────────────
TAB_DUE = ("**Cosa succede a Catania**\n\n| Numero | Cosa | Fonte | Quando |\n|---|---|---|---|\n"
           "| **1** | Basi militari: 2 entro 50 km | ShadowBroker | adesso |\n"
           "| **2** | Allerta meteo: Wind (Severe) | NWS | 1 h fa |\n\nQuale vuoi guardare?")


def test_serie_tabella_numerata_e_per_posizione():
    assert v7._serie_tabella(TAB_DUE) == {1: "Basi militari: 2 entro 50 km ShadowBroker adesso",
                                          2: "Allerta meteo: Wind (Severe) NWS 1 h fa"}
    senza = "| Cosa | Fonte |\n|---|---|\n| Alfa | A |\n| Beta | B |"
    assert v7._serie_tabella(senza) == {1: "Alfa A", 2: "Beta B"}  # senza numeri: vale la posizione


@pytest.mark.parametrize("t", [
    "| N | Cosa |\n|---|---|\n| 11 | Alfa |\n| 12 | Beta |",   # una "pagina dopo": non e' la posizione
    "| N | Cosa |\n|---|---|\n| 1 | Alfa |\n| x | Beta |",     # numeri misti
    "| Cosa |\n| Alfa |\n| Beta |",                            # senza riga di separazione: non e' una tabella
    "| Cosa |\n|---|\n| Alfa |",                               # una riga sola: ci pensa il caso della voce unica
    "niente tabella qui",
])
def test_serie_tabella_i_casi_dove_non_dice_niente(t):
    assert v7._serie_tabella(t) == {}


@pytest.mark.parametrize("dom", ["la 2", "2", "la seconda", "l'ultima"])
def test_una_tabella_di_due_voci_la_scelta_vale_per_la_riga(dom):
    sc = v7.scelta_intorno(_storia([BASI, ALLERTA], TAB_DUE), dom)
    assert sc and sc["i"] == 2 and sc["voce"]["id"] == "weather_alerts:1"
    assert _frase(dom, voci=(BASI, ALLERTA), risposta=TAB_DUE) == ""  # muove la mappa scelta_intorno: la frase del codice si ferma


def test_una_tabella_la_voce_senza_id_resta_alla_frase_del_codice():
    assert v7.scelta_intorno(_storia([BASI, ALLERTA], TAB_DUE), "la 1") is None
    assert _frase("la 1", voci=(BASI, ALLERTA), risposta=TAB_DUE).startswith("La voce 1 non ha un punto sulla mappa")


def test_una_tabella_il_testo_della_riga_deve_essere_quello_della_voce():
    scambiata = TAB_DUE.replace("Basi militari: 2 entro 50 km", "Frana a Etna").replace("Allerta meteo: Wind (Severe)", "Terremoto a Etna")
    assert v7.scelta_intorno(_storia([BASI, ALLERTA], scambiata), "la 2") is None  # nessuna certezza: non si indovina


def test_una_tabella_una_riga_che_non_c_e_o_una_quantita_non_agiscono():
    assert v7.scelta_intorno(_storia([BASI, ALLERTA], TAB_DUE), "la 3") is None
    assert v7.scelta_intorno(_storia([BASI, ALLERTA], TAB_DUE + "\n\nQuanti giorni vuoi?"), "2") is None
