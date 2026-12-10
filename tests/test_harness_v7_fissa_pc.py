"""Cache (10 dic), variante C: flag "fissa_pc" insieme a "lista_fissa" = la lista fissa, ma browser_* e vista_*/mcp__windows__ escono DAVVERO
dalla lista se nessuna domanda della conversazione (le precedenti e questa) li vuole, con le regole di oggi (_NAVIGA, vista_toglie_pc);
quando una domanda li vuole entrano e restano (una rottura della cache per ingresso). Le ricette restano quelle della sola domanda.
Senza "lista_fissa" la flag non fa niente. Messaggi finti, nessun modello."""
import json

import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"strumenti", "ricette", "intenti", "browser", "recon", "telecamere", "percorso", "articolo", "meteo2", "radio", "rischio",
      "luogo", "quadro", "cerca", "vista", "chiave", "pulisci", "sar", "segni", "fotocamera"}
RADIO = "Ci sono ricevitori KiwiSDR vicino a Roma?"
TELE = "Mostrami le telecamere pubbliche a Roma"
METEO = "Che meteo fa a Roma?"
CIAO = "Ciao, come stai?"
APRI = "Apri il sito https://example.com"
CYBER = "Chi e' il proprietario del dominio rt.com?"
SCHERMO = "Fammi uno screenshot dello schermo"
MAPPA = "Chiudi la scheda dell'aereo"
MAPPA2 = "Quali pin ho messo sulla mappa?"
SENZA_PC = [CIAO, METEO, RADIO, TELE, CYBER, "Che succede a Catania?", "Grazie", SCHERMO]


def _fl(*extra, tolti=()):
    return ",".join(sorted((FL | set(extra)) - set(tolti)))


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa", "fissa_pc"))


def _solo_fissa(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa"))


def _conv(*qs):
    m = [{"role": "system", "content": "s"}]
    for q in qs[:-1]:
        m += [{"role": "user", "content": CTX + q}, {"role": "assistant", "content": "Ok."}]
    m.append({"role": "user", "content": CTX + qs[-1]})
    return m


def _tr(*qs):
    m = _conv(*qs)
    return v7.trasforma({"messages": m, "tools": v7.strumenti_fissi((), qs[-1], m)}, qs[-1], v7.flag())


def _nomi(p):
    return [v7._nome(t) for t in p["tools"]]


def _browser(nomi):
    return [x for x in nomi if x.startswith("browser_")]


def _vista(nomi):
    return [x for x in nomi if x.startswith(("vista_", "mcp__windows__"))]


def _json(p):
    return json.dumps(p["tools"], sort_keys=True)


# ── la lista ─────────────────────────────────────────────────────────────────────────────
def test_senza_domande_di_pc_niente_browser_e_una_lista_sola():
    for q in SENZA_PC:
        n = _nomi(_tr(q))
        assert _browser(n) == [], q
        assert _vista(n), q  # come oggi: vista_*/mcp__windows__ ci sono, salvo sulle domande della mappa
    assert len({_json(_tr(q)) for q in SENZA_PC}) == 1


def test_la_lista_senza_pc_e_la_lista_fissa_meno_i_browser(monkeypatch):
    _solo_fissa(monkeypatch)
    piena = _nomi(_tr(CIAO))
    assert len(_browser(piena)) == 7
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa", "fissa_pc"))
    assert _nomi(_tr(CIAO)) == [x for x in piena if not x.startswith("browser_")]  # stesso ordine, niente altro in meno


def test_una_domanda_che_li_vuole_li_fa_entrare(monkeypatch):
    _solo_fissa(monkeypatch)
    piena = _json(_tr(APRI))
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa", "fissa_pc"))
    assert len(_browser(_nomi(_tr(APRI)))) == 7
    assert _json(_tr(APRI)) == piena  # con la richiesta e' la lista fissa intera


def test_poi_restano_per_le_domande_dopo():
    entrata = _json(_tr(APRI))
    assert _json(_tr(APRI, CIAO)) == entrata
    assert _json(_tr(APRI, CIAO, METEO)) == entrata
    assert _json(_tr(CIAO, APRI)) == entrata
    assert _json(_tr(CIAO, METEO, APRI, RADIO)) == entrata


def test_una_sola_rottura_per_conversazione():
    qs = [CIAO, METEO, APRI, CIAO, RADIO, "Grazie"]
    liste = [_json(_tr(*qs[:k])) for k in range(1, len(qs) + 1)]
    cambi = sum(1 for a, b in zip(liste, liste[1:]) if a != b)
    assert cambi == 1


def test_una_domanda_sulla_mappa_toglie_vista_come_oggi_e_torna_con_la_prossima():
    assert v7.vista_toglie_pc(MAPPA, v7.flag()), "la domanda di prova non e' una domanda della mappa"
    n = _nomi(_tr(MAPPA))
    assert _vista(n) == [] and _browser(n) == []
    assert _nomi(_tr(MAPPA, MAPPA2)) == n  # tutte domande della mappa: resta fuori
    senza_browser = [x for x in _nomi(_tr(CIAO)) if not x.startswith("browser_")]
    assert _nomi(_tr(MAPPA, CIAO)) == senza_browser  # una domanda senza la regola: vista torna
    assert _nomi(_tr(CIAO, MAPPA)) == senza_browser  # e con una domanda "normale" prima, resta


def test_la_domanda_di_pc_con_le_parole_giuste_tiene_vista_anche_sulla_mappa():
    q = "Apri la scheda dell'aereo e fai uno screenshot dello schermo"
    assert not v7.vista_toglie_pc(q, v7.flag())
    assert _vista(_nomi(_tr(q)))


# ── invarianti ───────────────────────────────────────────────────────────────────────────
def test_senza_lista_fissa_la_flag_non_fa_niente(monkeypatch):
    for q in [CIAO, APRI, MAPPA, RADIO]:
        monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("fissa_pc"))
        con = _tr(CIAO, q)
        monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl())
        senza = _tr(CIAO, q)
        assert json.dumps(con, sort_keys=True) == json.dumps(senza, sort_keys=True), q


