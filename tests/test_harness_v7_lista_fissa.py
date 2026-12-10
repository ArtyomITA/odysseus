"""Cache (10 dic), variante B: flag "lista_fissa" = UNA lista di strumenti per ogni domanda e ogni conversazione (la base, get_weather
e ogni gruppo opzionale con la flag accesa), cosi' il prefisso del prompt non cambia mai e resta in cache anche fra conversazioni.
Nessuno strumento tolto salvo i `disabilitati` del profilo; le ricette restano quelle della domanda (come con la lista di oggi);
chiave, mercati, appunti e sar3 cambiano ancora la lista per una domanda. Senza flag tutto come prima. Messaggi finti, nessun modello."""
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
CHIAVE = "Metti la chiave di Shodan: abc123"
DOMANDE = [RADIO, TELE, METEO, CIAO, APRI, CYBER, "Che succede a Catania?", "Grazie"]


def _fl(*extra, tolti=()):
    return ",".join(sorted((FL | set(extra)) - set(tolti)))


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa"))


def _senza(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl())


def _conv(*qs):
    m = [{"role": "system", "content": "s"}]
    for q in qs[:-1]:
        m += [{"role": "user", "content": CTX + q}, {"role": "assistant", "content": "Ok."}]
    m.append({"role": "user", "content": CTX + qs[-1]})
    return m


def _lista(*qs, via=()):
    return v7.strumenti_fissi(via, qs[-1], _conv(*qs))


def _nomi(lista):
    return [v7._nome(t) for t in lista]


def _json(lista):
    return json.dumps(lista, sort_keys=True)


# ── la lista ─────────────────────────────────────────────────────────────────────────────
def test_stessa_lista_per_ogni_domanda_dal_primo_turno():
    prima = _json(_lista(CIAO))
    for q in DOMANDE:
        assert _json(_lista(q)) == prima, q


def test_stessa_lista_a_ogni_turno_e_in_ogni_conversazione():
    prima = _json(_lista(CIAO))
    for qs in [(RADIO, TELE), (TELE, RADIO, METEO), (APRI, CYBER, CIAO), tuple(DOMANDE)]:
        assert _json(_lista(*qs)) == prima, qs
    assert _json(v7.strumenti_fissi((), "x", None)) == prima  # anche senza messaggi


def test_ogni_gruppo_con_la_sua_flag_acceso_e_c_e_gia_al_primo_turno():
    n = _nomi(_lista(CIAO))
    for atteso in ("osint_recon", "osint_cyber", v7._NOME_CAMERE, v7._NOME_ARTICOLO, v7._NOME_PERCORSO, "osint_radio", "osint_rischio",
                   "osint_luogo", "osint_quadro", "osint_cerca", "osint_vista", "osint_sar", "osint_segni", "mostra_sulla_mappa",
                   "get_weather"):
        assert atteso in n, atteso
    assert len(n) == len(set(n))  # nessun doppione


def test_le_famiglie_con_la_flag_spenta_non_ci_sono():
    n = _nomi(_lista(CIAO))
    assert "osint_mesh" not in n and "osint_sorveglianza" not in n and "osint_storico" not in n  # flag non accese in FL


def test_tutto_quello_che_dava_oggi_c_e_anche_qui(monkeypatch):
    fissa = set(_nomi(_lista(CIAO)))
    _senza(monkeypatch)
    for q in DOMANDE:
        oggi = set(_nomi(_lista(q)))
        assert oggi <= fissa, (q, oggi - fissa)


def test_gli_strumenti_disabilitati_dal_profilo_restano_fuori():
    n = _nomi(_lista(CIAO, via={"osint_radio", "get_weather", "osint_recon"}))
    assert "osint_radio" not in n and "get_weather" not in n and "osint_recon" not in n
    assert "osint_cyber" in n


def test_ordine_delle_cose_di_base_come_oggi(monkeypatch):
    fissa = _nomi(_lista(CIAO))
    _senza(monkeypatch)
    base = [n for n in _nomi(_lista(CIAO)) if n not in ("get_weather", "mostra_sulla_mappa")]
    assert [n for n in fissa if n in set(base)] == base


def test_senza_flag_la_lista_e_quella_di_oggi(monkeypatch):
    _senza(monkeypatch)
    assert len({_json(_lista(q)) for q in DOMANDE}) > 1  # oggi cambia da una domanda all'altra: e' la rottura della cache
    for q in DOMANDE:
        assert _json(_lista(q)) == _json(v7.strumenti_fissi((), q, None))


def test_lista_fissa_vince_su_prefisso(monkeypatch):
    sola = _json(_lista(RADIO, TELE))
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa", "prefisso"))
    assert _json(_lista(RADIO, TELE)) == sola


