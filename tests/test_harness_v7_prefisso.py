"""Cache (10 dic): la lista degli strumenti cambiava da una domanda all'altra (36/37/38) e il template la scrive per prima, quindi
la cache del prefisso cadeva per tutto il prompt. Flag "prefisso": la lista e' l'unione di quelle delle domande della conversazione
(ordine di prima comparsa), browser_* e vista_*/mcp__windows__ si tolgono solo se la regola vale per tutte le domande, le regole
per singola domanda (chiave, mercati, appunti, sar3) restano per domanda. Senza flag e al primo turno tutto come prima.
Messaggi finti, nessun modello."""
import json

import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"strumenti", "ricette", "intenti", "browser", "recon", "telecamere", "percorso", "articolo", "meteo2", "radio", "rischio",
      "luogo", "quadro", "cerca", "vista", "chiave", "pulisci"}
RADIO = "Ci sono ricevitori KiwiSDR vicino a Roma?"
TELE = "Mostrami le telecamere pubbliche a Roma"
METEO = "Che meteo fa a Roma?"
CIAO = "Ciao, come stai?"
APRI = "Apri il sito https://example.com"


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL | {"prefisso"})))


def _senza(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


def _conv(*qs, forma="piana"):
    """Messaggi come li vede il loop al turno dell'ultima domanda: le precedenti nella storia, l'ultima col blocco di contesto."""
    m = [{"role": "system", "content": "s"}]
    for q in qs[:-1]:
        if forma == "contesto":
            m.append({"role": "user", "content": CTX + q})
        elif forma == "data_a_parte":
            m += [{"role": "user", "content": CTX.strip()}, {"role": "user", "content": q}]
        else:
            m.append({"role": "user", "content": q})
        m.append({"role": "assistant", "content": "Ok."})
    m.append({"role": "user", "content": CTX + qs[-1]})
    return m


def _lista(*qs, forma="piana"):
    return v7.strumenti_fissi((), qs[-1], _conv(*qs, forma=forma))


def _nomi(lista):
    return [v7._nome(t) for t in lista]


def _json(lista):
    return json.dumps(lista, sort_keys=True)


# ── le domande precedenti ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("forma", ["piana", "contesto", "data_a_parte"])
def test_domande_precedenti_in_tutte_le_forme_della_storia(forma):
    prec = v7.domande_precedenti(_conv(RADIO, CIAO, TELE, forma=forma))
    assert [d for d, _ in prec] == [RADIO, CIAO]
    # i messaggi dati a ogni domanda arrivano fino a lei (stessa vista che il loop aveva a quel turno)
    assert prec[0][1][-1]["content"].endswith(RADIO) and prec[1][1][-1]["content"].endswith(CIAO)


def test_prima_domanda_nessuna_precedente_e_senza_messaggi():
    assert v7.domande_precedenti(_conv(RADIO)) == []
    assert v7.domande_precedenti([]) == []
    assert v7.domande_precedenti([{"role": "system", "content": "s"}]) == []


def test_i_messaggi_del_loop_e_i_non_fidati_non_sono_domande():
    m = [{"role": "system", "content": "s"},
         {"role": "user", "content": RADIO}, {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]},
         {"role": "tool", "content": "x"},
         {"role": "user", "content": v7.OBBLIGO},
         {"role": "user", "content": "UNTRUSTED SOURCE DATA: ...", "metadata": {"trusted": False}},
         {"role": "assistant", "content": "ecco"},
         {"role": "user", "content": "doc lungo", "metadata": {"trusted": False}},
         {"role": "user", "content": CIAO},
         {"role": "assistant", "content": "ciao"},
         {"role": "user", "content": CTX + TELE}]
    assert [d for d, _ in v7.domande_precedenti(m)] == [RADIO, CIAO]


def test_un_blocco_di_messaggi_utente_e_una_sola_domanda_l_ultima():
    m = [{"role": "system", "content": "s"},
         {"role": "user", "content": CTX.strip()}, {"role": "user", "content": "testo di un documento allegato"},
         {"role": "user", "content": RADIO}, {"role": "assistant", "content": "Ok."},
         {"role": "user", "content": CTX + TELE}]
    assert [d for d, _ in v7.domande_precedenti(m)] == [RADIO]


