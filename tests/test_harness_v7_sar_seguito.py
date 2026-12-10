"""U84 della VERIFICA T27: dopo una domanda sul radar, "e vicino a Odessa ce ne sono?" e' la stessa domanda su un altro posto.
La riga compare solo con sar3, solo dopo una chiamata di osint_sar sulle anomalie, solo per un seguito breve che comincia con "e"
e da solo non chiama nessuno strumento 4b. Messaggi finti, nessun modello."""
import json

import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"ricette", "strumenti", "storia", "sar", "sar3"}


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL)))


def _chiamata(nome, **arg):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function",
                                                              "function": {"name": nome, "arguments": json.dumps(arg)}}]}


def _storia(nome="osint_sar", **arg):
    return [{"role": "user", "content": CTX + "ci sono anomalie radar a Kherson?"}, _chiamata(nome, **({"azione": "anomalie", "luogo": "Kherson"} if not arg else arg)),
            {"role": "tool", "tool_call_id": "c1", "content": "{}"}, {"role": "assistant", "content": "Nessuna anomalia radar a Kherson."}]


def _m(dom, prima):
    return [{"role": "system", "content": "s"}, *prima, {"role": "user", "content": CTX + dom}]


@pytest.mark.parametrize("dom", ["E vicino a Odessa ce ne sono?", "e a Mykolaiv?", "And near Odessa?", "Anche a Kherson?",
                                 "E il radar vede qualcosa a Odessa?"])
def test_il_seguito_breve_dopo_il_radar_chiama_osint_sar(dom):
    righe = v7.righe_storia(_m(dom, _storia()), dom)
    assert len(righe) == 1 and "osint_sar(azione='anomalie', luogo=that place)" in righe[0]
    assert "never say 'no radar anomalies'" in righe[0]


def test_la_riga_arriva_nei_suggerimenti_del_turno():
    dom = "E vicino a Odessa ce ne sono?"
    p = v7.trasforma({"messages": _m(dom, _storia()), "tools": []}, dom, v7.flag())
    assert "osint_sar(azione='anomalie', luogo=that place)" in str(p["messages"][-1]["content"])


@pytest.mark.parametrize("dom, prima", [
    ("E vicino a Odessa ce ne sono?", []),  # niente storia
    ("E vicino a Odessa ce ne sono?", _storia("osint_zona", luogo="Kherson")),  # l'ultima chiamata non e' radar
    ("E vicino a Odessa ce ne sono?", _storia("osint_sar", azione="aree")),  # azione diversa dalle anomalie
    ("Vicino a Odessa ce ne sono?", _storia()),  # non comincia con "e"
    ("E vicino a Odessa ci sono anomalie radar?", _storia()),  # nomina gia' il radar: ci pensa la ricetta di sempre
    ("E che tempo fa vicino a Odessa e quanto e' lontana da Kherson e cosa dicono i giornali di oggi?", _storia()),  # troppo lunga
    ("E le notizie di Odessa?", _storia()),  # un seguito, ma di un altro argomento
])
def test_negli_altri_casi_niente_riga(dom, prima):
    assert v7.righe_storia(_m(dom, prima), dom) == []


def test_senza_sar3_resta_quello_di_prima(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", ",".join(sorted(FL - {"sar3"})))
    dom = "E vicino a Odessa ce ne sono?"
    assert v7.righe_storia(_m(dom, _storia()), dom) == []


def test_argomenti_rotti_non_rompono_il_giro():
    dom = "E vicino a Odessa ce ne sono?"
    rotta = _storia()
    rotta[1]["tool_calls"][0]["function"]["arguments"] = "{non json"
    assert isinstance(v7.righe_storia(_m(dom, rotta), dom), list)
