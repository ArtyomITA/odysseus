"""Cache (10 dic), flag "sar_unione" (REVISORE #1702): con lista_fissa e sar3 l'enum dell'azione di osint_sar cambiava a ogni domanda col verbo
(2 rotture della cache per domanda: quella col verbo e quella dopo). Con la flag si restringe solo se OGNI domanda della conversazione ha un
verbo, alle azioni di tutte; con una domanda senza verbo resta l'enum pieno. Messaggi finti, nessun modello."""
import json

import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"strumenti", "ricette", "intenti", "browser", "recon", "telecamere", "percorso", "articolo", "meteo2", "radio", "rischio",
      "luogo", "quadro", "cerca", "vista", "chiave", "pulisci", "sar", "segni", "fotocamera", "sar3", "lista_fissa"}
CATANIA = "Che sta succedendo a Catania?"
PORTAMI = "portami sulla mappa a Catania"
MALTA = "dimmi i voli sopra Malta"
COPRE = "il radar copre Odessa?"
SORVEGLIA = "sorveglia Odessa col radar"
GRAZIE = "Grazie"


def _fl(*extra, tolti=()):
    return ",".join(sorted((FL | set(extra)) - set(tolti)))


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("sar_unione"))


def _senza(monkeypatch, *tolti):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl(tolti=tolti))


def _conv(*qs):
    m = [{"role": "system", "content": "s"}]
    for q in qs[:-1]:
        m += [{"role": "user", "content": CTX + q}, {"role": "assistant", "content": "Ok."}]
    m.append({"role": "user", "content": CTX + qs[-1]})
    return m


def _tr(*qs):
    m = _conv(*qs)
    return v7.trasforma({"messages": m, "tools": v7.strumenti_fissi((), qs[-1], m)}, qs[-1], v7.flag())


def _sar(p):
    return next(t for t in p["tools"] if v7._nome(t) == "osint_sar")


def _enum(*qs):
    return _sar(_tr(*qs))["function"]["parameters"]["properties"]["azione"]["enum"]


def _json(p):
    return json.dumps(p["tools"], sort_keys=True)


def test_senza_la_flag_l_enum_cambia_a_ogni_domanda_col_verbo(monkeypatch):
    _senza(monkeypatch, "sar_unione")
    assert len(_enum(CATANIA)) == 9
    assert set(_enum(CATANIA, PORTAMI)) == {"aree", "centra"}
    assert len(_enum(CATANIA, PORTAMI, MALTA)) == 9
    assert _json(_tr(CATANIA, PORTAMI)) != _json(_tr(CATANIA, PORTAMI, MALTA))  # la rottura che REVISORE ha misurato


def test_con_una_domanda_senza_verbo_l_enum_resta_pieno_e_la_lista_non_cambia():
    seq = [CATANIA, PORTAMI, MALTA, COPRE, GRAZIE, SORVEGLIA, "e a Gaza?"]
    liste = [_json(_tr(*seq[:k])) for k in range(1, len(seq) + 1)]
    assert len(set(liste)) == 1
    assert len(_enum(*seq)) == 9


def test_con_sole_domande_col_verbo_l_enum_e_l_unione_delle_loro_azioni():
    assert set(_enum(PORTAMI)) == {"aree", "centra"}  # primo turno: come senza la flag
    assert set(_enum(PORTAMI, COPRE)) == {"aree", "centra", "copertura", "scene"}
    assert set(_enum(PORTAMI, COPRE, SORVEGLIA)) == {"aree", "centra", "copertura", "scene", "aggiungi_area", "sorveglia"}
    # l'ordine e' quello dello schema pieno
    pieno = _enum(CATANIA)
    e = _enum(PORTAMI, COPRE)
    assert e == [a for a in pieno if a in e]


def test_una_domanda_senza_verbo_dopo_i_verbi_apre_l_enum_una_volta_sola():
    seq = [PORTAMI, COPRE, MALTA, PORTAMI, GRAZIE]
    liste = [_json(_tr(*seq[:k])) for k in range(1, len(seq) + 1)]
    cambi = sum(1 for a, b in zip(liste, liste[1:]) if a != b)
    assert cambi == 2  # PORTAMI -> +COPRE (cresce) -> +MALTA (pieno), poi stabile
    assert len(_enum(*seq)) == 9


def test_la_riga_di_ricetta_del_verbo_resta_per_domanda(monkeypatch):
    q = "Does the SAR radar cover Odessa?"  # nomina il SAR: osint_sar e' tra gli strumenti della domanda, quindi la riga del verbo c'e'
    con = _tr(CATANIA, q)["messages"][-1]["content"]
    enum_con = _enum(CATANIA, q)
    _senza(monkeypatch, "sar_unione")
    senza = _tr(CATANIA, q)["messages"][-1]["content"]
    assert con == senza
    assert "Radar coverage or passes exist only for a registered area" in con  # la riga e' quella del verbo, anche con l'enum pieno
    assert len(enum_con) == 9 and len(_enum(CATANIA, q)) == 3  # con la flag pieno, senza ristretto


def test_cambia_solo_lo_schema_di_osint_sar():
    con = _tr(PORTAMI, COPRE)
    senza_flag = _tr(COPRE)  # stessa domanda in corso, enum ristretto alle sole sue azioni
    altri = lambda p: [json.dumps(t, sort_keys=True) for t in p["tools"] if v7._nome(t) != "osint_sar"]
    assert altri(con) == altri(senza_flag)
    a = json.loads(json.dumps(_sar(con)))
    b = json.loads(json.dumps(_sar(senza_flag)))
    a["function"]["parameters"]["properties"]["azione"].pop("enum")
    b["function"]["parameters"]["properties"]["azione"].pop("enum")
    assert a == b


def test_senza_lista_fissa_o_senza_sar3_la_flag_non_fa_niente(monkeypatch):
    for tolti in (("lista_fissa",), ("sar3",)):
        monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("sar_unione", tolti=tolti))
        con = json.dumps(_tr(CATANIA, PORTAMI), sort_keys=True)
        monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl(tolti=tolti))
        assert con == json.dumps(_tr(CATANIA, PORTAMI), sort_keys=True), tolti


def test_se_le_domande_prima_non_si_leggono_vale_il_verbo_della_domanda_in_corso(monkeypatch):
    def rotta(*a, **k):
        raise RuntimeError("strano")
    monkeypatch.setattr(v7, "domande_precedenti", rotta)
    assert set(_enum(CATANIA, PORTAMI)) == {"aree", "centra"}  # come senza la flag


def test_il_primo_turno_e_uguale_a_senza_la_flag(monkeypatch):
    for q in (PORTAMI, COPRE, SORVEGLIA, CATANIA):
        con = _json(_tr(q))
        _senza(monkeypatch, "sar_unione")
        assert con == _json(_tr(q)), q
        monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("sar_unione"))