def test_le_ricette_restano_quelle_della_domanda(monkeypatch):
    conversazioni = [(APRI, CIAO), (CIAO, RADIO), (RADIO, CIAO), (APRI, TELE), (CIAO, APRI), (MAPPA, CIAO)]
    for qs in conversazioni:
        con = _tr(*qs)["messages"][-1]["content"]
        _solo_fissa(monkeypatch)
        senza = _tr(*qs)["messages"][-1]["content"]
        monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa", "fissa_pc"))
        assert con == senza, qs


def test_il_sistema_resta_uguale_finche_la_lista_e_la_stessa():
    m = [_tr(q)["messages"][0]["content"] for q in SENZA_PC]
    assert len(set(m)) == 1


def test_se_le_domande_prima_non_si_leggono_conta_solo_questa(monkeypatch):
    def rotta(*a, **k):
        raise RuntimeError("strano")
    monkeypatch.setattr(v7, "domande_precedenti", rotta)
    assert _browser(_nomi(_tr(APRI, CIAO))) == []  # come senza la flag: solo la domanda in corso
    assert len(_browser(_nomi(_tr(CIAO, APRI)))) == 7


def test_i_disabilitati_del_profilo_restano_fuori():
    m = _conv(CIAO)
    p = v7.trasforma({"messages": m, "tools": v7.strumenti_fissi({"osint_radio", "browser_open"}, CIAO, m)}, CIAO, v7.flag())
    n = _nomi(p)
    assert "osint_radio" not in n and "browser_open" not in n


def test_chiave_e_appunti_cambiano_ancora_la_lista_per_quella_domanda(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa", "fissa_pc", "appunti"))
    n = _nomi(_tr("Metti la chiave di Shodan: abc123"))
    assert "manage_memory" not in n and "osint_recon" not in n
    assert "manage_memory" in _nomi(_tr(CIAO, "Metti la chiave di Shodan: abc123", CIAO))
