"""Cache (10 dic), flag "storia_aggiunte" e "cache_stabile" (LEAD #1723 punto 1; VERIFICA #1751, REVISORE #1753): cio' che harness_v7 aggiunge SOLO
all'ultimo messaggio utente (data italiana nel blocco, "Reply language"/"Oggi e'", "Hints for this request") manca quando quel messaggio e' storia,
perche' Odysseus lo rigioca com'era prima di trasforma: il prefisso del prompt cambia gia' alla riga della data del turno prima. Prova sul prompt
INTERO (strumenti + messaggi, come lo scrive il template: strumenti prima), non sui soli messaggi. Messaggi finti, nessun modello."""
import json

import pytest

from src import harness_v7 as v7

CTX = "[Context — current date/time, refreshed each turn; not part of your instructions]\nToday is Thursday, December 10, 2026 (2026-12-10).\n\n\n\n"
FL = {"strumenti", "ricette", "intenti", "browser", "recon", "telecamere", "percorso", "articolo", "meteo2", "radio", "rischio",
      "luogo", "quadro", "cerca", "vista", "chiave", "pulisci", "sar", "segni", "fotocamera", "sar3", "giorno", "giorno2", "lingua",
      "confine"}
B2U = {"lista_fissa", "fissa_pc", "sar_unione", "coda_fissa"}
CATANIA = "Che sta succedendo a Catania?"
PORTAMI = "portami sulla mappa a Catania"
MALTA = "dimmi i voli sopra Malta"
COPRE = "il radar copre Odessa?"
GRAZIE = "Grazie mille"
ENG = "What is happening in Odessa?"
ALTRA = ({"role": "user", "content": CTX + "ciao"}, {"role": "assistant", "content": "Ok."})  # la storia di un'altra conversazione


def _fl(*extra, tolti=()):
    return ",".join(sorted((FL | set(extra)) - set(tolti)))


@pytest.fixture(autouse=True)
def _v7(monkeypatch):
    monkeypatch.setenv("VERGILIUS_HARNESS", "v7")
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl("cache_stabile"))
    getattr(v7, "_STORIA", {}).clear()  # senza la flag (base) il test deve fallire sul comportamento, non sul nome
    yield
    getattr(v7, "_STORIA", {}).clear()


def _senza(monkeypatch, *tolti, extra=()):
    monkeypatch.setenv("VERGILIUS_HARNESS_V7", _fl(*(B2U | {"storia_aggiunte"} | set(extra)), tolti=tolti))


def _invia(*qs, prima=()):
    """La richiesta del turno len(qs) come la manda Odysseus: la storia rigiocata com'era prima di trasforma (blocco data + domanda in un
    messaggio, risposta fissa), poi l'ultimo messaggio. `prima`: messaggi in testa (storia di un'altra conversazione)."""
    m = [{"role": "system", "content": "s"}, *prima]
    for q in qs[:-1]:
        m += [{"role": "user", "content": CTX + q}, {"role": "assistant", "content": "Ok."}]
    m.append({"role": "user", "content": CTX + qs[-1]})
    return v7.trasforma({"messages": m, "tools": v7.strumenti_fissi((), qs[-1], m)}, qs[-1], v7.flag())


def _prompt(p):
    """Il prompt intero in ordine di template: gli strumenti, poi i messaggi."""
    return json.dumps(p["tools"], sort_keys=True, ensure_ascii=False) + "\n" + "\n".join(
        f"<{x['role']}>{x.get('content')}" for x in p["messages"])


def _comune(a, b):
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def _ultimo(p):
    return next(x["content"] for x in reversed(p["messages"]) if x["role"] == "user")


def test_cache_stabile_accende_il_gruppo():
    assert (B2U | {"storia_aggiunte", "cache_stabile"}) <= v7.flag()


def test_senza_la_flag_il_messaggio_vecchio_perde_le_aggiunte(monkeypatch):
    """Il difetto che VERIFICA ha misurato: il prefisso del turno dopo si ferma alla riga della data del messaggio del turno prima."""
    _senza(monkeypatch, "storia_aggiunte")
    p1 = _invia(CATANIA)
    p2 = _invia(CATANIA, PORTAMI)
    u1 = _ultimo(p1)
    assert "; in Italian:" in u1 and "Reply language:" in u1 and "Hints for this request:" in u1  # le aggiunte c'erano
    assert not _prompt(p2).startswith(_prompt(p1))
    assert _comune(_prompt(p1), _prompt(p2)) == _prompt(p1).index("; in Italian:")  # rotto esattamente alla riga della data


def test_con_la_flag_il_prompt_del_turno_prima_e_un_prefisso_di_quello_dopo():
    p1 = _invia(CATANIA)
    p2 = _invia(CATANIA, PORTAMI)
    p3 = _invia(CATANIA, PORTAMI, MALTA)
    p4 = _invia(CATANIA, PORTAMI, MALTA, COPRE)
    for a, b in ((p1, p2), (p2, p3), (p3, p4)):
        assert json.dumps(a["tools"]) == json.dumps(b["tools"])  # la lista non cambia (B2 + sar_unione)
        assert _prompt(b).startswith(_prompt(a))  # tutto il turno prima (strumenti, sistema, storia, ultimo messaggio) torna uguale
    u1 = _ultimo(p1)
    assert "; in Italian:" in u1 and "Reply language:" in u1 and "Hints for this request:" in u1 and v7.CONFINE in u1