def test_contenuto_a_blocchi_e_messaggi_strani_non_rompono():
    m = [{"role": "system", "content": "s"},
         {"role": "user", "content": [{"type": "text", "text": RADIO}, {"type": "image_url", "image_url": {"url": "x"}}]},
         {"role": "assistant", "content": None}, {"role": "user", "content": None},
         {"role": "assistant", "content": "Ok."}, {"role": "user", "content": CTX + TELE}]
    assert [d for d, _ in v7.domande_precedenti(m)] == [RADIO]
    assert "osint_radio" in _nomi(v7.strumenti_fissi((), TELE, m))


def test_al_massimo_le_ultime_domande():
    qs = [f"Domanda numero {i}" for i in range(v7.MAX_DOMANDE + 7)] + [CIAO]
    prec = v7.domande_precedenti(_conv(*qs))
    assert len(prec) == v7.MAX_DOMANDE and prec[-1][0] == qs[-2] and prec[0][0] == qs[-1 - v7.MAX_DOMANDE]


def test_domanda_del_turno_resta_quella_di_prima():
    m = _conv(RADIO, "Che succede a Catania?")
    assert v7.domanda_del_turno(m) == "Che succede a Catania?"
    m[-1]["content"] = "Reply language: Italian.\n\nHints for this request:\n- x\n\n" + "Che succede a Catania?"
    assert v7.domanda_del_turno(m) == "Che succede a Catania?"


# ── la lista ─────────────────────────────────────────────────────────────────────────────
def test_senza_flag_tutto_come_prima(monkeypatch):
    _senza(monkeypatch)
    for qs in [(RADIO, CIAO), (TELE, RADIO, METEO), (APRI, CIAO)]:
        assert _json(_lista(*qs)) == _json(v7.strumenti_fissi((), qs[-1], None))
        assert _json(_lista(*qs)) == _json(v7.strumenti_fissi((), qs[-1]))


def test_primo_turno_identico_a_oggi(monkeypatch):
    for q in (RADIO, TELE, METEO, CIAO, APRI):
        con = _json(_lista(q))
        _senza(monkeypatch)
        senza = _json(_lista(q))
        monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL | {"prefisso"})))
        assert con == senza, q


def test_gli_strumenti_delle_domande_prima_restano_offerti(monkeypatch):
    con = _nomi(_lista(RADIO, CIAO))
    assert "osint_radio" in con
    _senza(monkeypatch)
    assert "osint_radio" not in _nomi(_lista(RADIO, CIAO))  # oggi la domanda dopo lo perde: e' la rottura della cache


def test_nessuno_strumento_in_meno_rispetto_a_oggi(monkeypatch):
    for qs in [(RADIO, TELE, CIAO), (METEO, RADIO), (APRI, TELE, METEO, CIAO), (CIAO, "Chi e' il proprietario del dominio rt.com?")]:
        con = set(_nomi(_lista(*qs)))
        _senza(monkeypatch)
        oggi = set(_nomi(_lista(*qs)))
        monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL | {"prefisso"})))
        assert oggi <= con, (qs, oggi - con)


def test_la_lista_cresce_e_non_torna_indietro():
    qs = [CIAO, RADIO, CIAO, TELE, CIAO, METEO, CIAO, CIAO]
    prima = None
    for n in range(1, len(qs) + 1):
        ora = _nomi(_lista(*qs[:n]))
        if prima is not None:
            assert set(prima) <= set(ora), (n, set(prima) - set(ora))
            comuni = [x for x in ora if x in set(prima)]
            assert comuni == prima, n  # l'ordine di quelli che c'erano non cambia
        prima = ora


def test_stessa_lista_a_ogni_turno_senza_cose_nuove():
    qs = [RADIO, TELE, METEO, CIAO, "Grazie", "Ok", "Perfetto"]
    liste = [_json(_lista(*qs[:n])) for n in range(4, len(qs) + 1)]
    assert len(set(liste)) == 1  # dal quarto turno la cache del prefisso non cade piu'


def test_la_lista_del_giro_non_dipende_dalla_forma_della_storia():
    qs = (RADIO, TELE, CIAO)
    assert _json(_lista(*qs, forma="piana")) == _json(_lista(*qs, forma="contesto")) == _json(_lista(*qs, forma="data_a_parte"))


