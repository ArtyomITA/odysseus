"""Cache (11 dic, LEAD #1949), flag "lista_congelata": la lista degli strumenti per conversazione. Turno 1 = la selezione di oggi (stessa lista,
stesso ordine); dal turno 2 l'unione delle domande della conversazione NELL'ORDINE DI PRIMA COMPARSA, cosi' uno strumento che entra va in
coda e la lista di prima e' sempre un prefisso di quella nuova; i turni di sola chiusura ("grazie") restano con la lista di oggi.
Messaggi finti, nessun modello."""
import json

import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"strumenti", "ricette", "intenti", "browser", "recon", "telecamere", "percorso", "articolo", "meteo2", "radio", "rischio",
      "luogo", "quadro", "cerca", "vista", "chiave", "pulisci"}
Q1 = "Che sta succedendo a Catania?"
Q2 = "Ci sono terremoti oggi in Italia?"
RADIO = "Ci sono ricevitori KiwiSDR vicino a Roma?"
METEO = "Che tempo fa a Roma?"


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL | {"lista_congelata"})))


def _senza(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


def _conv(*qs):
    m = [{"role": "system", "content": "s"}]
    for q in qs[:-1]:
        m += [{"role": "user", "content": q}, {"role": "assistant", "content": "Ok."}]
    m.append({"role": "user", "content": CTX + qs[-1]})
    return m


def _lista(*qs):
    return v7.strumenti_fissi((), qs[-1], _conv(*qs))


def _nomi(lista):
    return [v7._nome(t) for t in lista]


def test_la_flag_accende_sar_unione_e_storia_aggiunte():
    assert {"lista_congelata", "sar_unione", "storia_aggiunte"} <= v7.flag()


def test_turno_1_e_la_lista_di_oggi(monkeypatch):
    con = json.dumps(_lista(Q1), sort_keys=True)
    _senza(monkeypatch)
    assert con == json.dumps(_lista(Q1), sort_keys=True)


def test_senza_storia_e_la_lista_di_oggi(monkeypatch):
    con = _nomi(v7.strumenti_fissi((), RADIO, None))
    _senza(monkeypatch)
    assert con == _nomi(v7.strumenti_fissi((), RADIO, None))


@pytest.mark.parametrize("seq", [(Q1, Q2, RADIO), (Q1, RADIO, METEO), (Q1, Q2, RADIO, METEO), (RADIO, Q1, METEO, Q2)])
def test_la_lista_di_prima_e_sempre_un_prefisso_di_quella_nuova(seq):
    prima = None
    for k in range(1, len(seq) + 1):
        ora = _nomi(_lista(*seq[:k]))
        if prima is not None:
            assert ora[:len(prima)] == prima, (k, set(prima) - set(ora), [n for n in ora if n not in prima])
        prima = ora


def test_uno_strumento_nuovo_va_in_coda_e_resta():
    a = _nomi(_lista(Q1, Q2))
    b = _nomi(_lista(Q1, Q2, RADIO))
    assert "osint_radio" not in a and b[-1] == "osint_radio" and b[:-1] == a
    # e la domanda dopo, che non lo chiede, lo tiene al suo posto
    c = _nomi(_lista(Q1, Q2, RADIO, Q2))
    assert c[:len(b)] == b


def test_la_base_perde_gli_strumenti_che_la_lista_congelata_tiene(monkeypatch):
    seq = (Q1, Q2, RADIO, Q2)
    con = _nomi(_lista(*seq))
    _senza(monkeypatch)
    base = _nomi(_lista(*seq))
    assert "osint_radio" in con and "osint_radio" not in base  # il motivo della flag, e il suo costo: la lista e' piu' lunga dal turno 2
    assert set(base) <= set(con)  # niente strumenti in meno rispetto alla base


@pytest.mark.parametrize("d", ["Grazie", "grazie, per oggi e' tutto", "Ok grazie!", "thanks, that's all", "Perfetto, grazie mille", "ciao, grazie"])
def test_chiusure_riconosciute(d):
    assert v7._e_chiusura(d)


@pytest.mark.parametrize("d", ["", "Grazie, mostrami le navi a Odessa", "Ci sono ricevitori KiwiSDR vicino a Roma?", "per oggi", "mostrami tutto",
                               "grazie " + "grazie " * 8])
def test_non_sono_chiusure(d):
    assert not v7._e_chiusura(d)


def _payload(*qs, scelta="required"):
    p = {"messages": _conv(*qs), "tools": _lista(*qs), "max_tokens": 4096}
    if scelta:
        p["tool_choice"] = scelta
    return p


def _trasforma(p, d, monkeypatch=None, senza=False):
    if senza:
        _senza(monkeypatch)
    return v7.trasforma(p, d, v7.flag())


def test_chiusura_tiene_la_lista_e_manda_tool_choice_none():
    seq = (Q1, RADIO, "grazie, per oggi e' tutto")
    p = _payload(*seq, scelta=None)
    r = _trasforma(p, seq[-1])
    assert r["tool_choice"] == "none"
    assert "osint_radio" in _nomi(r["tools"])  # gli strumenti della storia restano scritti (la cache)


def test_chiusura_senza_la_flag_resta_come_oggi(monkeypatch):
    seq = (Q1, RADIO, "grazie, per oggi e' tutto")
    r = _trasforma(_payload(*seq, scelta=None), seq[-1], monkeypatch, senza=True)
    assert "tool_choice" not in r


@pytest.mark.parametrize("seq", [(Q1, RADIO, "Grazie, mostrami le navi a Odessa"), (Q1, Q2, METEO), ("grazie, per oggi e' tutto",)])
def test_altri_turni_non_hanno_tool_choice_none(seq):
    r = _trasforma(_payload(*seq, scelta=None), seq[-1])
    assert r.get("tool_choice") != "none"
