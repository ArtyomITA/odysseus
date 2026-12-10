"""Cache (10 dic), flag "coda_fissa" (LEAD #1705, variante B2): con lista_fissa gli strumenti che possono cambiare da una domanda all'altra (vista_*/
mcp__windows__, browser_*, osint_sar con l'enum di sar3) stanno in fondo alla lista, nell'ordine relativo di prima; il resto (base e OSINT) e' un
prefisso uguale in ogni richiesta. Lo stesso insieme di strumenti, un altro ordine. Messaggi finti, nessun modello."""
import json

import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"strumenti", "ricette", "intenti", "browser", "recon", "telecamere", "percorso", "articolo", "meteo2", "radio", "rischio",
      "luogo", "quadro", "cerca", "vista", "chiave", "pulisci", "sar", "segni", "fotocamera", "sar3", "lista_fissa"}
CIAO = "Ciao, come stai?"
METEO = "Che meteo fa a Roma?"
APRI = "Apri il sito https://example.com"
PORTAMI = "portami sulla mappa a Catania"
MALTA = "dimmi i voli sopra Malta"
COPRE = "il radar copre Odessa?"
MAPPA = "Chiudi la scheda dell'aereo"
RADIO = "Ci sono ricevitori KiwiSDR vicino a Roma?"


def _fl(*extra, tolti=()):
    return ",".join(sorted((FL | set(extra)) - set(tolti)))


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("coda_fissa"))


def _senza(monkeypatch, *tolti):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl(tolti=tolti))


def _tr(*qs):
    m = [{"role": "system", "content": "s"}]
    for q in qs[:-1]:
        m += [{"role": "user", "content": CTX + q}, {"role": "assistant", "content": "Ok."}]
    m.append({"role": "user", "content": CTX + qs[-1]})
    return v7.trasforma({"messages": m, "tools": v7.strumenti_fissi((), qs[-1], m)}, qs[-1], v7.flag())


def _nomi(p):
    return [v7._nome(t) for t in p["tools"]]


def _pc(n):
    return n.startswith(("vista_", "mcp__windows__"))


def _json(p):
    return json.dumps(p["tools"], sort_keys=True)


def test_senza_la_flag_l_ordine_e_quello_di_prima(monkeypatch):
    _senza(monkeypatch, "coda_fissa")
    n = _nomi(_tr(CIAO))
    assert n.index("browser_open") < n.index("osint_notizie") < n.index("vista_schermo") < n.index("osint_sar")


def test_stessi_strumenti_in_un_altro_ordine(monkeypatch):
    con = _nomi(_tr(CIAO))
    _senza(monkeypatch, "coda_fissa")
    senza = _nomi(_tr(CIAO))
    assert sorted(con) == sorted(senza) and con != senza
    assert len(con) == len(set(con)) > 40


def test_la_coda_e_vista_poi_browser_poi_sar_e_il_resto_e_un_prefisso():
    n = _nomi(_tr(CIAO))
    assert n[-1] == "osint_sar"
    corpo = n[:-1]
    prefisso = [x for x in corpo if not _pc(x) and not x.startswith("browser_")]
    assert corpo[:len(prefisso)] == prefisso  # tutto il resto prima della coda
    coda = corpo[len(prefisso):]
    assert [x for x in coda if _pc(x)] == coda[:15] and all(x.startswith("browser_") for x in coda[15:])
    assert len(prefisso) > 25


def test_l_ordine_relativo_dentro_ogni_gruppo_e_quello_di_prima(monkeypatch):
    con = _nomi(_tr(CIAO))
    _senza(monkeypatch, "coda_fissa")
    senza = _nomi(_tr(CIAO))
    for gruppo in (lambda x: not _pc(x) and not x.startswith("browser_") and x != "osint_sar", _pc, lambda x: x.startswith("browser_")):
        assert [x for x in con if gruppo(x)] == [x for x in senza if gruppo(x)]