def test_offri_meteo_sempre_vero_con_la_lista_fissa(monkeypatch):
    assert v7.offri_meteo(CIAO) and v7.offri_meteo(METEO)
    _senza(monkeypatch)
    assert not v7.offri_meteo(CIAO) and v7.offri_meteo(METEO)


# ── trasforma: le regole che tolgono strumenti ───────────────────────────────────────────
def _payload(*qs):
    m = _conv(*qs)
    return {"messages": m, "tools": v7.strumenti_fissi((), qs[-1], m)}


def _tr(*qs):
    return v7.trasforma(_payload(*qs), qs[-1], v7.flag())


def test_browser_e_vista_non_si_tolgono_dalla_lista():
    for q in (CIAO, "Grazie", APRI):
        n = _nomi(_tr(q)["tools"])
        assert any(x.startswith("browser_") for x in n), q
        assert any(x.startswith("vista_") for x in n), q


def test_la_lista_dopo_trasforma_e_la_stessa_per_ogni_domanda():
    tools = {_json(_tr(q)["tools"]) for q in DOMANDE}
    assert len(tools) == 1


def test_chiave_e_appunti_cambiano_ancora_la_lista(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa", "appunti"))
    n = _nomi(_tr(CHIAVE)["tools"])
    assert "manage_memory" not in n and "osint_recon" not in n and "osint_cyber" not in n
    assert "manage_memory" in _nomi(_tr(CIAO, CHIAVE, CIAO)["tools"])  # il turno dopo e' di nuovo la lista piena
    assert _json(_tr(CIAO, CHIAVE, CIAO)["tools"]) == _json(_tr(CIAO)["tools"])
    n = _nomi(_tr("Guarda gli appunti negli appunti")["tools"])
    assert "manage_memory" not in n


def test_le_ricette_sono_quelle_della_domanda_non_di_tutta_la_lista(monkeypatch):
    # il testo del turno (suggerimenti compresi) con la lista fissa e' quello che si ha con la lista di oggi: niente diluvio di ricette
    for q in [CIAO, RADIO, TELE, METEO, CYBER, APRI, "Che succede a Catania?"]:
        fissa = _tr(q)["messages"][-1]["content"]
        _senza(monkeypatch)
        oggi = v7.trasforma(_payload(q), q, v7.flag())["messages"][-1]["content"]
        monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa"))
        assert fissa == oggi, q


def test_la_ricetta_di_una_famiglia_c_e_solo_se_la_domanda_la_chiama():
    assert v7.RICETTA_RADIO[:60] in _tr(RADIO)["messages"][-1]["content"]
    assert v7.RICETTA_RADIO[:60] not in _tr(CIAO)["messages"][-1]["content"]
    assert v7.RICETTA_RECON[:60] not in _tr(CIAO)["messages"][-1]["content"]
    q = next((x for x in ("Dimmi la CVE-2024-3094 e le sanzioni OFAC su Rosneft", "Is IP 8.8.8.8 a botnet C2?", CYBER) if v7.schemi_recon(x)), None)
    assert q, "nessuna domanda di prova accende recon"
    assert v7.RICETTA_RECON[:60] in _tr(q)["messages"][-1]["content"]


def test_il_sistema_resta_uguale_per_ogni_domanda():
    m = [_tr(q)["messages"][0]["content"] for q in DOMANDE]
    assert len(set(m)) == 1  # `pulisci` lavora sulla lista intera: il prompt fisso non cambia da una domanda all'altra


def test_se_il_calcolo_degli_strumenti_della_domanda_si_rompe_si_torna_a_come_prima(monkeypatch):
    def rotta(*a, **k):
        raise RuntimeError("strano")
    monkeypatch.setattr(v7, "_lista_domanda", rotta)
    n = _nomi(_tr(CIAO)["tools"])  # senza nomi_q le regole tolgono dalla lista come senza flag
    assert not any(x.startswith("browser_") for x in n)


def test_sar3_resta_per_domanda_e_cambia_solo_lo_schema_di_osint_sar(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("lista_fissa", "sar3"))
    q = next((x for x in ("Keep a radar watch on Catania", "Sorveglia con il radar Catania", "Please watch the radar over Catania and alert me")
              if v7._sar3(x)), None)
    assert q, "nessuna domanda di prova accende sar3"
    piena, ristretta = _tr(CIAO)["tools"], _tr(q)["tools"]
    assert _nomi(piena) == _nomi(ristretta)  # stessi strumenti, stesso ordine
    diverse = [v7._nome(a) for a, b in zip(piena, ristretta) if _json(a) != _json(b)]
    assert diverse == ["osint_sar"]  # il limite dichiarato: solo questo schema cambia, solo per questa domanda