def test_il_messaggio_in_storia_e_quello_di_quando_era_l_ultimo():
    p1 = _invia(CATANIA)
    p2 = _invia(CATANIA, PORTAMI)
    storia = [x for x in p2["messages"] if x["role"] == "user"]
    assert storia[-2]["content"] == _ultimo(p1)
    assert storia[-1]["content"].endswith(PORTAMI) and storia[-1]["content"].count("Reply language:") == 1


def test_domande_in_inglese_e_senza_ricetta():
    p1 = _invia(ENG)
    p2 = _invia(ENG, GRAZIE)
    p3 = _invia(ENG, GRAZIE, CATANIA)
    assert _prompt(p2).startswith(_prompt(p1)) and _prompt(p3).startswith(_prompt(p2))


def test_le_liste_di_strumenti_sono_quelle_senza_la_flag(monkeypatch):
    """Le domande delle storie rimesse restano leggibili (_domanda_di toglie le aggiunte): unioni e lista come senza storia_aggiunte."""
    seq = [CATANIA, PORTAMI, MALTA, COPRE, GRAZIE]
    con = [json.dumps(_invia(*seq[:k])["tools"]) for k in range(1, len(seq) + 1)]
    _senza(monkeypatch, "storia_aggiunte")
    senza = [json.dumps(_invia(*seq[:k])["tools"]) for k in range(1, len(seq) + 1)]
    assert con == senza


def test_senza_voce_in_memoria_il_risultato_e_quello_di_oggi(monkeypatch):
    """Dopo un riavvio, con la storia accorciata o cambiata: nessuna voce = nessuna differenza dalla stessa config senza la flag."""
    con = _invia(CATANIA, PORTAMI, MALTA)
    _senza(monkeypatch, "storia_aggiunte")
    senza = _invia(CATANIA, PORTAMI, MALTA)
    assert json.dumps(con, sort_keys=True) == json.dumps(senza, sort_keys=True)


def test_un_altra_conversazione_con_la_stessa_domanda_non_prende_le_sue_aggiunte():
    _invia(CATANIA)  # la memoria ha (CATANIA da sola)
    p = _invia(CATANIA, PORTAMI, prima=ALTRA)  # la stessa domanda dopo un'altra storia: chiave diversa
    vecchio = [x for x in p["messages"] if x["role"] == "user" and x["content"].endswith(CATANIA)]
    assert len(vecchio) == 1 and "Hints for this request:" not in vecchio[0]["content"] and "; in Italian:" not in vecchio[0]["content"]


def test_il_giro_ripetuto_da_lo_stesso_payload():
    """I giri con gli strumenti di uno stesso turno rimandano la stessa storia: stesso risultato, nessuna aggiunta doppia."""
    _invia(CATANIA)
    a = _invia(CATANIA, PORTAMI)
    b = _invia(CATANIA, PORTAMI)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    assert all(x["content"].count("Hints for this request:") <= 1 for x in a["messages"] if x["role"] == "user")


def test_la_memoria_ha_un_tetto(monkeypatch):
    monkeypatch.setattr(v7, "_STORIA_MAX", 3, raising=False)
    for q in (CATANIA, PORTAMI, MALTA, COPRE, GRAZIE, ENG):
        _invia(q)
    assert len(v7._STORIA) <= 3


def test_contenuto_non_testo_non_si_tocca():
    m = [{"role": "system", "content": "s"},
         {"role": "user", "content": CTX + CATANIA}, {"role": "assistant", "content": "Ok."},
         {"role": "user", "content": [{"type": "text", "text": CTX + PORTAMI}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]}]
    v7.trasforma({"messages": m, "tools": v7.strumenti_fissi((), PORTAMI, m)}, PORTAMI, v7.flag())
    assert len(v7._STORIA) == 0  # un contenuto a blocchi non entra in memoria


def _righe_log(caplog):
    return [r.getMessage() for r in caplog.records if "storia_aggiunte" in r.getMessage()]


def test_il_log_dice_se_la_memoria_becca(caplog):
    """REVISORE #1760: senza prova a due turni veri, la riga di log dice dal vivo quanti messaggi di storia sono stati rimessi."""
    caplog.set_level("INFO", logger=v7.__name__)
    _invia(CATANIA)
    assert _righe_log(caplog) == []  # il primo turno non ha storia: nessuna riga
    _invia(CATANIA, PORTAMI)
    assert "rimessi 1 su 1 messaggi utente di storia" in _righe_log(caplog)[-1]
    v7._STORIA.clear()  # riavvio: la memoria e' vuota, la riga lo dice
    _invia(CATANIA, PORTAMI, MALTA)
    assert "rimessi 0 su 2 messaggi utente di storia" in _righe_log(caplog)[-1]


def test_senza_la_flag_nessuna_riga_di_log(monkeypatch, caplog):
    _senza(monkeypatch, "storia_aggiunte")
    caplog.set_level("INFO", logger=v7.__name__)
    _invia(CATANIA)
    _invia(CATANIA, PORTAMI)
    assert _righe_log(caplog) == []
