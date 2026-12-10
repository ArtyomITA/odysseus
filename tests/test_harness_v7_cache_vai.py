"""Cache (A "prefisso", B "lista_fissa") insieme a "portami sulla mappa a X" (catania-ody): i due rami toccano la stessa coda di
strumenti_fissi. Qui si prova l'unione: la ricetta e la lista della domanda restano quelle del ramo catania, la lista fissa non cambia."""
import json

import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"strumenti", "ricette", "intenti", "zona_mappa"}
VAI = "Portami sulla mappa a Catania"
NAVI = "Mostrami le navi a Catania sulla mappa"
EVID = "Evidenzia le notizie di Catania sulla mappa"
RIGA_EVIDENZIA = "azione='evidenzia'"


def _fl(*extra):
    return ",".join(sorted(FL | set(extra)))


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl())


def _conv(*qs):
    m = [{"role": "system", "content": "s"}]
    for q in qs[:-1]:
        m += [{"role": "user", "content": CTX + q}, {"role": "assistant", "content": "Ok."}]
    m.append({"role": "user", "content": CTX + qs[-1]})
    return m


def _nomi(lista):
    return {v7._nome(t) for t in lista}


def _suggerimenti(*qs):
    m = _conv(*qs)
    p = v7.trasforma({"messages": m, "tools": v7.strumenti_fissi((), qs[-1], m)}, qs[-1], v7.flag())
    c = str(p["messages"][-1]["content"])
    return [r for r in (c[c.find("Hints for this request:"):].split("\n")[1:] if "Hints for this request:" in c else []) if r.startswith("- ")]


# ── lista_fissa: la lista e' una, la ricetta resta quella della domanda ───────────────────────────────
def test_lista_fissa_stessa_lista_con_la_domanda_portami_a(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa"))
    m = _conv(VAI)
    assert json.dumps(v7.strumenti_fissi((), VAI, m), sort_keys=True) == json.dumps(v7.strumenti_fissi((), NAVI, _conv(NAVI)), sort_keys=True)
    assert {"osint_zona", "mostra_sulla_mappa"} <= _nomi(v7.strumenti_fissi((), VAI, m))


def test_lista_fissa_ricetta_vai_a_per_prima_e_senza_evidenzia(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa"))
    righe = _suggerimenti(VAI)
    assert righe[0] == v7.RICETTA_VAI_A
    assert not any(RIGA_EVIDENZIA in r for r in righe)


def test_lista_fissa_il_testo_del_turno_e_quello_di_oggi(monkeypatch):
    oggi = _suggerimenti(VAI)  # senza lista_fissa
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa"))
    assert _suggerimenti(VAI) == oggi


@pytest.mark.parametrize("dom", [NAVI, EVID, "Cosa succede a Catania?"])
def test_lista_fissa_le_altre_domande_senza_ricetta_vai_a(monkeypatch, dom):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa"))
    assert v7.RICETTA_VAI_A not in _suggerimenti(dom)


def test_lista_fissa_senza_osint_zona_nella_domanda_niente_ricetta(monkeypatch):
    # la lista fissa ha osint_zona sempre: la ricetta dipende da cosa la domanda, da sola, fa offrire (come oggi)
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa"))
    monkeypatch.setattr(v7, "vuole_andare_a", lambda d, fl: True)
    monkeypatch.setattr(v7, "_lista_domanda", lambda via, dom, m, cp: [t for t in v7._base_strumenti(via) if v7._nome(t) != "osint_zona"])
    assert v7.RICETTA_VAI_A not in _suggerimenti("Ciao")


# ── prefisso: l'intento mappa esce solo se TUTTE le domande sono "inquadra" o "portami a" ───────────────
def test_prefisso_portami_a_da_solo_senza_intento(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("prefisso"))
    assert "mostra_sulla_mappa" not in _nomi(v7.strumenti_fissi((), VAI, _conv(VAI)))
    assert "mostra_sulla_mappa" not in _nomi(v7.strumenti_fissi((), VAI, _conv(VAI, VAI)))  # due "portami a": ancora fuori


def test_prefisso_dopo_una_domanda_di_evidenziare_l_intento_resta(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("prefisso"))
    assert "mostra_sulla_mappa" in _nomi(v7.strumenti_fissi((), VAI, _conv(NAVI, VAI)))
    assert "mostra_sulla_mappa" in _nomi(v7.strumenti_fissi((), NAVI, _conv(VAI, NAVI)))


def test_prefisso_la_ricetta_vai_a_resta_alla_domanda_giusta(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("prefisso"))
    assert _suggerimenti(NAVI, VAI)[0] == v7.RICETTA_VAI_A
    assert v7.RICETTA_VAI_A not in _suggerimenti(VAI, NAVI)


def test_senza_cache_come_catania():
    # nessuna delle due flag: la lista di "portami a" e' quella del ramo catania (niente mostra_sulla_mappa) e la ricetta e' per prima
    assert "mostra_sulla_mappa" not in _nomi(v7.strumenti_fissi((), VAI, _conv(NAVI, VAI)))
    assert _suggerimenti(VAI)[0] == v7.RICETTA_VAI_A