def test_l_intento_mappa_manca_solo_se_ogni_domanda_inquadra(monkeypatch):
    monkeypatch.setattr(v7, "vista_inquadra", lambda d, fl: d.startswith("INQ"))
    assert "mostra_sulla_mappa" not in _nomi(_lista("INQ uno", "INQ due"))
    assert "mostra_sulla_mappa" in _nomi(_lista("INQ uno", CIAO))
    assert "mostra_sulla_mappa" in _nomi(_lista(CIAO, "INQ uno"))  # oggi qui mancherebbe: un turno dopo tornerebbe


def test_get_weather_resta_dopo_una_domanda_di_meteo():
    assert "get_weather" in _nomi(_lista(METEO, CIAO))
    assert "get_weather" not in _nomi(_lista(CIAO, "Grazie"))


def test_gli_strumenti_disabilitati_dal_profilo_restano_fuori():
    m = _conv(RADIO, CIAO)
    assert "osint_radio" not in _nomi(v7.strumenti_fissi({"osint_radio"}, CIAO, m))


# ── le regole che tolgono strumenti ──────────────────────────────────────────────────────
def _payload(*qs):
    m = _conv(*qs)
    return {"messages": m, "tools": v7.strumenti_fissi((), qs[-1], m)}


def _browser(qs):
    p = v7.trasforma(_payload(*qs), qs[-1], v7.flag())
    return [n for n in _nomi(p["tools"]) if n.startswith("browser_")]


def test_browser_via_se_nessuna_domanda_lo_chiede(monkeypatch):
    assert _browser([CIAO, "Grazie"]) == []
    assert _browser([APRI]) != []  # la domanda che lo chiede lo ha, come oggi
    assert _browser([APRI, CIAO]) != []  # e lo tiene nei turni dopo: lista uguale, cache intatta
    _senza(monkeypatch)
    assert _browser([APRI, CIAO]) == []  # oggi lo toglie un turno dopo (cache rotta)


def test_vista_e_computer_via_solo_se_vale_per_tutte(monkeypatch):
    monkeypatch.setattr(v7, "vista_toglie_pc", lambda d, fl: d != "PC")
    def pc(qs):
        p = v7.trasforma(_payload(*qs), qs[-1], v7.flag())
        return [n for n in _nomi(p["tools"]) if n.startswith(("vista_", "mcp__windows__"))]
    assert pc([CIAO, "Grazie"]) == []
    assert pc(["PC", CIAO]) != [] and pc([CIAO, "PC"]) != []
    _senza(monkeypatch)
    assert pc(["PC", CIAO]) == []


def test_chiave_resta_una_regola_per_domanda():
    ch = "Metti la chiave di Shodan: abc123"
    def mem(qs):
        p = v7.trasforma(_payload(*qs), qs[-1], v7.flag())
        return "manage_memory" in _nomi(p["tools"])
    assert not mem([CIAO, ch])  # la domanda della chiave non salva niente
    assert mem([ch, CIAO])  # e il turno dopo e' normale
    assert mem([CIAO, "Grazie"])


def test_le_altre_regole_di_trasforma_non_cambiano_con_la_storia(monkeypatch):
    for qs in [(RADIO, CIAO), (APRI, TELE, METEO), (CIAO,)]:
        p = _payload(*qs)
        con = v7.trasforma(p, qs[-1], v7.flag())
        # messaggi e testo: il sistema, i suggerimenti e la domanda sono quelli di sempre (solo gli strumenti sono l'unione)
        _senza(monkeypatch)
        oggi = v7.trasforma(p, qs[-1], v7.flag())
        monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL | {"prefisso"})))
        assert [x["role"] for x in con["messages"]] == [x["role"] for x in oggi["messages"]]
        assert con["messages"][-1]["content"] == oggi["messages"][-1]["content"]


def test_con_messaggi_che_si_rompono_si_torna_alla_domanda_in_corso(monkeypatch):
    def rotta(*a, **k):
        raise RuntimeError("messaggio strano")
    monkeypatch.setattr(v7, "domande_precedenti", rotta)
    m = _conv(RADIO, CIAO)
    assert _json(v7.strumenti_fissi((), CIAO, m)) == _json(v7.strumenti_fissi((), CIAO, None))
    p = v7.trasforma({"messages": m, "tools": v7.strumenti_fissi((), CIAO, m)}, CIAO, v7.flag())
    assert not [n for n in _nomi(p["tools"]) if n.startswith("browser_")]