def test_il_prefisso_e_uguale_per_ogni_domanda_e_conversazione():
    qs = [CIAO, METEO, APRI, PORTAMI, MALTA, COPRE, RADIO, "Grazie"]
    prefissi = set()
    for q in qs:
        t = _tr(q)["tools"]
        prefissi.add(json.dumps([x for x in t if not _pc(v7._nome(x)) and not v7._nome(x).startswith("browser_") and v7._nome(x) != "osint_sar"], sort_keys=True))
    assert len(prefissi) == 1


def test_l_enum_di_sar3_cambia_solo_l_ultimo_strumento():
    a = _tr(CIAO, PORTAMI)["tools"]
    b = _tr(CIAO, PORTAMI, MALTA)["tools"]
    c = _tr(CIAO, PORTAMI, MALTA, COPRE)["tools"]
    assert json.dumps(a[:-1], sort_keys=True) == json.dumps(b[:-1], sort_keys=True) == json.dumps(c[:-1], sort_keys=True)
    assert v7._nome(a[-1]) == "osint_sar"


def test_con_fissa_pc_il_browser_entra_in_coda_e_il_prefisso_resta(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("coda_fissa", "fissa_pc"))
    prima = _tr(CIAO)["tools"]
    dopo = _tr(CIAO, APRI)["tools"]
    assert not any(v7._nome(t).startswith("browser_") for t in prima)
    assert len(dopo) == len(prima) + 7
    n = [v7._nome(t) for t in dopo]
    assert n[-1] == "osint_sar" and all(x.startswith("browser_") for x in n[-8:-1])
    # tutto cio' che sta prima dei browser (OSINT e vista) e' identico: la cache li tiene
    assert json.dumps(prima[:-1], sort_keys=True) == json.dumps(dopo[:-8], sort_keys=True)
    assert json.dumps(_tr(CIAO, APRI, METEO)["tools"], sort_keys=True) == json.dumps(dopo, sort_keys=True)


def test_una_domanda_della_mappa_toglie_la_famiglia_vista_e_la_coda_e_solo_sar(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("coda_fissa", "fissa_pc"))
    n = _nomi(_tr(MAPPA))
    assert n[-1] == "osint_sar" and not any(_pc(x) or x.startswith("browser_") for x in n) and len(n) == len(_nomi(_tr(CIAO))) - 15


def test_con_sar_unione_la_lista_non_cambia_da_una_domanda_senza_verbo_in_poi(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("coda_fissa", "fissa_pc", "sar_unione"))
    seq = [CIAO, PORTAMI, MALTA, COPRE, "Grazie", "sorveglia Odessa col radar"]
    liste = [_json(_tr(*seq[:k])) for k in range(1, len(seq) + 1)]
    assert len(set(liste)) == 1


def test_senza_lista_fissa_la_flag_non_fa_niente(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("coda_fissa", tolti=("lista_fissa",)))
    con = json.dumps(_tr(CIAO, APRI), sort_keys=True)
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl(tolti=("lista_fissa",)))
    assert con == json.dumps(_tr(CIAO, APRI), sort_keys=True)


def test_le_ricette_e_il_testo_dei_turni_non_cambiano(monkeypatch):
    for qs in [(CIAO, APRI), (METEO, COPRE), (RADIO, PORTAMI)]:
        con = _tr(*qs)["messages"]
        _senza(monkeypatch, "coda_fissa")
        senza = _tr(*qs)["messages"]
        monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("coda_fissa"))
        assert con == senza, qs


def test_i_disabilitati_e_gli_strumenti_che_mancano_non_rompono_l_ordine():
    m = [{"role": "system", "content": "s"}, {"role": "user", "content": CTX + CIAO}]
    p = v7.trasforma({"messages": m, "tools": v7.strumenti_fissi({"osint_sar", "browser_open"}, CIAO, m)}, CIAO, v7.flag())
    n = _nomi(p)
    assert "osint_sar" not in n and "browser_open" not in n and not n[-1].startswith("osint_sar")
    assert v7._coda_in_fondo([{"function": {"name": "a"}}, {"type": "x"}]) == [{"function": {"name": "a"}}, {"type": "x"}]
